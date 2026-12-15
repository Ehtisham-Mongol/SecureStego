"""SecureStego: Streamlit interface.  Run with:  streamlit run app.py"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from securestego import __version__, engine
from securestego.errors import StegoError
from securestego.metrics import difference_image

st.set_page_config(page_title="SecureStego", layout="wide")

CARRIER_TYPES = ["png", "bmp", "jpg", "jpeg", "wav", "flac"]
STEGO_TYPES = ["webp", "jpg", "jpeg", "flac", "png", "bmp", "wav"]


@st.cache_data(show_spinner=False)
def carrier_info(data: bytes):
    return engine.capacity_info(data)


def show_media(data: bytes, kind: str, mime: str = "audio/wav") -> None:
    if kind == "image":
        st.image(data)
    else:
        st.audio(data, format=mime)


def psnr_text(value) -> str:
    return "identical" if value is None else f"{value:.1f} dB"


st.title("SecureStego")
st.caption(
    f"Encrypted multi-media steganography suite · AES-256-GCM + LSB · v{__version__}"
)

tab_hide, tab_extract, tab_about = st.tabs(["Hide", "Extract", "How it works"])

# --------------------------------------------------------------------- HIDE
with tab_hide:
    left, right = st.columns(2, gap="large")

    with left:
        cover = st.file_uploader("Carrier file (image, WAV or FLAC audio)", type=CARRIER_TYPES, key="cover")
        message = st.text_area("Secret message", height=150, key="message")
        pw1 = st.text_input("Passphrase", type="password", key="pw1")
        pw2 = st.text_input("Confirm passphrase", type="password", key="pw2")
        if pw1 and len(pw1) < 8:
            st.warning("Short passphrases are easy to guess. Use 12+ characters or several random words.")

    info = None
    with right:
        if cover:
            try:
                info = carrier_info(cover.getvalue())
            except StegoError as exc:
                st.error(str(exc))
        if info:
            show_media(cover.getvalue(), info.kind, "audio/wav")
            st.caption(f"{info.kind.title()} · {info.description}")
            used = len(message.encode("utf-8"))
            if info.max_message_bytes > 0:
                st.progress(
                    min(used / info.max_message_bytes, 1.0),
                    text=f"Message size: {used:,} of {info.max_message_bytes:,} bytes available",
                )
                if used > info.max_message_bytes:
                    st.error("The message is too large for this carrier.")
            else:
                st.error("This file is too small to hide anything.")
            for note in info.notes:
                st.info(note)
        else:
            st.info("Upload a PNG, BMP, JPEG, WAV or FLAC file to see how much text it can hold.")

    ready = bool(info and message and pw1)
    if st.button("Encrypt and hide", type="primary", disabled=not ready):
        if pw1 != pw2:
            st.error("The two passphrases do not match.")
        else:
            try:
                with st.spinner("Deriving key, encrypting, embedding, verifying..."):
                    result = engine.hide(cover.getvalue(), message, pw1)
            except StegoError as exc:
                st.session_state.pop("hide_out", None)
                st.error(str(exc))
            else:
                st.session_state["hide_out"] = {
                    "result": result,
                    "original": cover.getvalue(),
                    "stem": Path(cover.name).stem,
                }

    out = st.session_state.get("hide_out")
    if out:
        res = out["result"]
        m = res.metrics
        st.divider()
        st.success("Done. The message is encrypted and hidden, and the finished file was extracted again to confirm it decrypts correctly.")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Quality (PSNR)", psnr_text(m["psnr_db"]))
        c2.metric("Values changed", f"{m['changed_pct']:.3f}%")
        c3.metric("Largest change", f"{m['max_abs_diff']} step")
        c4.metric("Capacity used", f"{res.used_percent:.2f}%")

        a, b = st.columns(2, gap="large")
        with a:
            st.subheader("Original")
            show_media(out["original"], res.kind, "audio/wav")
        with b:
            st.subheader("Stego (contains the message)")
            show_media(res.data, res.kind, res.mime)

        st.download_button(
            "Download stego file",
            data=res.data,
            file_name=f"{out['stem']}_stego.{res.extension}",
            mime=res.mime,
            type="primary",
        )
        before, after = len(out["original"]), len(res.data)
        st.caption(
            f"File size: {before / 1024:,.1f} KB → {after / 1024:,.1f} KB "
            f"({100 * (after - before) / before:+.1f}%), saved as {res.extension.upper()}"
        )
        st.caption(f"SHA-256 of the message: `{res.sha256}`")

        if res.kind == "image":
            with st.expander("Show exactly which pixels changed"):
                st.image(difference_image(out["original"], res.data))
                st.caption("White = at least one colour value changed. In a JPEG, one hidden bit slightly shifts a whole 8 x 8 block (16 x 16 for colour).")
        st.caption("Send the stego file as-is. Re-saving, compressing, resizing or sharing through apps that recompress (JPEG, MP3, most chat apps) destroys the message.")

# ------------------------------------------------------------------ EXTRACT
with tab_extract:
    stego = st.file_uploader("Stego file (the one you downloaded from the Hide tab)", type=STEGO_TYPES, key="stego")
    pw_ex = st.text_input("Passphrase", type="password", key="pw_ex")

    if st.button("Extract and verify", type="primary", disabled=not (stego and pw_ex)):
        try:
            with st.spinner("Reading bits, decrypting, verifying..."):
                st.session_state["extract_out"] = engine.extract(stego.getvalue(), pw_ex)
        except StegoError as exc:
            st.session_state["extract_out"] = str(exc)

    ex = st.session_state.get("extract_out")
    if isinstance(ex, str):
        st.error(ex)
    elif ex:
        st.success("Message recovered. AES-GCM authentication and the SHA-256 check both passed.")
        st.text_area("Recovered message", value=ex.message, height=170, key=f"recovered-{ex.sha256}")
        st.caption(f"SHA-256 of the message: `{ex.sha256}`")

# -------------------------------------------------------------------- ABOUT
with tab_about:
    s1, s2 = st.columns(2, gap="large")
    with s1:
        st.subheader("Hide")
        st.markdown(
            """
1. Your passphrase and a random salt go through **PBKDF2-HMAC-SHA256** (600,000 rounds) to make a 256-bit key.
2. The message is prefixed with its **SHA-256** hash and encrypted with **AES-256-GCM**.
3. The result is turned into bits.
4. A 38-byte header (format marker, salt, nonce, length) goes into the first least-significant bits. The encrypted body is **scattered** across the rest of the file in an order only the passphrase can reproduce.
5. The file is compressed **losslessly** (WebP for PNG/BMP, FLAC for WAV; a JPEG stays a JPEG), so no hidden bit is lost.
6. The finished file is read back and decrypted as a self-test before you get it.
"""
        )
    with s2:
        st.subheader("Extract")
        st.markdown(
            """
1. Read the header from the first bits.
2. Rebuild the key from your passphrase and the stored salt, then the same scatter order.
3. Collect the bits and decrypt. **A wrong passphrase or any modified bit fails the GCM tag.**
4. Re-compute SHA-256 and compare it with the embedded one.
5. Show the message only if both checks pass.
"""
        )

    st.subheader("Where the bits go")
    st.markdown(
        """
- **Image:** the lowest bit of each red, green and blue value (alpha is never touched). Each value changes by at most 1 out of 255.
- **JPEG image:** the lowest bit of the compressed (DCT) coefficients that are not 0 or 1. The file stays a JPEG of about the same size, but holds less text than a PNG.
- **Audio:** the lowest bit of each PCM sample (8, 16, 24 or 32-bit, mono or stereo). Each sample changes by at most one step.
"""
    )

    st.subheader("Honest limits")
    st.markdown(
        """
- LSB hiding is **fragile**: any lossy re-save (JPEG, MP3, resizing, most messaging apps) erases the message.
- It is **not hidden from steganalysis**. A forensic tool can flag LSB embedding statistically, and the header's format marker identifies SecureStego files. The AES-GCM layer is what keeps the content confidential even then.
- Security depends on the passphrase. Use a long one.
"""
    )
