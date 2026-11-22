import hashlib
import os

import pytest
from Crypto.Cipher import AES

from securestego import crypto
from securestego.errors import DecryptionError, IntegrityError

KEY = os.urandom(32)
NONCE = os.urandom(12)
AAD = b"header-bytes"


def test_default_kdf_cost_is_strong():
    assert crypto.DEFAULT_KDF_ITERATIONS >= 600_000


def test_roundtrip_and_digest():
    blob = crypto.encrypt(b"attack at dawn", KEY, NONCE, AAD)
    data, digest = crypto.decrypt(blob, KEY, NONCE, AAD)
    assert data == b"attack at dawn"
    assert digest == hashlib.sha256(b"attack at dawn").digest()


def test_ciphertext_does_not_contain_plaintext():
    blob = crypto.encrypt(b"attack at dawn", KEY, NONCE, AAD)
    assert b"attack" not in blob


def test_wrong_key_rejected():
    blob = crypto.encrypt(b"x", KEY, NONCE, AAD)
    with pytest.raises(DecryptionError):
        crypto.decrypt(blob, os.urandom(32), NONCE, AAD)


def test_modified_ciphertext_rejected():
    blob = bytearray(crypto.encrypt(b"hello world", KEY, NONCE, AAD))
    blob[5] ^= 1
    with pytest.raises(DecryptionError):
        crypto.decrypt(bytes(blob), KEY, NONCE, AAD)


def test_modified_header_rejected():
    blob = crypto.encrypt(b"hello", KEY, NONCE, AAD)
    with pytest.raises(DecryptionError):
        crypto.decrypt(blob, KEY, NONCE, b"other-header")


def test_too_short_blob_rejected():
    with pytest.raises(DecryptionError):
        crypto.decrypt(b"short", KEY, NONCE, AAD)


def test_sha256_layer_catches_wrong_embedded_hash():
    """A validly encrypted payload whose inner hash is wrong must fail the SHA-256 check."""
    inner = b"\x00" * 32 + b"message"
    c = AES.new(KEY, AES.MODE_GCM, nonce=NONCE)
    c.update(AAD)
    ct, tag = c.encrypt_and_digest(inner)
    with pytest.raises(IntegrityError):
        crypto.decrypt(ct + tag, KEY, NONCE, AAD)


def test_kdf_depends_on_salt_and_passphrase_and_normalises_unicode():
    s1, s2 = b"a" * 16, b"b" * 16
    assert crypto.derive_key("pw", s1) != crypto.derive_key("pw", s2)
    assert crypto.derive_key("pw", s1) != crypto.derive_key("pw2", s1)
    assert len(crypto.derive_key("pw", s1)) == 32
    assert crypto.derive_key("caf\u00e9", s1) == crypto.derive_key("cafe\u0301", s1)
