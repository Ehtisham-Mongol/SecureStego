"""Command-line interface:  python -m securestego {hide,extract,capacity} ..."""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from . import __version__, engine
from .errors import StegoError


def _passphrase(args, confirm: bool) -> str:
    if args.passphrase:
        return args.passphrase
    pw = getpass.getpass("Passphrase: ")
    if confirm and getpass.getpass("Confirm passphrase: ") != pw:
        raise StegoError("Passphrases do not match.")
    return pw


def _cmd_hide(args) -> int:
    if args.message is not None:
        message = args.message
    elif args.message_file:
        message = Path(args.message_file).read_text(encoding="utf-8")
    else:
        raise StegoError("Give the secret with --message or --message-file.")

    carrier = Path(args.carrier)
    original = carrier.read_bytes()
    ext = None
    if args.output:
        ext = Path(args.output).suffix.lower().lstrip(".")
        if not ext:
            raise StegoError("The output file needs an extension, for example .webp, .jpg or .flac.")
    result = engine.hide(original, message, _passphrase(args, confirm=True), ext)

    out = Path(args.output) if args.output else carrier.with_name(f"{carrier.stem}_stego.{result.extension}")
    out.write_bytes(result.data)

    for note in result.notes:
        print(f"note: {note}")
    m = result.metrics
    psnr = "identical" if m["psnr_db"] is None else f"{m['psnr_db']:.1f} dB"
    print(f"Hidden {result.message_bytes:,} bytes in {out}")
    print(f"  file size     : {len(original):,} -> {len(result.data):,} bytes")
    print(f"  capacity used : {result.used_percent:.2f}% ({result.kind})")
    print(f"  quality       : PSNR {psnr}, max change {m['max_abs_diff']} per value")
    print(f"  message SHA-256: {result.sha256}")
    return 0


def _cmd_extract(args) -> int:
    result = engine.extract(Path(args.stego).read_bytes(), _passphrase(args, confirm=False))
    if args.output:
        Path(args.output).write_text(result.message, encoding="utf-8")
        print(f"Message written to {args.output}")
    else:
        print(result.message)
    print(f"[integrity verified, SHA-256 {result.sha256}]", file=sys.stderr)
    return 0


def _cmd_capacity(args) -> int:
    info = engine.capacity_info(Path(args.carrier).read_bytes())
    print(f"{info.kind}: {info.description}")
    print(f"room for about {info.max_message_bytes:,} bytes of text")
    for note in info.notes:
        print(f"note: {note}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="securestego",
        description="Encrypt a message with AES-256-GCM and hide it in an image (PNG/BMP/JPEG) or WAV file.",
    )
    p.add_argument("--version", action="version", version=f"SecureStego {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    h = sub.add_parser("hide", help="encrypt a message and hide it in a carrier file")
    h.add_argument("-c", "--carrier", required=True, help="cover image or WAV file")
    h.add_argument("-o", "--output", help="output file; its extension picks the format (default: <carrier>_stego with the most compact one)")
    h.add_argument("-m", "--message", help="the secret text")
    h.add_argument("-f", "--message-file", help="read the secret text from a file")
    h.add_argument("-p", "--passphrase", help="passphrase (prompted securely if omitted)")
    h.set_defaults(func=_cmd_hide)

    e = sub.add_parser("extract", help="recover and verify a hidden message")
    e.add_argument("-s", "--stego", required=True, help="stego image or audio file")
    e.add_argument("-o", "--output", help="write the message to a file instead of printing it")
    e.add_argument("-p", "--passphrase", help="passphrase (prompted securely if omitted)")
    e.set_defaults(func=_cmd_extract)

    c = sub.add_parser("capacity", help="show how much text a carrier can hold")
    c.add_argument("-c", "--carrier", required=True)
    c.set_defaults(func=_cmd_capacity)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except StegoError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"error: file not found: {exc.filename}", file=sys.stderr)
        return 1
