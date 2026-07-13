import pytest
from typer.testing import CliRunner

import ditali.cli as cli
from ditali.cli import app, detect_speak_language, resolve_speak_output, run_speak
from ditali.speaker import Speaker, SpeakerError
from tests.fakes import FakeVoxEngine


def make_speaker(engine=None):
    return Speaker(engine=engine or FakeVoxEngine(), retry_delay=0)


def fake_build_m4b(wavs, chapter_titles, output, work_dir, title=None, author=None, timeout=3600):
    output.write_bytes(b"m4b")
    fake_build_m4b.calls.append(
        {"wavs": wavs, "titles": chapter_titles, "title": title, "author": author}
    )


@pytest.fixture(autouse=True)
def patch_build(monkeypatch):
    fake_build_m4b.calls = []
    monkeypatch.setattr(cli, "build_m4b", fake_build_m4b)


def test_resolve_speak_output_default(tmp_path):
    assert resolve_speak_output(tmp_path / "sach.vi.epub", None) == tmp_path / "sach.vi.m4b"


def test_resolve_speak_output_directory(tmp_path):
    outdir = tmp_path / "books"
    outdir.mkdir()
    assert resolve_speak_output(tmp_path / "sach.epub", outdir) == outdir / "sach.m4b"


def test_detect_speak_language_prefers_metadata(sample_epub):
    from ebooklib import epub

    from ditali.extractor import extract_blocks

    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    book.set_language("vi")
    assert detect_speak_language(book, extract_blocks(book)) == "vi"


def test_run_speak_produces_m4b_and_stats(sample_epub, tmp_path):
    out = tmp_path / "book.m4b"
    stats = run_speak(sample_epub, out, make_speaker(), None, False,
                      cache_directory=tmp_path / "cache")
    assert out.exists()
    assert stats["segments"] >= 2  # sample fixture has 2 chapters
    assert stats["failed"] == []
    assert fake_build_m4b.calls[0]["title"] == "A Little Book"
    assert not (tmp_path / "cache").exists() or not any((tmp_path / "cache").iterdir())


def test_run_speak_failed_segment_becomes_silence(sample_epub, tmp_path):
    engine = FakeVoxEngine(fail_texts=["cat sat"])
    stats = run_speak(sample_epub, tmp_path / "b.m4b", make_speaker(engine), None, False,
                      cache_directory=tmp_path / "cache")
    assert len(stats["failed"]) == 1


def test_run_speak_resume_skips_done_segments(sample_epub, tmp_path):
    cache_dir = tmp_path / "cache"
    engine1 = FakeVoxEngine()
    run_speak(sample_epub, tmp_path / "b.m4b", make_speaker(engine1), None, False,
              cache_directory=cache_dir)
    first_calls = len(engine1.calls)

    def no_build(*args, **kwargs):
        raise RuntimeError("stop before packaging")

    import ditali.cli as cli_mod

    engine2 = FakeVoxEngine()
    orig = cli_mod.build_m4b
    cli_mod.build_m4b = no_build
    try:
        with pytest.raises(RuntimeError):
            run_speak(sample_epub, tmp_path / "b.m4b", make_speaker(engine2), None, False,
                      cache_directory=cache_dir)
    finally:
        cli_mod.build_m4b = orig
    # everything synthesized in run 3 must come from cache: zero new calls
    engine3 = FakeVoxEngine()
    run_speak(sample_epub, tmp_path / "b.m4b", make_speaker(engine3), None, False,
              cache_directory=cache_dir)
    assert first_calls > 0
    assert len(engine3.calls) == 0


def test_run_speak_fresh_regenerates(sample_epub, tmp_path):
    cache_dir = tmp_path / "cache"
    run_speak(sample_epub, tmp_path / "b.m4b", make_speaker(), None, False,
              cache_directory=cache_dir)
    engine = FakeVoxEngine()
    run_speak(sample_epub, tmp_path / "b.m4b", make_speaker(engine), None, True,
              cache_directory=cache_dir)
    assert len(engine.calls) > 0


def test_run_speak_aborts_after_consecutive_failures(sample_epub, tmp_path):
    # every segment fails: all fixture text contains a space
    engine = FakeVoxEngine(fail_texts=[" "])
    long_epub = sample_epub  # 2 segments only; lower the threshold via many failures
    with pytest.raises(SpeakerError):
        run_speak(long_epub, tmp_path / "b.m4b",
                  make_speaker(engine), None, False,
                  cache_directory=tmp_path / "cache", abort_after=2)


def test_speak_command_end_to_end(sample_epub, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_ensure_tts", lambda: None)
    monkeypatch.setattr(cli, "Speaker",
                        lambda **kwargs: Speaker(engine=FakeVoxEngine(), retry_delay=0))
    runner = CliRunner()
    result = runner.invoke(app, ["speak", str(sample_epub), "-o", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "sample.m4b").exists()
    assert "Xong" in result.output


def test_speak_command_rejects_bad_lang(sample_epub):
    runner = CliRunner()
    result = runner.invoke(app, ["speak", str(sample_epub), "--lang", "fr"])
    assert result.exit_code == 2


def test_speak_command_missing_file():
    runner = CliRunner()
    result = runner.invoke(app, ["speak", "nope.epub"])
    assert result.exit_code == 1


def test_check_reports_tts_status():
    runner = CliRunner()
    result = runner.invoke(app, ["check"])
    # voxcpm chưa cài trong env dev → phải có dòng nhắc TTS (dấu ✓ hoặc !)
    assert "TTS" in result.output
    assert "ffmpeg" in result.output
