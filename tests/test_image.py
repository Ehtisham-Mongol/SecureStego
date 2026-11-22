import io

import numpy as np
import pytest
from PIL import Image

from securestego import engine
from securestego.carriers import load_carrier
from securestego.errors import (CapacityError, DecryptionError, NoHiddenDataError,
                                UnsupportedCarrierError)
from tests.helpers import make_image

MSG = "Meet at the old library at 9. Bring the key."


def _pixels(data):
    return np.array(Image.open(io.BytesIO(data)))


@pytest.mark.parametrize("fmt,ext", [("PNG", "png"), ("BMP", "bmp")])
def test_roundtrip_keeps_format(fmt, ext):
    cover = make_image(fmt=fmt)
    r = engine.hide(cover, MSG, "pw")
    assert r.extension == ext
    assert Image.open(io.BytesIO(r.data)).format == fmt
    assert engine.extract(r.data, "pw").message == MSG


def test_only_least_significant_bits_change():
    cover = make_image()
    r = engine.hide(cover, MSG, "pw")
    a, b = _pixels(cover).astype(int), _pixels(r.data).astype(int)
    assert np.abs(a - b).max() <= 1
    assert r.metrics["max_abs_diff"] == 1
    assert r.metrics["psnr_db"] > 60


def test_unicode_message():
    msg = "پاکستان زندہ باد \U0001F510 — café"
    r = engine.hide(make_image(), msg, "pässwörd")
    assert engine.extract(r.data, "pässwörd").message == msg


def test_multiline_message():
    msg = "line one\nline two\r\n\ttabbed"
    r = engine.hide(make_image(), msg, "pw")
    assert engine.extract(r.data, "pw").message == msg


def test_rgba_alpha_preserved():
    cover = make_image(mode="RGBA")
    r = engine.hide(cover, MSG, "pw")
    assert np.array_equal(_pixels(cover)[..., 3], _pixels(r.data)[..., 3])
    assert engine.extract(r.data, "pw").message == MSG


@pytest.mark.parametrize("mode", ["L", "P"])
def test_grayscale_and_palette_are_converted(mode):
    cover = make_image(mode=mode)
    info = engine.capacity_info(cover)
    assert info.notes
    r = engine.hide(cover, MSG, "pw")
    assert engine.extract(r.data, "pw").message == MSG


def test_jpeg_cover_becomes_png():
    cover = make_image(fmt="JPEG")
    r = engine.hide(cover, MSG, "pw")
    assert r.extension == "png" and r.notes
    assert engine.extract(r.data, "pw").message == MSG


def test_wrong_passphrase():
    r = engine.hide(make_image(), MSG, "right")
    with pytest.raises(DecryptionError):
        engine.extract(r.data, "wrong")


def test_plain_image_has_no_message():
    with pytest.raises(NoHiddenDataError):
        engine.extract(make_image(), "pw")


def test_jpeg_recompression_destroys_message():
    r = engine.hide(make_image(), MSG, "pw")
    out = io.BytesIO()
    Image.open(io.BytesIO(r.data)).save(out, "JPEG", quality=95)
    with pytest.raises((NoHiddenDataError, DecryptionError)):
        engine.extract(out.getvalue(), "pw")


def test_exact_capacity_boundary():
    cover = make_image(w=64, h=64)
    cap = engine.capacity_info(cover).max_message_bytes
    assert cap > 0
    r = engine.hide(cover, "a" * cap, "pw")
    assert engine.extract(r.data, "pw").message == "a" * cap
    assert r.used_percent == pytest.approx(100.0, abs=0.01)
    with pytest.raises(CapacityError):
        engine.hide(cover, "a" * (cap + 1), "pw")


def test_tiny_image_cannot_hold_anything():
    cover = make_image(w=8, h=8)
    assert engine.capacity_info(cover).max_message_bytes == 0
    with pytest.raises(CapacityError):
        engine.hide(cover, "x", "pw")


def test_flipped_header_bit_is_detected():
    r = engine.hide(make_image(), MSG, "pw")
    c = load_carrier(r.data)
    slot = np.array([8 * 10 + 3], dtype=np.int64)      # a bit inside the salt
    c.write(slot, 1 - c.read(slot))
    with pytest.raises(DecryptionError):
        engine.extract(c.export().data, "pw")


def test_flipped_body_bit_is_detected():
    from securestego import crypto
    from securestego.bits import bits_to_bytes, scatter_slots
    from securestego.container import HEADER_BITS, parse_header

    r = engine.hide(make_image(), MSG, "pw")
    c = load_carrier(r.data)
    h = parse_header(bits_to_bytes(c.read(np.arange(HEADER_BITS, dtype=np.int64))))
    key = crypto.derive_key("pw", h.salt)
    slots = scatter_slots(crypto.scatter_seed(key), HEADER_BITS, c.capacity, h.body_len * 8)
    target = slots[40:41]
    c.write(target, 1 - c.read(target))
    with pytest.raises(DecryptionError):
        engine.extract(c.export().data, "pw")


def test_two_runs_produce_different_output():
    cover = make_image()
    a = engine.hide(cover, MSG, "pw").data
    b = engine.hide(cover, MSG, "pw").data
    assert a != b          # fresh random salt and nonce each time


def test_garbage_bytes_rejected():
    with pytest.raises(UnsupportedCarrierError):
        load_carrier(b"definitely not an image")
    with pytest.raises(UnsupportedCarrierError):
        load_carrier(b"")


def test_empty_inputs_rejected():
    from securestego.errors import StegoError
    with pytest.raises(StegoError):
        engine.hide(make_image(), "", "pw")
    with pytest.raises(StegoError):
        engine.hide(make_image(), "msg", "")
