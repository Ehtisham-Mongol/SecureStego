# SecureStego

**Encrypted multi-media steganography suite.** Encrypt a secret message with AES-256-GCM, then hide it inside an image (PNG, BMP, JPEG) or an audio file (WAV, FLAC). The carrier looks and sounds unchanged, and only someone with the passphrase can recover the message.

Built for the Information Security course (BSCS, 7th semester) at Riphah International University, Islamabad.

<!-- Add a screenshot after your first run:
![SecureStego](docs/screenshot.png)
-->

## Why two layers

- **Steganography alone** hides that a message exists, but if someone finds and extracts the bits, the message is readable.
- **Encryption alone** protects the content, but an obviously encrypted file invites attention.

SecureStego encrypts first and conceals second, so you get confidentiality and concealment together.

## Features

- AES-256-GCM encryption with a key derived from your passphrase (PBKDF2-HMAC-SHA256, 600,000 rounds, random salt)
- LSB embedding in **PNG, BMP** (red/green/blue values, alpha untouched) and **WAV** (8, 16, 24 and 32-bit PCM, mono or stereo)
- JPEG covers stay JPEG: bits are hidden in the DCT coefficients, so the file keeps roughly its original size
- Compressed output that keeps every hidden bit: lossless WebP for PNG/BMP, FLAC for WAV
- Two integrity layers: the GCM authentication tag and an embedded SHA-256 hash of the message
- Keyed scatter: the encrypted bits are spread across the whole file in an order only the passphrase can reproduce
- Self-test on every hide: the finished file is read back and decrypted before you receive it
- Streamlit web interface with original-vs-stego comparison, quality metrics (PSNR, share of values changed), a map of changed pixels, and a live capacity meter
- Command-line interface for scripting
- Full Unicode support, including Urdu and emoji
- 69 automated tests

## Quick start

Requires Python 3.9 or newer.

**Windows (PowerShell)**

```powershell
git clone https://github.com/Malik-Zain-555/SecureStego.git
cd SecureStego
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m streamlit run app.py
```

**Linux / macOS**

```bash
git clone https://github.com/Malik-Zain-555/SecureStego.git
cd SecureStego
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The app opens at `http://localhost:8501`.

To try it immediately, open the **Extract** tab, upload `samples/demo_stego.png`, and enter the passphrase `SecureStego-Demo-2026`. Demo cover files can be regenerated with `python scripts/make_samples.py`.

## Using the app

**Hide:** upload an image or audio file, type the message, set a passphrase, and click *Encrypt and hide*. Download the stego file.

**Extract:** upload the stego file, enter the passphrase, and click *Extract and verify*. The message is shown only if both integrity checks pass.

## Command line

```bash
python -m securestego capacity -c samples/cover_landscape.png
python -m securestego hide -c samples/cover_landscape.png -m "meet at 9" -o secret.png
python -m securestego extract -s secret.png
```

If you leave out `-p`, the passphrase is prompted securely. Use `-f message.txt` to read the secret from a file. Without `-o`, the most compact format is used. With `-o`, the extension picks the format: `.webp`, `.png` or `.bmp` for PNG/BMP covers, `.jpg` for JPEG covers, and `.flac` or `.wav` for audio.

## How it works

**Hide**

1. Passphrase + random 16-byte salt → PBKDF2-HMAC-SHA256 → 256-bit key.
2. AES-256-GCM encrypts `SHA-256(message) || message` with a random 12-byte nonce.
3. A 38-byte header (format marker, version, salt, nonce, length) is written to the first least-significant bits, in order.
4. The encrypted body is written to the remaining least-significant bits, in a pseudo-random order derived from the key.
5. The file is compressed losslessly (WebP, FLAC, or the original JPEG coding).
6. The output file is read back and decrypted as a self-test.

**Extract**

1. Read the header, rebuild the key from the passphrase and stored salt, rebuild the same bit order.
2. Collect the bits and decrypt. A wrong passphrase or any modified bit fails the GCM tag.
3. Recompute SHA-256 and compare it with the embedded hash.
4. Show the message only if everything matches.

Each pixel value or audio sample changes by at most one step (in a JPEG, each DCT coefficient does). On the bundled landscape image, a short message gives a PSNR of about 83 dB, far beyond what the eye can notice.

### Design choices

- **GCM rather than CBC.** It authenticates the data, so tampering and wrong passphrases are detected instead of producing garbage.
- **The SHA-256 hash is stored inside the ciphertext.** A hash stored in the clear would let an attacker test guesses of the message without the passphrase.
- **The header is authenticated.** It is passed to GCM as associated data, so changing any header bit makes decryption fail.
- **File type is detected from content, not from the file name.**

## Limitations

This is a learning-grade tool. Be honest about what it does not do:

- **LSB hiding is fragile.** JPEG or MP3 re-compression, resizing, or sharing through apps that recompress (most messaging apps) destroys the message. Send the file as-is.
- **It does not defeat steganalysis.** Statistical tools can flag LSB embedding, and the header marker identifies SecureStego files. The encryption still keeps the content confidential.
- **Security depends on the passphrase.** Use a long one.
- **Text messages only.** Video steganography and detecting third-party stego files are out of scope.
- JPEG covers hold much less text than PNG covers of the same dimensions. CMYK JPEGs are converted to a lossless image, which is larger.
- Palette and grayscale PNG/BMP images are converted to RGB, so their output can be larger than the original.
- 32-bit WAV does not fit in FLAC and stays an uncompressed WAV.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The suite covers the crypto layer, tamper detection (header, body, wrong passphrase), every image mode, every PCM WAV layout, capacity edges, Unicode messages, the CLI, and the app loading.

## Project structure

```
app.py                    Streamlit interface
securestego/
  crypto.py               AES-256-GCM, PBKDF2, SHA-256 layer
  container.py            header format
  bits.py                 bit conversion and keyed slot selection
  carriers.py             image, JPEG and audio carriers (read/write LSBs)
  engine.py               hide / extract operations
  metrics.py              PSNR and changed-pixel map
  cli.py                  command-line interface
tests/                    pytest suite
scripts/make_samples.py   builds the demo cover files
samples/                  demo cover images, audio, and one stego image
```

## Tech stack

Python 3, PyCryptodome (AES-GCM), Pillow (images), jpeglib (JPEG coefficients), the standard `wave` module and soundfile (audio), `hashlib` (SHA-256, PBKDF2), NumPy (fast bit handling), Streamlit (interface), pytest.

## Authors

Zain and Ehtisham Hussain, BSCS 7th semester, Department of Computer Science, Riphah International University, Islamabad.
Instructor: Sir Yawar Abbas.
