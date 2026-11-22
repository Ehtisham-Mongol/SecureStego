"""Quality metrics that show how little the carrier changed."""
from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image

from .carriers import Carrier, ImageCarrier, load_carrier


def compare(original: Carrier, stego: Carrier) -> dict:
    a, b = original.values(), stego.values()
    diff = a - b
    n = len(a)
    changed = int(np.count_nonzero(diff))
    mse = float(np.mean(diff.astype(np.float64) ** 2)) if n else 0.0
    psnr = None if mse == 0 else 10 * math.log10(original.full_scale ** 2 / mse)
    return {
        "values": n,
        "changed": changed,
        "changed_pct": 100 * changed / n if n else 0.0,
        "mse": mse,
        "psnr_db": psnr,
        "max_abs_diff": int(np.abs(diff).max()) if n else 0,
    }


def difference_image(original_bytes: bytes, stego_bytes: bytes) -> bytes:
    """PNG that is white wherever a pixel differs between the two images, black elsewhere."""
    a, b = load_carrier(original_bytes), load_carrier(stego_bytes)
    if not (isinstance(a, ImageCarrier) and isinstance(b, ImageCarrier)):
        raise ValueError("difference_image needs two images")
    pa = a.buf.reshape(a.height, a.width, a.channels)[..., :3]
    pb = b.buf.reshape(b.height, b.width, b.channels)[..., :3]
    mask = (pa != pb).any(axis=2).astype(np.uint8) * 255
    out = io.BytesIO()
    Image.fromarray(mask, "L").save(out, format="PNG")
    return out.getvalue()
