import pytest
from ebooklib import ITEM_DOCUMENT, epub
from typer.testing import CliRunner

from ditali.checkpoint import Checkpoint
from ditali.cli import app, detect_source_language, resolve_output, run_translation
from ditali.extractor import extract_blocks
from ditali.translator import Translation, TranslationError, Translator
from tests.fakes import FakeOllamaClient, RaisingClient


def make_translator(client=None):
    return Translator(model="fake", host="http://unused", client=client or FakeOllamaClient())


def all_text(path):
    book = epub.read_epub(str(path), options={"ignore_ncx": True})
    return b"".join(
        item.get_content() for item in book.get_items_of_type(ITEM_DOCUMENT)
    ).decode("utf-8")


def test_resolve_output_default(tmp_path):
    inp = tmp_path / "sach.epub"
    assert resolve_output(inp, None) == tmp_path / "sach.vi.epub"


def test_resolve_output_directory(tmp_path):
    inp = tmp_path / "sach.epub"
    outdir = tmp_path / "books"
    outdir.mkdir()
    assert resolve_output(inp, outdir) == outdir / "sach.vi.epub"


def test_resolve_output_explicit_file(tmp_path):
    inp = tmp_path / "sach.epub"
    assert resolve_output(inp, tmp_path / "x.epub") == tmp_path / "x.epub"


def test_detect_language_from_metadata(sample_epub):
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    assert detect_source_language(book, extract_blocks(book)) == "en"


def test_run_translation_end_to_end(sample_epub, tmp_path):
    out = tmp_path / "out.epub"
    stats = run_translation(
        sample_epub, out, make_translator(), source_lang=None, fresh=False,
        checkpoint_dir=tmp_path / "cp",
    )
    assert out.exists()
    assert stats["ok"] > 0 and stats["kept"] == 0

    text = all_text(out)
    assert "VI:The cat sat on the mat." in text
    assert 'print("keep me")' in text  # code untouched

    result = epub.read_epub(str(out), options={"ignore_ncx": True})
    assert result.get_metadata("DC", "language")[0][0] == "vi"
    assert result.get_metadata("DC", "title")[0][0].startswith("VI:")
    # checkpoint removed after success
    assert not list((tmp_path / "cp").glob("*.json"))


def test_run_translation_reports_progress(sample_epub, tmp_path):
    seen = []
    run_translation(
        sample_epub, tmp_path / "o.epub", make_translator(), None, False,
        checkpoint_dir=tmp_path / "cp",
        on_progress=lambda done, total: seen.append((done, total)),
    )
    assert seen[0][0] == 0
    assert seen[-1][0] == seen[-1][1]  # ends complete


def test_run_translation_resumes_from_checkpoint(sample_epub, tmp_path, monkeypatch):
    monkeypatch.setattr("ditali.translator.time.sleep", lambda s: None)
    cp_dir = tmp_path / "cp"

    # first run dies on connection error -> checkpoint may be empty but path intact
    with pytest.raises(TranslationError):
        run_translation(
            sample_epub, tmp_path / "o.epub", make_translator(RaisingClient()),
            "en", False, checkpoint_dir=cp_dir,
        )

    # second run with a working client completes using the same checkpoint dir
    stats = run_translation(
        sample_epub, tmp_path / "o.epub", make_translator(), "en", False,
        checkpoint_dir=cp_dir,
    )
    assert (tmp_path / "o.epub").exists()
    assert stats["ok"] > 0


def _seed_checkpoint(sample_epub, cp_dir):
    """Pre-fill the checkpoint with a fake translation for the first block."""
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    first_block = extract_blocks(book)[0]
    cp = Checkpoint(sample_epub, model="fake", directory=cp_dir)
    cp.add([Translation(first_block.id, "SEEDED", "ok")])


def test_resume_skips_blocks_already_in_checkpoint(sample_epub, tmp_path):
    cp_dir = tmp_path / "cp"
    _seed_checkpoint(sample_epub, cp_dir)
    run_translation(
        sample_epub, tmp_path / "o.epub", make_translator(), "en", False,
        checkpoint_dir=cp_dir,
    )
    assert "SEEDED" in all_text(tmp_path / "o.epub")


def test_model_mismatch_warns(sample_epub, tmp_path):
    cp_dir = tmp_path / "cp"
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    first_block = extract_blocks(book)[0]
    cp = Checkpoint(sample_epub, model="other-model", directory=cp_dir)
    cp.add([Translation(first_block.id, "SEEDED", "ok")])

    warnings = []
    stats = run_translation(
        sample_epub, tmp_path / "o.epub", make_translator(), "en", False,
        checkpoint_dir=cp_dir,
        on_warning=warnings.append,
    )
    assert len(warnings) == 1
    assert "other-model" in warnings[0] and "fake" in warnings[0]
    assert (tmp_path / "o.epub").exists()
    assert stats["ok"] > 0


def test_run_translation_creates_output_dir(sample_epub, tmp_path):
    out = tmp_path / "new" / "sub" / "o.epub"
    run_translation(
        sample_epub, out, make_translator(), "en", False,
        checkpoint_dir=tmp_path / "cp",
    )
    assert out.exists()


def test_invalid_source_lang_raises(sample_epub, tmp_path):
    with pytest.raises(TranslationError):
        run_translation(
            sample_epub, tmp_path / "o.epub", make_translator(), "fr", False,
            checkpoint_dir=tmp_path / "cp",
        )


def test_translate_missing_input_gives_vietnamese_error(tmp_path):
    runner = CliRunner()
    result = runner.invoke(app, ["translate", str(tmp_path / "nonexistent.epub")])
    assert result.exit_code == 1
    assert "Không tìm thấy file" in result.output


def test_fresh_retranslates_everything(sample_epub, tmp_path):
    cp_dir = tmp_path / "cp"
    _seed_checkpoint(sample_epub, cp_dir)
    run_translation(
        sample_epub, tmp_path / "o.epub", make_translator(), "en", True,
        checkpoint_dir=cp_dir,
    )
    assert "SEEDED" not in all_text(tmp_path / "o.epub")
