"""Exceptions raised by SecureStego. Every message is safe to show to a user."""
from __future__ import annotations


class StegoError(Exception):
    """Base class for all expected SecureStego errors."""


class UnsupportedCarrierError(StegoError):
    """The carrier file cannot be read or is not a supported format."""


class CapacityError(StegoError):
    """The message does not fit inside the carrier."""


class NoHiddenDataError(StegoError):
    """The file does not contain a SecureStego payload."""


class DecryptionError(StegoError):
    """AES-GCM authentication failed (wrong passphrase, or the data was modified)."""


class IntegrityError(StegoError):
    """The SHA-256 of the decrypted message does not match the embedded hash."""
