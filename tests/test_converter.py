import stat
import sys

import pytest

from ditali.converter import ConverterError, convert_to_epub, find_ebook_convert, needs_conversion


def test_needs_conversion():
    from pathlib import Path

    assert needs_conversion(Path("a.pdf"))
    assert needs_conversion(Path("a.MOBI"))
    assert needs_conversion(Path("a.azw3"))
    assert not needs_conversion(Path("a.epub"))
    assert not needs_conversion(Path("a.txt"))


@pytest.fixture
def fake_calibre(tmp_path, monkeypatch):
    """Put a fake ebook-convert on PATH that writes a marker output file."""
    if sys.platform == "win32":
        pytest.skip("stub script is POSIX-only")
    exe = tmp_path / "bin" / "ebook-convert"
    exe.parent.mkdir()
    exe.write_text('#!/bin/sh\necho fake-epub > "$2"\n')
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(exe.parent))
    return exe


def test_find_ebook_convert_on_path(fake_calibre):
    assert find_ebook_convert() == fake_calibre


def test_find_returns_none_when_absent(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert find_ebook_convert() is None


def test_convert_produces_epub(fake_calibre, tmp_path):
    src = tmp_path / "book.pdf"
    src.write_bytes(b"%PDF fake")
    out = convert_to_epub(src, tmp_path)
    assert out.name == "book.epub"
    assert out.exists()


def test_convert_times_out(tmp_path, monkeypatch):
    if sys.platform == "win32":
        pytest.skip("stub script is POSIX-only")
    exe = tmp_path / "bin" / "ebook-convert"
    exe.parent.mkdir()
    # Absolute path: PATH is monkeypatched to only the stub dir below.
    exe.write_text("#!/bin/sh\n/bin/sleep 5\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(exe.parent))
    src = tmp_path / "book.pdf"
    src.write_bytes(b"%PDF fake")
    with pytest.raises(ConverterError, match="quá"):
        convert_to_epub(src, tmp_path, timeout=0.2)


def test_convert_raises_when_calibre_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    src = tmp_path / "book.pdf"
    src.write_bytes(b"%PDF fake")
    with pytest.raises(ConverterError, match="calibre-ebook.com"):
        convert_to_epub(src, tmp_path)
