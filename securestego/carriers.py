"""Carrier files: a flat byte buffer whose least significant bits can be read and written.

Every carrier exposes the same tiny interface, so the embedding logic never needs to
know whether it is touching pixels or audio samples:

    capacity        number of usable LSB "slots"
    read(slots)     -> array of 0/1 bits
    write(slots, bits)
    export()        -> bytes of the finished file

Image slot k is the k-th colour value (R, G, B, R, G, B, ...); alpha is never touched.
Audio slot k is the least significant byte of the k-th sample (little-endian PCM).
"""
from __future__ import annotations

import copy
import io
import wave
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .errors import UnsupportedCarrierError

MAX_PIXELS = 50_000_000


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

    def export(self) -> Exported:
        raise NotImplementedError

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

    def __init__(self, buf, width, height, channels, out_format):
        super().__init__(buf, width * height * 3)
        self.width, self.height, self.channels = width, height, channels
        self.out_format = out_format

    @classmethod
    def from_bytes(cls, data: bytes) -> "ImageCarrier":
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
        notes: list[str] = []
        has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
        target = "RGBA" if has_alpha else "RGB"
        if img.mode != target:
            if img.mode not in ("RGB", "RGBA"):
                notes.append(f"{img.mode} image converted to {target} (looks identical).")
            img = img.convert(target)
        if src in ("JPEG", "MPO"):
            notes.append("JPEG cover converted to lossless PNG. The output must stay PNG/BMP.")
        elif src not in ("PNG", "BMP"):
            notes.append(f"{src or 'Unknown'} cover converted to lossless PNG.")

        arr = np.array(img, dtype=np.uint8)
        h, w, c = arr.shape
        out_format = "BMP" if (src == "BMP" and c == 3) else "PNG"
        carrier = cls(arr.reshape(-1), w, h, c, out_format)
        carrier.notes = notes
        return carrier

    def _index(self, slots):
        if self.channels == 3:
            return slots
        return (slots // 3) * self.channels + (slots % 3)

    def values(self):
        px = self.buf.reshape(-1, self.channels)[:, :3]
        return px.reshape(-1).astype(np.int64)

    @property
    def full_scale(self):
        return 255

    def describe(self):
        return f"{self.width} x {self.height} px"

    def export(self) -> Exported:
        mode = "RGBA" if self.channels == 4 else "RGB"
        img = Image.fromarray(self.buf.reshape(self.height, self.width, self.channels), mode)
        out = io.BytesIO()
        img.save(out, format=self.out_format)
        if self.out_format == "BMP":
            return Exported(out.getvalue(), "bmp", "image/bmp")
        return Exported(out.getvalue(), "png", "image/png")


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

    def export(self) -> Exported:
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
    if data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        raise UnsupportedCarrierError("MP3 is lossy and would destroy the hidden data. Use WAV.")
    return ImageCarrier.from_bytes(data)
