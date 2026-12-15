"""Carrier files: a flat byte buffer whose least significant bits can be read and written.

Every carrier exposes the same tiny interface, so the embedding logic never needs to
know whether it is touching pixels or audio samples:

    capacity        number of usable LSB "slots"
    read(slots)     -> array of 0/1 bits
    write(slots, bits)
    export(ext)     -> bytes of the finished file, compressed without touching any LSB

Image slot k is the k-th colour value (R, G, B, R, G, B, ...); alpha is never touched.
JPEG slot k is the k-th usable DCT coefficient, so a JPEG can stay a (small) JPEG.
Audio slot k is the least significant byte of the k-th sample (little-endian PCM).
"""
from __future__ import annotations

import copy
import io
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

import jpeglib
import numpy as np
import soundfile as sf
from PIL import Image

from .errors import UnsupportedCarrierError

MAX_PIXELS = 50_000_000
WEBP_MAX_SIDE = 16383


@dataclass
class Exported:
    data: bytes
    extension: str
    mime: str


class Carrier:
    kind = ""

    def __init__(self, buf: np.ndarray, capacity: int):
        self.buf = buf
        self.capacity = capacity
        self.notes: list[str] = []

    # -- to be provided by subclasses ------------------------------------
    def _index(self, slots: np.ndarray) -> np.ndarray:
        raise NotImplementedError

    def values(self) -> np.ndarray:
        """Sample amplitudes as int64 (used for quality metrics)."""
        raise NotImplementedError

    @property
    def full_scale(self) -> int:
        raise NotImplementedError

    def describe(self) -> str:
        raise NotImplementedError

    def export(self, ext: str | None = None) -> Exported:
        """Build the finished file. Without `ext`, use the most compact lossless format."""
        raise NotImplementedError

    def _unsupported(self, ext: str) -> UnsupportedCarrierError:
        return UnsupportedCarrierError(f"This carrier cannot be saved as .{ext}.")

    # -- shared -----------------------------------------------------------
    def read(self, slots: np.ndarray) -> np.ndarray:
        return self.buf[self._index(slots)] & 1

    def write(self, slots: np.ndarray, bits: np.ndarray) -> None:
        idx = self._index(slots)
        self.buf[idx] = (self.buf[idx] & 0xFE) | bits.astype(np.uint8)

    def clone(self) -> "Carrier":
        twin = copy.copy(self)
        twin.buf = self.buf.copy()
        twin.notes = list(self.notes)
        return twin


class ImageCarrier(Carrier):
    kind = "image"

    def __init__(self, buf, width, height, channels):
        super().__init__(buf, width * height * 3)
        self.width, self.height, self.channels = width, height, channels

    @classmethod
    def from_bytes(cls, data: bytes) -> Carrier:
        try:
            img = Image.open(io.BytesIO(data))
            if img.width * img.height > MAX_PIXELS:
                raise UnsupportedCarrierError("This image is too large (over 50 megapixels).")
            img.load()
        except UnsupportedCarrierError:
            raise
        except Exception:
            raise UnsupportedCarrierError(
                "Could not read this file as an image. Use PNG or BMP (WAV for audio)."
            ) from None

        src = img.format or ""
        if src in ("JPEG", "MPO") and img.mode in ("RGB", "L"):
            return JpegCarrier.from_bytes(data, img.width, img.height)
        notes: list[str] = []
        has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
        target = "RGBA" if has_alpha else "RGB"
        if img.mode != target:
            if img.mode not in ("RGB", "RGBA"):
                notes.append(f"{img.mode} image converted to {target} (looks identical).")
            img = img.convert(target)
        if src in ("JPEG", "MPO"):
            notes.append("CMYK JPEG cover converted to a lossless image, so the output will be larger.")
        elif src not in ("PNG", "BMP", "WEBP"):
            notes.append(f"{src or 'Unknown'} cover converted to a lossless image.")

        arr = np.array(img, dtype=np.uint8)
        h, w, c = arr.shape
        carrier = cls(arr.reshape(-1), w, h, c)
        carrier.notes = notes
        return carrier

    def _index(self, slots):
        if self.channels == 3:
            return slots
        return (slots // 3) * self.channels + (slots % 3)

    def rgb(self) -> np.ndarray:
        return self.buf.reshape(self.height, self.width, self.channels)[..., :3]

    def values(self):
        return self.rgb().reshape(-1).astype(np.int64)

    @property
    def full_scale(self):
        return 255

    def describe(self):
        return f"{self.width} x {self.height} px"

    def export(self, ext=None) -> Exported:
        if ext is None:
            ext = "webp" if max(self.width, self.height) <= WEBP_MAX_SIDE else "png"
        options = {
            # exact=True keeps the colour (and so the hidden bits) of transparent pixels
            "webp": dict(format="WEBP", lossless=True, exact=True, quality=80, method=4),
            "png": dict(format="PNG", optimize=True),
            "bmp": dict(format="BMP"),
        }.get(ext)
        if options is None or (ext == "bmp" and self.channels != 3):
            raise self._unsupported(ext)
        img = Image.fromarray(self.buf.reshape(self.height, self.width, self.channels))
        out = io.BytesIO()
        try:
            img.save(out, **options)
        except (OSError, ValueError):
            raise self._unsupported(ext) from None
        return Exported(out.getvalue(), ext, f"image/{ext}")


class JpegCarrier(Carrier):
    """Hides bits in the quantised DCT coefficients, which JPEG itself stores losslessly.

    Only AC coefficients other than 0 and 1 are used. Flipping the lowest bit never moves a
    value into or out of that set (2<->3, -2<->-1, ...), so the reader finds the same slots,
    and the zeros that make JPEG files small stay zeros.
    """

    kind = "image"

    def __init__(self, buf, data, width, height):
        usable = (np.arange(buf.size) % 64 != 0) & (buf != 0) & (buf != 1)
        self._slots = np.flatnonzero(usable)
        super().__init__(buf, self._slots.size)
        self.data, self.width, self.height = data, width, height

    @staticmethod
    def _open(data: bytes, folder: str):
        path = Path(folder) / "in.jpg"                # jpeglib only works with file paths
        path.write_bytes(data)
        jpeg = jpeglib.read_dct(str(path))
        names = [n for n in ("Y", "Cb", "Cr") if getattr(jpeg, n) is not None]
        return jpeg, names

    @classmethod
    def from_bytes(cls, data: bytes, width: int, height: int) -> "JpegCarrier":
        """`data` must already have been decoded successfully once (libjpeg may abort on junk)."""
        try:
            with tempfile.TemporaryDirectory() as folder:
                jpeg, names = cls._open(data, folder)
                buf = np.concatenate([getattr(jpeg, n).reshape(-1) for n in names])
        except Exception:
            raise UnsupportedCarrierError("Could not read this JPEG file.") from None
        return cls(buf, data, width, height)

    def _index(self, slots):
        return self._slots[slots]

    def write(self, slots, bits):
        idx = self._index(slots)
        self.buf[idx] = (self.buf[idx] & ~1) | bits.astype(self.buf.dtype)

    def rgb(self) -> np.ndarray:
        return np.array(Image.open(io.BytesIO(self.export().data)).convert("RGB"))

    def values(self):
        return self.rgb().reshape(-1).astype(np.int64)

    @property
    def full_scale(self):
        return 255

    def describe(self):
        return f"{self.width} x {self.height} px, JPEG"

    def export(self, ext=None) -> Exported:
        if ext not in (None, "jpg", "jpeg"):
            raise self._unsupported(ext)
        with tempfile.TemporaryDirectory() as folder:
            jpeg, names = self._open(self.data, folder)
            start = 0
            for name in names:
                shape = getattr(jpeg, name).shape
                end = start + int(np.prod(shape))
                setattr(jpeg, name, self.buf[start:end].reshape(shape))
                start = end
            path = Path(folder) / "out.jpg"
            jpeg.write_dct(str(path), flags=["OPTIMIZE_CODING"])
            return Exported(path.read_bytes(), ext or "jpg", "image/jpeg")


class AudioCarrier(Carrier):
    kind = "audio"

    def __init__(self, buf, channels, sampwidth, framerate):
        super().__init__(buf, len(buf) // sampwidth)
        self.channels, self.sampwidth, self.framerate = channels, sampwidth, framerate

    @classmethod
    def from_bytes(cls, data: bytes) -> "AudioCarrier":
        try:
            with wave.open(io.BytesIO(data), "rb") as w:
                channels, sampwidth, rate, nframes, comptype, _ = w.getparams()
                frames = w.readframes(nframes)
        except Exception:
            raise UnsupportedCarrierError(
                "Could not read this WAV file. Only uncompressed PCM WAV is supported."
            ) from None
        if comptype != "NONE":
            raise UnsupportedCarrierError("Only uncompressed PCM WAV is supported.")
        frame_size = channels * sampwidth
        usable = (len(frames) // frame_size) * frame_size
        buf = np.frombuffer(frames[:usable], dtype=np.uint8).copy()
        return cls(buf, channels, sampwidth, rate)

    @classmethod
    def from_flac(cls, data: bytes) -> "AudioCarrier":
        try:
            with sf.SoundFile(io.BytesIO(data)) as f:
                sampwidth = {"PCM_S8": 1, "PCM_16": 2, "PCM_24": 3}[f.subtype]
                channels, rate = f.channels, f.samplerate
                pcm = f.read(dtype="int32", always_2d=True)     # samples are left-justified
        except Exception:
            raise UnsupportedCarrierError("Could not read this FLAC file.") from None
        raw = pcm.astype("<i4").reshape(-1, 1).view(np.uint8)[:, 4 - sampwidth:]
        buf = raw.reshape(-1).copy()
        if sampwidth == 1:
            buf ^= 0x80                                          # 8-bit WAV is unsigned
        return cls(buf, channels, sampwidth, rate)

    def _index(self, slots):
        return slots * self.sampwidth

    def values(self):
        b, sw = self.buf, self.sampwidth
        if sw == 1:
            return b.astype(np.int64) - 128
        if sw == 2:
            return b.view("<i2").astype(np.int64)
        if sw == 4:
            return b.view("<i4").astype(np.int64)
        t = b.reshape(-1, 3).astype(np.int64)            # 24-bit
        v = t[:, 0] | (t[:, 1] << 8) | (t[:, 2] << 16)
        return v - ((v & 0x800000) << 1)

    @property
    def full_scale(self):
        return 2 ** (8 * self.sampwidth) - 1

    def describe(self):
        secs = self.capacity / max(self.channels * self.framerate, 1)
        ch = "mono" if self.channels == 1 else "stereo" if self.channels == 2 else f"{self.channels} ch"
        return f"{secs:.1f} s, {self.framerate} Hz, {8 * self.sampwidth}-bit, {ch}"

    def _flac(self) -> Exported:
        subtype = {1: "PCM_S8", 2: "PCM_16", 3: "PCM_24"}.get(self.sampwidth)
        if subtype is None:
            raise self._unsupported("flac")                      # 32-bit does not fit in FLAC
        pcm = (self.values() << (32 - 8 * self.sampwidth)).astype(np.int32)
        out = io.BytesIO()
        try:
            sf.write(out, pcm.reshape(-1, self.channels), self.framerate,
                     format="FLAC", subtype=subtype)
        except (sf.SoundFileError, ValueError):
            raise self._unsupported("flac") from None
        return Exported(out.getvalue(), "flac", "audio/flac")

    def export(self, ext=None) -> Exported:
        if ext == "flac":
            return self._flac()
        if ext is None:
            try:
                return self._flac()
            except UnsupportedCarrierError:
                pass                                             # keep WAV instead
        elif ext != "wav":
            raise self._unsupported(ext)
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(self.channels)
            w.setsampwidth(self.sampwidth)
            w.setframerate(self.framerate)
            w.writeframes(self.buf.tobytes())
        return Exported(out.getvalue(), "wav", "audio/wav")


def load_carrier(data: bytes) -> Carrier:
    """Detect the file type from its content (not its name) and load it."""
    if not data:
        raise UnsupportedCarrierError("The file is empty.")
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return AudioCarrier.from_bytes(data)
    if data[:4] == b"fLaC":
        return AudioCarrier.from_flac(data)
    if data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        raise UnsupportedCarrierError("MP3 is lossy and would destroy the hidden data. Use WAV.")
    return ImageCarrier.from_bytes(data)
