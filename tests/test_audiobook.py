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
