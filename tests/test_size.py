"""The finished file must be compressed, without losing a single hidden bit."""
import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from securestego import engine
from securestego.carriers import load_carrier
from securestego.errors import CapacityError, StegoError
from securestego.metrics import difference_image
from tests.helpers import make_wav

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
MSG = "The package arrives on Friday."


def photo(fmt="JPEG", mode="RGB", size=(501, 333), **kw) -> bytes:
    img = Image.open(SAMPLES / "cover_landscape.png").convert(mode).crop((0, 0, *size))
    out = io.BytesIO()
    img.save(out, fmt, **kw)
    return out.getvalue()


@pytest.mark.parametrize("name,ext", [
    ("cover_landscape.png", "webp"), ("cover_small.bmp", "webp"), ("cover_music.wav", "flac")])
def test_lossless_covers_shrink(name, ext):
    cover = (SAMPLES / name).read_bytes()
    r = engine.hide(cover, MSG, "pw")
    assert r.extension == ext
    assert len(r.data) < len(cover)
    assert r.metrics["max_abs_diff"] <= 1
    assert engine.extract(r.data, "pw").message == MSG


@pytest.mark.parametrize("kw", [
    dict(quality=85), dict(quality=95, subsampling=0), dict(quality=85, optimize=True),
    dict(quality=85, progressive=True), dict(mode="L"), dict(quality=90, keep_rgb=True)])
def test_jpeg_stays_jpeg_and_does_not_grow(kw):
    cover = photo(**kw)
    r = engine.hide(cover, MSG, "pw")
    assert r.extension == "jpg" and r.mime == "image/jpeg"
    assert Image.open(io.BytesIO(r.data)).format == "JPEG"
    assert len(r.data) <= len(cover) * 1.03
    assert r.metrics["psnr_db"] > 40
    assert engine.extract(r.data, "pw").message == MSG
    assert difference_image(cover, r.data)


def test_jpeg_capacity_boundary():
    cover = photo()
    cap = engine.capacity_info(cover).max_message_bytes
    r = engine.hide(cover, "z" * cap, "pw")
    assert engine.extract(r.data, "pw").message == "z" * cap
    with pytest.raises(CapacityError):
        engine.hide(cover, "z" * (cap + 1), "pw")


def test_jpeg_exif_orientation_is_kept():
    exif = Image.Exif()
    exif[0x0112] = 6
    r = engine.hide(photo(exif=exif), MSG, "pw")
    assert Image.open(io.BytesIO(r.data)).getexif()[0x0112] == 6


def test_truncated_jpeg_is_rejected_cleanly():
    with pytest.raises(StegoError):
        engine.hide(photo()[:5000], MSG, "pw")


def test_webp_keeps_colour_under_transparent_pixels():
    px = np.random.default_rng(0).integers(0, 256, (80, 80, 4), dtype=np.uint8)
    px[..., 3] = 0
    out = io.BytesIO()
    Image.fromarray(px).save(out, "PNG")
    r = engine.hide(out.getvalue(), MSG, "pw")
    assert r.extension == "webp"
    assert engine.extract(r.data, "pw").message == MSG


@pytest.mark.parametrize("channels,sampwidth", [(1, 1), (2, 2), (2, 3)])
def test_flac_is_sample_exact(channels, sampwidth):
    c = load_carrier(make_wav(channels=channels, sampwidth=sampwidth))
    out = c.export()
    assert out.extension == "flac"
    back = load_carrier(out.data)
    assert np.array_equal(back.buf, c.buf) and back.describe() == c.describe()


def test_32_bit_audio_falls_back_to_wav():
    assert engine.hide(make_wav(sampwidth=4), MSG, "pw").extension == "wav"


def test_explicit_format_and_unsupported_format():
    cover = (SAMPLES / "cover_small.bmp").read_bytes()
    for ext in ("png", "bmp", "webp"):
        r = engine.hide(cover, MSG, "pw", ext)
        assert r.extension == ext and engine.extract(r.data, "pw").message == MSG
    with pytest.raises(StegoError):
        engine.hide(cover, MSG, "pw", "jpg")
    with pytest.raises(StegoError):
        engine.hide(photo(), MSG, "pw", "png")
