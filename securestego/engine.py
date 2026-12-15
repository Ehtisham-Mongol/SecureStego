"""High-level Hide / Extract operations. This is the module the GUI and CLI call."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field

import numpy as np

from . import crypto
from .bits import bits_to_bytes, bytes_to_bits, scatter_slots
from .carriers import Carrier, load_carrier
from .container import (HEADER_BITS, HEADER_LEN, MIN_BODY_LEN, OVERHEAD_BYTES,
                        pack_header, parse_header)
from .errors import CapacityError, NoHiddenDataError, StegoError
from .metrics import compare


@dataclass
class CapacityInfo:
    kind: str
    description: str
    slots: int
    max_message_bytes: int
    notes: list = field(default_factory=list)


@dataclass
class HideResult:
    data: bytes
    extension: str
    mime: str
    kind: str
    message_bytes: int
    max_message_bytes: int
    used_percent: float
    sha256: str
    metrics: dict
    notes: list


@dataclass
class ExtractResult:
    message: str
    sha256: str
    kind: str
    message_bytes: int


def _max_message_bytes(carrier: Carrier) -> int:
    return max(carrier.capacity // 8 - OVERHEAD_BYTES, 0)


def capacity_info(carrier_bytes: bytes) -> CapacityInfo:
    c = load_carrier(carrier_bytes)
    return CapacityInfo(c.kind, c.describe(), c.capacity, _max_message_bytes(c), list(c.notes))


def hide(carrier_bytes: bytes, message: str, passphrase: str,
         output_ext: str | None = None) -> HideResult:
    """Hide a message. `output_ext` forces a format; by default the most compact one is used."""
    if not message:
        raise StegoError("Enter a message to hide.")
    if not passphrase:
        raise StegoError("Enter a passphrase.")

    carrier = load_carrier(carrier_bytes)
    data = message.encode("utf-8")
    max_bytes = _max_message_bytes(carrier)
    if len(data) > max_bytes:
        raise CapacityError(
            f"The message is {len(data):,} bytes but this {carrier.kind} can hold at most "
            f"{max_bytes:,} bytes of text. Use a larger carrier or a shorter message."
        )

    body_len = crypto.HASH_LEN + len(data) + crypto.TAG_LEN
    salt, nonce = os.urandom(crypto.SALT_LEN), os.urandom(crypto.NONCE_LEN)
    header = pack_header(salt, nonce, body_len)
    key = crypto.derive_key(passphrase, salt)
    body = crypto.encrypt(data, key, nonce, header)

    stego = carrier.clone()
    stego.write(np.arange(HEADER_BITS, dtype=np.int64), bytes_to_bits(header))
    slots = scatter_slots(crypto.scatter_seed(key), HEADER_BITS, stego.capacity, body_len * 8)
    stego.write(slots, bytes_to_bits(body))

    out = stego.export(output_ext)
    check = extract(out.data, passphrase)          # end-to-end self-test of the finished file
    if check.message != message:
        raise StegoError("Internal self-check failed; the output was discarded.")

    used_bits = (HEADER_LEN + body_len) * 8
    return HideResult(
        data=out.data, extension=out.extension, mime=out.mime, kind=carrier.kind,
        message_bytes=len(data), max_message_bytes=max_bytes,
        used_percent=100 * used_bits / carrier.capacity,
        sha256=hashlib.sha256(data).hexdigest(),
        metrics=compare(carrier, stego), notes=list(carrier.notes),
    )


def extract(stego_bytes: bytes, passphrase: str) -> ExtractResult:
    if not passphrase:
        raise StegoError("Enter the passphrase.")
    carrier = load_carrier(stego_bytes)
    if carrier.capacity < HEADER_BITS + MIN_BODY_LEN * 8:
        raise NoHiddenDataError("No SecureStego message was found in this file.")

    header = parse_header(bits_to_bytes(carrier.read(np.arange(HEADER_BITS, dtype=np.int64))))
    room = (carrier.capacity - HEADER_BITS) // 8
    if not MIN_BODY_LEN <= header.body_len <= room:
        raise NoHiddenDataError("No valid SecureStego message was found in this file.")

    key = crypto.derive_key(passphrase, header.salt)
    slots = scatter_slots(crypto.scatter_seed(key), HEADER_BITS, carrier.capacity, header.body_len * 8)
    body = bits_to_bytes(carrier.read(slots))
    data, digest = crypto.decrypt(body, key, header.nonce, header.raw)
    try:
        message = data.decode("utf-8")
    except UnicodeDecodeError:
        raise StegoError("The decrypted data is not valid text.") from None
    return ExtractResult(message, digest.hex(), carrier.kind, len(data))
