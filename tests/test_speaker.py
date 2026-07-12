from pathlib import Path

import pytest

from ditali.speaker import Speaker, SpeakerError, bundled_voice, resolve_voice
from tests.fakes import FakeVoxEngine


def test_synthesize_returns_audio():
    speaker = Speaker(engine=FakeVoxEngine(), retry_delay=0)
    wav = speaker.synthesize("Hello world.")
    assert len(wav) == 1600
    assert speaker.sample_rate == 16000


def test_synthesize_passes_voice_prompt(tmp_path):
    engine = FakeVoxEngine()
    captured = {}

    original = engine.generate

    def spy(text, **kwargs):
        captured.update(kwargs)
        return original(text, **kwargs)

    engine.generate = spy
    voice = tmp_path / "v.wav"
    voice.write_bytes(b"fake")
    speaker = Speaker(engine=engine, voice_wav=voice, voice_text="xin chào", retry_delay=0)
    speaker.synthesize("text")
    assert captured["prompt_wav_path"] == str(voice)
    assert captured["prompt_text"] == "xin chào"


def test_synthesize_retries_then_raises():
    engine = FakeVoxEngine(fail_texts=["boom"])
    speaker = Speaker(engine=engine, retry_delay=0)
    with pytest.raises(SpeakerError, match="3 lần"):
        speaker.synthesize("boom")
    assert len(engine.calls) == 3


def test_missing_voxcpm_gives_install_hint(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def blocked(name, *args, **kwargs):
        if name == "voxcpm":
            raise ImportError("No module named 'voxcpm'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    speaker = Speaker(retry_delay=0)
    with pytest.raises(SpeakerError, match="ditali\\[tts\\]"):
        speaker.synthesize("text")


def test_bundled_voice_missing_returns_none():
    assert bundled_voice("xx") is None


def test_bundled_voice_found(monkeypatch, tmp_path):
    (tmp_path / "vi.wav").write_bytes(b"fake")
    (tmp_path / "vi.txt").write_text("xin chào\n", encoding="utf-8")
    monkeypatch.setattr("ditali.speaker.VOICES_DIR", tmp_path)
    voice = bundled_voice("vi")
    assert voice == (tmp_path / "vi.wav", "xin chào")


def test_resolve_voice_requires_transcript(tmp_path):
    voice = tmp_path / "v.wav"
    voice.write_bytes(b"fake")
    with pytest.raises(SpeakerError, match="--voice-text"):
        resolve_voice("en", voice, None)


def test_resolve_voice_missing_file(tmp_path):
    with pytest.raises(SpeakerError, match="Không tìm thấy"):
        resolve_voice("en", tmp_path / "nope.wav", "text")


def test_resolve_voice_explicit_pair(tmp_path):
    voice = tmp_path / "v.wav"
    voice.write_bytes(b"fake")
    assert resolve_voice("en", voice, "hello") == (voice, "hello")


def test_resolve_voice_falls_back_to_none():
    assert resolve_voice("xx", None, None) == (None, None)
