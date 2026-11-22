import io
import wave

import numpy as np
from PIL import Image


def make_image(w=200, h=150, mode="RGB", fmt="PNG", seed=0) -> bytes:
    rng = np.random.default_rng(seed)
    if mode == "P":
        img = Image.fromarray(rng.integers(0, 256, (h, w, 3), dtype=np.uint8)).convert("P")
    elif mode == "L":
        img = Image.fromarray(rng.integers(0, 256, (h, w), dtype=np.uint8), "L")
    else:
        c = 4 if mode == "RGBA" else 3
        img = Image.fromarray(rng.integers(0, 256, (h, w, c), dtype=np.uint8), mode)
    out = io.BytesIO()
    img.save(out, format=fmt)
    return out.getvalue()


def make_wav(seconds=2.0, channels=1, sampwidth=2, rate=8000, seed=0) -> bytes:
    rng = np.random.default_rng(seed)
    n = int(seconds * rate) * channels
    raw = rng.integers(0, 256, n * sampwidth, dtype=np.uint8).tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(sampwidth)
        w.setframerate(rate)
        w.writeframes(raw)
    return out.getvalue()
