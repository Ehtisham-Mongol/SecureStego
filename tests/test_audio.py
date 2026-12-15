import io
import wave

import numpy as np
import pytest

from securestego import engine
from securestego.carriers import load_carrier
from securestego.errors import (CapacityError, DecryptionError, NoHiddenDataError,
                                UnsupportedCarrierError)
from tests.helpers import make_wav

MSG = "The package arrives on Friday."


def _params(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        return w.getparams()[:4], w.readframes(w.getnframes())


@pytest.mark.parametrize("channels,sampwidth", [(1, 1), (1, 2), (2, 2), (2, 3), (1, 4)])
def test_roundtrip_all_pcm_layouts(channels, sampwidth):
    cover = make_wav(channels=channels, sampwidth=sampwidth)
    r = engine.hide(cover, MSG, "pw")
    assert r.kind == "audio" and r.extension == ("wav" if sampwidth == 4 else "flac")
    assert engine.extract(r.data, "pw").message == MSG


@pytest.mark.parametrize("sampwidth", [1, 2, 3, 4])
def test_format_preserved_and_only_lsb_changes(sampwidth):
    cover = make_wav(sampwidth=sampwidth)
    r = engine.hide(cover, MSG, "pw", "wav")
    (p0, f0), (p1, f1) = _params(cover), _params(r.data)
    assert p0 == p1 and len(f0) == len(f1)
    a, b = np.frombuffer(f0, np.uint8), np.frombuffer(f1, np.uint8)
    changed = np.nonzero(a != b)[0]
    assert all(i % sampwidth == 0 for i in changed)           # only the low byte of a sample
    assert ((a[changed] ^ b[changed]) == 1).all()             # and only its lowest bit
    assert r.metrics["max_abs_diff"] <= 1


def test_wrong_passphrase_and_plain_audio():
    cover = make_wav()
    r = engine.hide(cover, MSG, "right")
    with pytest.raises(DecryptionError):
        engine.extract(r.data, "wrong")
    with pytest.raises(NoHiddenDataError):
        engine.extract(cover, "pw")


def test_capacity_boundary():
    cover = make_wav(seconds=0.1)
    cap = engine.capacity_info(cover).max_message_bytes
    r = engine.hide(cover, "z" * cap, "pw")
    assert engine.extract(r.data, "pw").message == "z" * cap
    with pytest.raises(CapacityError):
        engine.hide(cover, "z" * (cap + 1), "pw")


def test_unsupported_audio():
    with pytest.raises(UnsupportedCarrierError):
        load_carrier(b"RIFF\x00\x00\x00\x00WAVEgarbage")
    with pytest.raises(UnsupportedCarrierError):
        load_carrier(b"ID3\x03\x00\x00\x00\x00\x00\x00")


def test_description_and_values_decode():
    c = load_carrier(make_wav(seconds=1, channels=2, sampwidth=3, rate=8000))
    assert "8000 Hz" in c.describe() and "24-bit" in c.describe()
    v = c.values()
    assert v.min() >= -(2 ** 23) and v.max() < 2 ** 23
