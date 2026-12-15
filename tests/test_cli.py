from securestego.cli import main
from tests.helpers import make_image, make_wav


def test_cli_roundtrip_image(tmp_path, capsys):
    cover = tmp_path / "cover.png"
    cover.write_bytes(make_image())
    assert main(["hide", "-c", str(cover), "-m", "cli secret", "-p", "pw"]) == 0
    stego = tmp_path / "cover_stego.webp"
    assert stego.exists()
    capsys.readouterr()
    assert main(["extract", "-s", str(stego), "-p", "pw"]) == 0
    assert "cli secret" in capsys.readouterr().out


def test_cli_roundtrip_audio_with_files(tmp_path):
    cover = tmp_path / "a.wav"
    cover.write_bytes(make_wav())
    msg = tmp_path / "secret.txt"
    msg.write_text("from a file", encoding="utf-8")
    out = tmp_path / "out.wav"
    assert main(["hide", "-c", str(cover), "-f", str(msg), "-o", str(out), "-p", "pw"]) == 0
    dest = tmp_path / "recovered.txt"
    assert main(["extract", "-s", str(out), "-o", str(dest), "-p", "pw"]) == 0
    assert dest.read_text(encoding="utf-8") == "from a file"


def test_cli_errors_are_clean(tmp_path, capsys):
    cover = tmp_path / "c.png"
    cover.write_bytes(make_image())
    assert main(["hide", "-c", str(cover), "-m", "x", "-p", "pw", "-o", str(tmp_path / "o.jpg")]) == 1
    assert main(["extract", "-s", str(cover), "-p", "pw"]) == 1
    assert main(["capacity", "-c", str(tmp_path / "missing.png")]) == 1
    assert "error:" in capsys.readouterr().err
