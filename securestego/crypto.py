"""AES-256-GCM encryption with a PBKDF2-derived key, plus the SHA-256 integrity layer.

Inner plaintext (what AES encrypts):   SHA-256(message) || message
The hash is *inside* the ciphertext on purpose: stored in the clear, it would let an
attacker test guesses of the message without knowing the passphrase.
"""
from __future__ import annotations

import hashlib
import hmac
import unicodedata

from Crypto.Cipher import AES

from .errors import DecryptionError, IntegrityError

KEY_LEN = 32      # 256-bit AES key
SALT_LEN = 16
NONCE_LEN = 12    # standard GCM nonce size
TAG_LEN = 16      # GCM authentication tag
HASH_LEN = 32     # SHA-256 digest

DEFAULT_KDF_ITERATIONS = 600_000   # OWASP guidance for PBKDF2-HMAC-SHA256
KDF_ITERATIONS = DEFAULT_KDF_ITERATIONS   # module-level so tests can lower it


def derive_key(passphrase: str, salt: bytes) -> bytes:
    """Stretch a passphrase into a 256-bit key (PBKDF2-HMAC-SHA256)."""
    pw = unicodedata.normalize("NFC", passphrase).encode("utf-8")
    return hashlib.pbkdf2_hmac("sha256", pw, salt, KDF_ITERATIONS, dklen=KEY_LEN)


def scatter_seed(key: bytes) -> bytes:
    """Separate sub-key that drives where the body bits are placed in the carrier."""
    return hmac.new(key, b"SecureStego/scatter/v1", hashlib.sha256).digest()


def encrypt(data: bytes, key: bytes, nonce: bytes, aad: bytes) -> bytes:
    """Return ciphertext || tag. `aad` (the payload header) is authenticated, not encrypted."""
    inner = hashlib.sha256(data).digest() + data
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    cipher.update(aad)
    ciphertext, tag = cipher.encrypt_and_digest(inner)
    return ciphertext + tag


def decrypt(blob: bytes, key: bytes, nonce: bytes, aad: bytes) -> tuple[bytes, bytes]:
    """Decrypt, authenticate, then re-check SHA-256. Returns (message_bytes, sha256_digest)."""
    if len(blob) < TAG_LEN + HASH_LEN:
        raise DecryptionError("The hidden data is too short to be valid.")
    ciphertext, tag = blob[:-TAG_LEN], blob[-TAG_LEN:]
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    cipher.update(aad)
    try:
        inner = cipher.decrypt_and_verify(ciphertext, tag)
    except ValueError:
        raise DecryptionError(
            "Could not decrypt: the passphrase is wrong, or the file was modified "
            "or re-compressed after the message was hidden."
        ) from None
    stored, data = inner[:HASH_LEN], inner[HASH_LEN:]
    computed = hashlib.sha256(data).digest()
    if not hmac.compare_digest(stored, computed):
        raise IntegrityError("SHA-256 mismatch: the recovered message is not the original.")
    return data, computed
