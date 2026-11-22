"""Binary layout of the payload that is hidden in the carrier.

Header (38 bytes, written to the first 304 LSB slots, in order):

    magic "SSTG" | version | flags | salt (16) | nonce (12) | body length (uint32, big-endian)

Body (`body length` bytes, scattered over the remaining slots):

    AES-256-GCM ciphertext of  SHA-256(message) || message,  followed by the 16-byte tag

The header is passed to AES-GCM as associated data, so changing any header byte
makes decryption fail.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

from .crypto import HASH_LEN, NONCE_LEN, SALT_LEN, TAG_LEN
from .errors import NoHiddenDataError

MAGIC = b"SSTG"
VERSION = 1

_HEADER = struct.Struct(f">4sBB{SALT_LEN}s{NONCE_LEN}sI")
HEADER_LEN = _HEADER.size                      # 38 bytes
HEADER_BITS = HEADER_LEN * 8
MIN_BODY_LEN = HASH_LEN + TAG_LEN              # empty message
OVERHEAD_BYTES = HEADER_LEN + HASH_LEN + TAG_LEN


@dataclass(frozen=True)
class Header:
    salt: bytes
    nonce: bytes
    body_len: int
    raw: bytes


def pack_header(salt: bytes, nonce: bytes, body_len: int) -> bytes:
    return _HEADER.pack(MAGIC, VERSION, 0, salt, nonce, body_len)


def parse_header(raw: bytes) -> Header:
    magic, version, _flags, salt, nonce, body_len = _HEADER.unpack(raw)
    if magic != MAGIC:
        raise NoHiddenDataError("No SecureStego message was found in this file.")
    if version != VERSION:
        raise NoHiddenDataError(f"Unsupported SecureStego format version ({version}).")
    return Header(salt=salt, nonce=nonce, body_len=body_len, raw=raw)
