import sys

import pytest
from ebooklib import ITEM_DOCUMENT, epub
from typer.testing import CliRunner

from ditali.checkpoint import Checkpoint
from ditali.cli import app, detect_source_language, is_same_file, resolve_output, run_translation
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


def test_is_same_file_true_for_identical_path(tmp_path):
    inp = tmp_path / "sach.epub"
    inp.write_text("data")
    assert is_same_file(inp, inp) is True


def test_is_same_file_false_for_different_files(tmp_path):
    inp = tmp_path / "sach.epub"
    out = tmp_path / "sach.vi.epub"
    inp.write_text("data")
    out.write_text("other")
    assert is_same_file(inp, out) is False


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_is_same_file_true_via_symlink(tmp_path):
    # Simulates a case-insensitive filesystem (e.g. macOS APFS) where
    # output_path.resolve() == input_file.resolve() would miss the collision
    # because the paths differ only in case; a symlink is a portable stand-in
    # that also points at the same underlying inode.
    inp = tmp_path / "Sach.epub"
    inp.write_text("data")
    out = tmp_path / "sach.epub"
    out.symlink_to(inp)
    assert is_same_file(inp, out) is True


def test_is_same_file_false_when_output_does_not_exist(tmp_path):
    inp = tmp_path / "sach.epub"
    inp.write_text("data")
    out = tmp_path / "does-not-exist.epub"
    assert is_same_file(inp, out) is False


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


def test_translate_malformed_config_gives_vietnamese_error(sample_epub, monkeypatch):
    import ditali.cli as cli_module
    from ditali.config import ConfigError

    def boom():
        raise ConfigError("File cấu hình lỗi cú pháp: /fake/config.toml")

    monkeypatch.setattr(cli_module, "load_config", boom)
    runner = CliRunner()
    result = runner.invoke(app, ["translate", str(sample_epub)])
    assert result.exit_code == 1
    assert "lỗi cú pháp" in result.output
    assert "Traceback" not in result.output


def test_check_malformed_config_gives_vietnamese_error(monkeypatch):
    import ditali.cli as cli_module
    from ditali.config import ConfigError

    def boom():
        raise ConfigError("File cấu hình lỗi cú pháp: /fake/config.toml")

    monkeypatch.setattr(cli_module, "load_config", boom)
    runner = CliRunner()
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 1
    assert "lỗi cú pháp" in result.output
    assert "Traceback" not in result.output


def test_run_translation_corrupt_epub_raises_translation_error(tmp_path):
    bad = tmp_path / "corrupt.epub"
    bad.write_bytes(b"garbage")
    with pytest.raises(TranslationError, match="EPUB"):
        run_translation(
            bad, tmp_path / "o.epub", make_translator(), None, False,
            checkpoint_dir=tmp_path / "cp",
        )


def test_run_translation_unreadable_input_raises_translation_error(sample_epub, tmp_path, monkeypatch):
    import ditali.checkpoint as checkpoint_module

    def boom(path):
        raise OSError("permission denied")

    monkeypatch.setattr(checkpoint_module, "file_key", boom)
    with pytest.raises(TranslationError, match="đọc"):
        run_translation(
            sample_epub, tmp_path / "o.epub", make_translator(), "en", False,
            checkpoint_dir=tmp_path / "cp",
        )


def test_run_translation_write_failure_raises_translation_error(sample_epub, tmp_path, monkeypatch):
    import ditali.cli as cli_module

    def boom(book, output_path):
        raise OSError("disk full")

    monkeypatch.setattr(cli_module.builder, "write_book", boom)
    with pytest.raises(TranslationError, match="ghi"):
        run_translation(
            sample_epub, tmp_path / "o.epub", make_translator(), "en", False,
            checkpoint_dir=tmp_path / "cp",
        )


def test_fresh_retranslates_everything(sample_epub, tmp_path):
    cp_dir = tmp_path / "cp"
    _seed_checkpoint(sample_epub, cp_dir)
    run_translation(
        sample_epub, tmp_path / "o.epub", make_translator(), "en", True,
        checkpoint_dir=cp_dir,
    )
    assert "SEEDED" not in all_text(tmp_path / "o.epub")


def test_page_range_translates_only_selected_documents(sample_epub, tmp_path):
    out = tmp_path / "o.epub"
    run_translation(
        sample_epub, out, make_translator(), "en", False,
        checkpoint_dir=tmp_path / "cp",
        start_page=2, end_page=2,
    )
    text = all_text(out)
    assert "VI:The end of the story." in text  # ch2 translated
    assert "The cat sat on the mat." in text  # ch1 kept original
    assert "VI:The cat" not in text


def test_partial_page_range_keeps_title_and_toc_untranslated(sample_epub, tmp_path):
    out = tmp_path / "o.epub"
    run_translation(
        sample_epub, out, make_translator(), "en", False,
        checkpoint_dir=tmp_path / "cp",
        start_page=2,
    )
    result = epub.read_epub(str(out), options={"ignore_ncx": True})
    assert result.get_metadata("DC", "title")[0][0] == "A Little Book"


def test_full_page_range_behaves_like_no_range(sample_epub, tmp_path):
    out = tmp_path / "o.epub"
    run_translation(
        sample_epub, out, make_translator(), "en", False,
        checkpoint_dir=tmp_path / "cp",
        start_page=1, end_page=2,
    )
    result = epub.read_epub(str(out), options={"ignore_ncx": True})
    assert result.get_metadata("DC", "title")[0][0].startswith("VI:")


def test_page_range_beyond_book_raises(sample_epub, tmp_path):
    with pytest.raises(TranslationError, match="2"):
        run_translation(
            sample_epub, tmp_path / "o.epub", make_translator(), "en", False,
            checkpoint_dir=tmp_path / "cp",
            start_page=5,
        )


def test_page_range_progress_counts_selected_blocks_only(sample_epub, tmp_path):
    seen = []
    run_translation(
        sample_epub, tmp_path / "o.epub", make_translator(), "en", False,
        checkpoint_dir=tmp_path / "cp",
        start_page=2, end_page=2,
        on_progress=lambda done, total: seen.append((done, total)),
    )
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    ch2_blocks = [b for b in extract_blocks(book) if b.doc_href == "ch2.xhtml"]
    assert seen[-1] == (len(ch2_blocks), len(ch2_blocks))


def test_translate_cli_rejects_start_after_end(sample_epub):
    runner = CliRunner()
    result = runner.invoke(
        app, ["translate", str(sample_epub), "--start-page", "5", "--end-page", "2"]
    )
    assert result.exit_code == 2
    assert "start-page" in result.output


def test_translate_cli_rejects_zero_page(sample_epub):
    runner = CliRunner()
    result = runner.invoke(app, ["translate", str(sample_epub), "--start-page", "0"])
    assert result.exit_code == 2
