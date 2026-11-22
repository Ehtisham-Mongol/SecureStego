import numpy as np
import pytest

from securestego.bits import bits_to_bytes, bytes_to_bits, scatter_slots
from securestego.errors import CapacityError


def test_bit_roundtrip():
    data = bytes(range(256))
    assert bits_to_bytes(bytes_to_bits(data)) == data


def test_scatter_distinct_in_range_deterministic():
    a = scatter_slots(b"seed", 100, 5000, 2000)
    assert len(set(a.tolist())) == 2000
    assert a.min() >= 100 and a.max() < 5000
    assert np.array_equal(a, scatter_slots(b"seed", 100, 5000, 2000))


def test_scatter_differs_with_seed():
    assert not np.array_equal(scatter_slots(b"one", 0, 5000, 200), scatter_slots(b"two", 0, 5000, 200))


def test_scatter_full_range_is_a_permutation():
    a = scatter_slots(b"k", 10, 510, 500)
    assert sorted(a.tolist()) == list(range(10, 510))


def test_scatter_over_capacity():
    with pytest.raises(CapacityError):
        scatter_slots(b"k", 0, 10, 11)


def test_scatter_is_spread_across_the_carrier():
    a = scatter_slots(b"k", 0, 1_000_000, 1000)
    assert a.max() - a.min() > 900_000
