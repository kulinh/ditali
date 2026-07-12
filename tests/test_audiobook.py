import wave

import numpy as np

from ditali.audiobook import (
    ffmetadata,
    find_ffmpeg,
    wav_duration_ms,
    write_silence,
    write_wav,
)


def test_write_wav_roundtrip(tmp_path):
    path = tmp_path / "a.wav"
    write_wav(path, np.zeros(16000, dtype=np.float32), 16000)
    with wave.open(str(path), "rb") as f:
        assert f.getnchannels() == 1
        assert f.getsampwidth() == 2
        assert f.getframerate() == 16000
        assert f.getnframes() == 16000


def test_write_wav_clips_out_of_range(tmp_path):
    path = tmp_path / "a.wav"
    write_wav(path, np.array([2.0, -2.0], dtype=np.float32), 16000)
    with wave.open(str(path), "rb") as f:
        assert f.getnframes() == 2  # no crash, values clipped


def test_write_silence_duration(tmp_path):
    path = tmp_path / "s.wav"
    write_silence(path, rate=16000, ms=500)
    assert wav_duration_ms(path) == 500


def test_wav_duration_ms(tmp_path):
    path = tmp_path / "a.wav"
    write_wav(path, np.zeros(8000, dtype=np.float32), 16000)
    assert wav_duration_ms(path) == 500


def test_ffmetadata_header_and_chapters():
    out = ffmetadata("My Book", "An Author", [("Ch 1", 0, 1000), ("Ch 2", 1000, 2500)])
    assert out.startswith(";FFMETADATA1\n")
    assert "title=My Book" in out
    assert "artist=An Author" in out
    assert out.count("[CHAPTER]") == 2
    assert "TIMEBASE=1/1000" in out
    assert "START=1000" in out and "END=2500" in out


def test_ffmetadata_escapes_special_chars():
    out = ffmetadata("A=B;C#D", None, [])
    assert "title=A\\=B\\;C\\#D" in out


def test_ffmetadata_without_metadata():
    out = ffmetadata(None, None, [])
    assert out == ";FFMETADATA1\n"


def test_find_ffmpeg_returns_path_or_none():
    result = find_ffmpeg()
    assert result is None or result.exists()


import subprocess

import pytest

from ditali.audiobook import AudiobookError, build_m4b

needs_ffmpeg = pytest.mark.skipif(find_ffmpeg() is None, reason="ffmpeg not installed")


@needs_ffmpeg
def test_build_m4b_produces_playable_file_with_chapters(tmp_path):
    wavs = []
    for i, chapter in enumerate([0, 0, 1]):
        p = tmp_path / f"seg{i}.wav"
        write_silence(p, rate=16000, ms=300)
        wavs.append((p, chapter))
    out = tmp_path / "book.m4b"
    build_m4b(wavs, ["Chương Một", "Chương Hai"], out, tmp_path,
              title="Sách Thử", author="Tác Giả")
    assert out.exists() and out.stat().st_size > 0
    probe = subprocess.run(
        [str(find_ffmpeg()), "-i", str(out), "-f", "null", "-"],
        capture_output=True, text=True,
    )
    assert "Chapter" in probe.stderr  # ffmpeg lists embedded chapters on stderr


@needs_ffmpeg
def test_build_m4b_bad_input_raises(tmp_path):
    bad = tmp_path / "bad.wav"
    bad.write_text("not a wav")
    with pytest.raises((AudiobookError, wave.Error)):
        build_m4b([(bad, 0)], ["Ch"], tmp_path / "out.m4b", tmp_path)


def test_build_m4b_without_ffmpeg_raises(tmp_path, monkeypatch):
    monkeypatch.setattr("ditali.audiobook.find_ffmpeg", lambda: None)
    with pytest.raises(AudiobookError, match="ffmpeg"):
        build_m4b([], [], tmp_path / "out.m4b", tmp_path)
