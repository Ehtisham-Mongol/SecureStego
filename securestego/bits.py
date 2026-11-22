"""Bit conversion helpers and the keyed slot-selection used to scatter the body bits."""
from __future__ import annotations

import random

import numpy as np

from .errors import CapacityError


def bytes_to_bits(data: bytes) -> np.ndarray:
    return np.unpackbits(np.frombuffer(data, dtype=np.uint8))


def bits_to_bytes(bits: np.ndarray) -> bytes:
    return np.packbits(bits.astype(np.uint8)).tobytes()


def scatter_slots(seed: bytes, lo: int, hi: int, count: int) -> np.ndarray:
    """Pick `count` distinct slot numbers from [lo, hi) in a pseudo-random order.

    Partial Fisher-Yates shuffle that only stores the entries it touches (a dict),
    so it costs O(count) even when the carrier has millions of slots. The same
    seed always gives the same slots: this is how the receiver finds the bits again.
    Uses random.random(), whose output Python guarantees to be stable across versions.
    """
    n = hi - lo
    if count > n:
        raise CapacityError("Not enough room in the carrier.")
    rng = random.Random(int.from_bytes(seed, "big"))
    moved: dict[int, int] = {}
    out = np.empty(count, dtype=np.int64)
    for i in range(count):
        j = min(i + int(rng.random() * (n - i)), n - 1)
        out[i] = moved.get(j, j)
        moved[j] = moved.get(i, i)
    return out + lo
