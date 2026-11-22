"""Generate demo cover files (a synthetic landscape PNG/BMP and a stereo WAV) plus one
ready-made stego image, so the project can be demonstrated without hunting for files.

    python scripts/make_samples.py
"""
from __future__ import annotations

import io
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from securestego import engine  # noqa: E402

OUT = ROOT / "samples"
DEMO_PASSPHRASE = "SecureStego-Demo-2026"
DEMO_MESSAGE = "If you can read this, extraction, decryption and the SHA-256 check all worked."


def landscape(w=1024, h=576, seed=7) -> Image.Image:
    rng = np.random.default_rng(seed)
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]

    top, bottom = np.array([24, 44, 98]), np.array([252, 176, 112])
    img = (top[None, None, :] * (1 - y[..., None]) + bottom[None, None, :] * y[..., None]) * np.ones((h, w, 3))

    sun = np.exp(-(((x - 0.72) * 1.6) ** 2 + ((y - 0.55) * 2.4) ** 2) * 18)
    img += sun[..., None] * np.array([120, 90, 40])

    layers = [(0.62, (70, 80, 120)), (0.72, (45, 58, 92)), (0.84, (22, 32, 56))]
    for base, color in layers:
        ridge = base + sum(
            rng.uniform(0.01, 0.04) * np.sin(2 * np.pi * (k * x + rng.uniform(0, 1)))
            for k in range(1, 7)
        ) / 2
        mask = (y > ridge)[..., None]
        shade = np.array(color)[None, None, :] * (0.8 + 0.4 * (y - base)[..., None])
        img = np.where(mask, shade, img)

    img += rng.normal(0, 3.0, img.shape)                      # film grain
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def music(seconds=10, rate=44100, seed=3) -> bytes:
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * rate)) / rate
    notes = [220.0, 261.63, 329.63, 440.0]                    # A minor arpeggio
    sig = np.zeros_like(t)
    for i, f in enumerate(notes * 6):
        start = i * 0.4
        env = np.where(t >= start, np.exp(-(t - start) * 2.2), 0.0)
        sig += env * (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t))
    sig = sig / np.abs(sig).max() * 0.6
    left = sig + rng.normal(0, 0.004, sig.shape)
    right = np.roll(sig, 30) + rng.normal(0, 0.004, sig.shape)
    pcm = (np.stack([left, right], axis=1) * 32767).clip(-32768, 32767).astype("<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return out.getvalue()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    img = landscape()
    img.save(OUT / "cover_landscape.png")
    img.resize((512, 288), Image.LANCZOS).save(OUT / "cover_small.bmp")
    (OUT / "cover_music.wav").write_bytes(music())

    res = engine.hide((OUT / "cover_landscape.png").read_bytes(), DEMO_MESSAGE, DEMO_PASSPHRASE)
    (OUT / "demo_stego.png").write_bytes(res.data)
    print("Samples written to", OUT)
    print(f"Demo stego image passphrase: {DEMO_PASSPHRASE}")


if __name__ == "__main__":
    main()
