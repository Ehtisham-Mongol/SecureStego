import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from securestego import crypto  # noqa: E402


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    """Use few PBKDF2 rounds in tests so the suite is fast (production default is 600k)."""
    monkeypatch.setattr(crypto, "KDF_ITERATIONS", 1000)
