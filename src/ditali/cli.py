from __future__ import annotations

import tempfile
from collections import Counter
from pathlib import Path
from typing import Callable, Optional

import typer
from ebooklib import epub
from rich.console import Console
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn, TimeRemainingColumn

from . import builder
from .audiobook import (
    FFMPEG_HINT,
    AudiobookError,
    build_m4b,
    find_ffmpeg,
    write_silence,
    write_wav,
)
from .checkpoint import AudioCache, Checkpoint
from .chunker import chunk_blocks
from .config import ConfigError, load_config
from .converter import ConverterError, convert_to_epub, find_ebook_convert, needs_conversion
from .extractor import Block, extract_blocks, select_page_range
from .lang import detect_language
from .speaker import TTS_INSTALL_HINT, Speaker, SpeakerError, bundled_voice, resolve_voice
from .translator import LANG_NAMES, TranslationError, Translator, make_batches, strip_tags

app = typer.Typer(help="Dịch ebook Anh/Đức sang tiếng Việt bằng model local (Ollama).")
console = Console()


def resolve_output(input_file: Path, output: Path | None) -> Path:
    default_name = input_file.stem + ".vi.epub"
    if output is None:
        return input_file.with_name(default_name)
    if output.is_dir():
        return output / default_name
    return output


def is_same_file(input_file: Path, output_path: Path) -> bool:
    """True if output_path resolves to the same file as input_file.

    Path.resolve() equality alone misses case-only differences on
    case-insensitive filesystems (e.g. macOS APFS), where two differently
    cased paths point at the same inode. os.path.samefile catches that,
    but only when output_path actually exists.
    """
    if output_path.resolve() == input_file.resolve():
        return True
    return output_path.exists() and output_path.samefile(input_file)


def detect_source_language(book: epub.EpubBook, blocks: list[Block]) -> str:
    meta = book.get_metadata("DC", "language")
    if meta:
        code = str(meta[0][0])[:2].lower()
        if code in ("en", "de"):
            return code
    guess = detect_language([strip_tags(b.inner_html) for b in blocks[:10]])
    if guess:
        return guess
    raise TranslationError(
        "Không xác định được ngôn ngữ nguồn — chạy lại với --from en hoặc --from de."
    )


def _translate_metadata(book, translator: Translator, lang: str) -> tuple[str | None, dict[str, str]]:
    """Translate the book title and TOC labels as plain text."""
    title_meta = book.get_metadata("DC", "title")
    title = title_meta[0][0] if title_meta else None
    candidates = ([title] if title else []) + builder.collect_toc_titles(book)
    unique = [t for t in dict.fromkeys(candidates) if t and t.strip()]
    if not unique:
        return None, {}
    pseudo = [Block(f"__meta__#{i}", "__meta__", i, text) for i, text in enumerate(unique)]
    mapping: dict[str, str] = {}
    for batch in make_batches(pseudo):
        for t in translator.translate_batch(batch, lang):
            index = int(t.block_id.split("#")[1])
            mapping[unique[index]] = strip_tags(t.text)
    return title, mapping


def run_translation(
    epub_path: Path,
    output_path: Path,
    translator: Translator,
    source_lang: str | None,
    fresh: bool,
    start_page: int | None = None,
    end_page: int | None = None,
    checkpoint_key_path: Path | None = None,
    checkpoint_dir: Path | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    on_warning: Callable[[str], None] | None = None,
) -> dict[str, int]:
    if source_lang is not None and source_lang not in LANG_NAMES:
        raise TranslationError(
            f"Ngôn ngữ nguồn không hỗ trợ: {source_lang} — chỉ nhận en hoặc de."
        )
    try:
        book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
    except Exception as error:
        raise TranslationError(
            f"Không đọc được file EPUB (file hỏng?): {error}"
        ) from error
    blocks = extract_blocks(book)
    if not blocks:
        raise TranslationError("Không tìm thấy văn bản nào để dịch trong file này.")
    selected = select_page_range(blocks, start_page, end_page)
    if not selected:
        total_docs = len(dict.fromkeys(b.doc_href for b in blocks))
        raise TranslationError(
            f"Khoảng trang không trúng phần nào — sách chỉ có {total_docs} trang "
            "(mỗi trang là một document/chương trong EPUB)."
        )
    lang = source_lang or detect_source_language(book, selected)

    try:
        cp = Checkpoint(checkpoint_key_path or epub_path, translator.model, directory=checkpoint_dir)
    except OSError as error:
        raise TranslationError(f"Không đọc được file: {error}") from error
    if fresh:
        cp.delete()
    elif cp.stored_model and cp.stored_model != translator.model and on_warning:
        on_warning(
            f"Checkpoint cũ dùng model {cp.stored_model}, giờ dùng {translator.model} — "
            "bản dịch sẽ lẫn hai model. Dùng --fresh nếu muốn dịch lại từ đầu."
        )

    pending = [b for b in selected if b.id not in cp.translations]
    total = len(selected)
    done = total - len(pending)
    if on_progress:
        on_progress(done, total)
    for batch in make_batches(pending):
        cp.add(translator.translate_batch(batch, lang))
        done += len(batch)
        if on_progress:
            on_progress(done, total)

    # Partial range: leave title/TOC untranslated so the table of contents
    # doesn't point at untranslated chapters with Vietnamese labels.
    if len(selected) == len(blocks):
        title, meta_map = _translate_metadata(book, translator, lang)
    else:
        title, meta_map = None, {}

    builder.translated_book(book, {bid: t.text for bid, t in cp.translations.items()})
    if title and title in meta_map:
        builder.set_title(book, meta_map[title])
    builder.apply_toc_titles(book, meta_map)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise TranslationError(
            f"Không tạo được thư mục đầu ra: {output_path.parent} ({error})"
        ) from error
    try:
        builder.write_book(book, output_path)
    except OSError as error:
        raise TranslationError(f"Không ghi được file đầu ra: {error}") from error

    stats = Counter(t.status for t in cp.translations.values())
    kept_ids = [bid for bid, t in cp.translations.items() if t.status == "kept"]
    cp.delete()
    result: dict = {status: stats.get(status, 0) for status in ("ok", "plain", "kept")}
    result["kept_ids"] = kept_ids
    return result


def resolve_speak_output(input_file: Path, output: Path | None) -> Path:
    default_name = input_file.stem + ".m4b"
    if output is None:
        return input_file.with_name(default_name)
    if output.is_dir():
        return output / default_name
    return output


def detect_speak_language(book: epub.EpubBook, blocks: list[Block]) -> str:
    # Newest entry wins: ebooklib's set_language() appends rather than
    # replaces, so books touched by other tools can carry several entries.
    meta = book.get_metadata("DC", "language")
    for value, _ in reversed(meta or []):
        code = str(value)[:2].lower()
        if code in ("vi", "en", "de"):
            return code
    guess = detect_language([strip_tags(b.inner_html) for b in blocks[:10]])
    if guess:
        return guess
    raise SpeakerError(
        "Không xác định được ngôn ngữ sách — chạy lại với --lang vi, en hoặc de."
    )


def run_speak(
    epub_path: Path,
    output_path: Path,
    speaker: Speaker,
    lang: str | None,
    fresh: bool,
    checkpoint_key_path: Path | None = None,
    cache_directory: Path | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    on_warning: Callable[[str], None] | None = None,
    abort_after: int = 5,
) -> dict:
    try:
        book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
    except Exception as error:
        raise SpeakerError(f"Không đọc được file EPUB (file hỏng?): {error}") from error
    blocks = extract_blocks(book)
    if not blocks:
        raise SpeakerError("Không tìm thấy văn bản nào để đọc trong file này.")
    lang = lang or detect_speak_language(book, blocks)

    if speaker.voice_wav is None:
        voice = bundled_voice(lang)
        if voice:
            speaker.voice_wav, speaker.voice_text = voice
        elif on_warning:
            on_warning(
                f"Chưa có giọng mẫu đóng gói cho '{lang}' — giọng đọc có thể thay đổi "
                "giữa các đoạn. Dùng --voice/--voice-text để cố định giọng."
            )

    chapters, segments = chunk_blocks(blocks)
    params = {"model": speaker.model_id, "voice": str(speaker.voice_wav or ""), "lang": lang}
    try:
        cache = AudioCache(checkpoint_key_path or epub_path, params, directory=cache_directory)
        if fresh:
            cache.delete()
            cache = AudioCache(
                checkpoint_key_path or epub_path, params, directory=cache_directory
            )
    except OSError as error:
        raise SpeakerError(f"Không đọc được file: {error}") from error

    pending = [s for s in segments if not cache.has(s.id)]
    total = len(segments)
    done = total - len(pending)
    if on_progress:
        on_progress(done, total)
    if pending:
        # Load the engine before the loop: a missing/broken install must
        # abort the run, not turn every segment into silence.
        sample_rate = speaker.sample_rate
    consecutive = 0
    for segment in pending:
        try:
            wav = speaker.synthesize(segment.text)
            write_wav(cache.wav_path(segment.id), wav, sample_rate)
            consecutive = 0
        except SpeakerError as error:
            consecutive += 1
            if consecutive >= abort_after:
                raise SpeakerError(
                    f"TTS hỏng {abort_after} đoạn liên tiếp, dừng lại — "
                    f"tiến độ đã lưu. Lỗi cuối: {error}"
                ) from error
            write_silence(cache.wav_path(segment.id), sample_rate)
            cache.mark_failed(segment.id)
        done += 1
        if on_progress:
            on_progress(done, total)

    title_meta = book.get_metadata("DC", "title")
    author_meta = book.get_metadata("DC", "creator")
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise SpeakerError(
            f"Không tạo được thư mục đầu ra: {output_path.parent} ({error})"
        ) from error
    build_m4b(
        [(cache.wav_path(s.id), s.chapter_index) for s in segments],
        [c.title for c in chapters],
        output_path,
        work_dir=cache.dir,
        title=str(title_meta[0][0]) if title_meta else None,
        author=str(author_meta[0][0]) if author_meta else None,
    )
    failed = sorted(cache.failed)
    cache.delete()
    return {"segments": len(segments), "failed": failed}


def _ensure_tts() -> None:
    import importlib.util

    if importlib.util.find_spec("voxcpm") is None:
        console.print(f"[red]✗ {TTS_INSTALL_HINT}[/]")
        raise typer.Exit(1)
    if find_ffmpeg() is None:
        console.print(f"[red]✗ {FFMPEG_HINT}[/]")
        raise typer.Exit(1)


def _list_model_names(client) -> list[str]:
    return [m.model for m in client.list().models]


def _ensure_ready(host: str, model: str) -> None:
    import ollama

    try:
        names = _list_model_names(ollama.Client(host=host))
    except Exception:
        console.print(
            f"[red]✗ Không kết nối được Ollama tại {host}.[/]\n"
            "  Cài từ https://ollama.com rồi chạy: ollama serve"
        )
        raise typer.Exit(1)
    if not any(n == model or n.split(":")[0] == model for n in names):
        console.print(f"[red]✗ Model {model} chưa có.[/]\n  Chạy: ollama pull {model}")
        raise typer.Exit(1)


@app.command()
def translate(
    input_file: Path = typer.Argument(...),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="File hoặc thư mục đầu ra"),
    source: Optional[str] = typer.Option(None, "--from", help="Ngôn ngữ nguồn: en hoặc de"),
    model: Optional[str] = typer.Option(None, "--model", help="Model Ollama"),
    fresh: bool = typer.Option(False, "--fresh", help="Bỏ checkpoint, dịch lại từ đầu"),
    start_page: Optional[int] = typer.Option(
        None, "--start-page", min=1, help="Dịch từ trang (document/chương) thứ N"
    ),
    end_page: Optional[int] = typer.Option(
        None, "--end-page", min=1, help="Dịch đến hết trang (document/chương) thứ N"
    ),
):
    """Dịch một ebook sang tiếng Việt, xuất ra EPUB."""
    if not input_file.is_file():
        console.print(f"[red]Không tìm thấy file: {input_file}[/]")
        raise typer.Exit(1)
    if source is not None and source not in ("en", "de"):
        console.print("[red]--from chỉ nhận en hoặc de[/]")
        raise typer.Exit(2)
    if start_page is not None and end_page is not None and start_page > end_page:
        console.print("[red]--start-page phải nhỏ hơn hoặc bằng --end-page[/]")
        raise typer.Exit(2)
    try:
        cfg = load_config()
    except ConfigError as error:
        console.print(f"[red]{error}[/]")
        raise typer.Exit(1)
    chosen_model = model or cfg.model
    output_path = resolve_output(input_file, output)
    if is_same_file(input_file, output_path):
        console.print("[red]Không ghi đè file gốc — chọn đường dẫn khác với -o.[/]")
        raise typer.Exit(1)

    _ensure_ready(cfg.ollama_host, chosen_model)
    translator = Translator(model=chosen_model, host=cfg.ollama_host)

    with tempfile.TemporaryDirectory() as tmp:
        source_epub = input_file
        if needs_conversion(input_file):
            console.print("Đang convert sang EPUB bằng Calibre…")
            try:
                source_epub = convert_to_epub(input_file, Path(tmp))
            except ConverterError as error:
                console.print(f"[red]{error}[/]")
                raise typer.Exit(1)

        progress = Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TimeRemainingColumn(),
            console=console,
        )
        try:
            with progress:
                task_id = progress.add_task("Đang dịch", total=None)
                stats = run_translation(
                    source_epub,
                    output_path,
                    translator,
                    source,
                    fresh,
                    start_page=start_page,
                    end_page=end_page,
                    checkpoint_key_path=input_file,
                    on_progress=lambda done, total: progress.update(
                        task_id, completed=done, total=total
                    ),
                    on_warning=lambda msg: console.print(f"[yellow]! {msg}[/]"),
                )
        except TranslationError as error:
            console.print(
                f"[red]{error}[/]\nTiến độ đã được lưu — chạy lại lệnh để tiếp tục."
            )
            raise typer.Exit(1)

    console.print(f"[green]✓ Xong:[/] {output_path}")
    console.print(
        f"  Block dịch OK: {stats['ok']} · mất định dạng inline: {stats['plain']} · "
        f"giữ nguyên gốc: {stats['kept']}"
    )
    if stats["kept"]:
        console.print(
            "[yellow]  Các block sau không dịch được, giữ nguyên bản gốc — nên soát tay:[/]"
        )
        for block_id in stats["kept_ids"]:
            console.print(f"    - {block_id}")


@app.command()
def speak(
    input_file: Path = typer.Argument(...),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="File hoặc thư mục đầu ra"),
    lang: Optional[str] = typer.Option(None, "--lang", help="Ngôn ngữ sách: vi, en hoặc de"),
    voice: Optional[Path] = typer.Option(None, "--voice", help="File audio mẫu để cố định giọng"),
    voice_text: Optional[str] = typer.Option(None, "--voice-text", help="Transcript của audio mẫu"),
    fresh: bool = typer.Option(False, "--fresh", help="Bỏ checkpoint, tạo lại từ đầu"),
):
    """Chuyển một ebook thành audiobook M4B bằng VoxCPM (cần cài ditali[tts])."""
    if not input_file.is_file():
        console.print(f"[red]Không tìm thấy file: {input_file}[/]")
        raise typer.Exit(1)
    if lang is not None and lang not in ("vi", "en", "de"):
        console.print("[red]--lang chỉ nhận vi, en hoặc de[/]")
        raise typer.Exit(2)
    _ensure_tts()
    output_path = resolve_speak_output(input_file, output)
    if is_same_file(input_file, output_path):
        console.print("[red]Không ghi đè file gốc — chọn đường dẫn khác với -o.[/]")
        raise typer.Exit(1)
    try:
        voice_wav, voice_transcript = (
            resolve_voice("", voice, voice_text) if voice else (None, None)
        )
    except SpeakerError as error:
        console.print(f"[red]{error}[/]")
        raise typer.Exit(2)
    speaker = Speaker(voice_wav=voice_wav, voice_text=voice_transcript)

    with tempfile.TemporaryDirectory() as tmp:
        source_epub = input_file
        if needs_conversion(input_file):
            console.print("Đang convert sang EPUB bằng Calibre…")
            try:
                source_epub = convert_to_epub(input_file, Path(tmp))
            except ConverterError as error:
                console.print(f"[red]{error}[/]")
                raise typer.Exit(1)

        progress = Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TimeRemainingColumn(),
            console=console,
        )
        try:
            with progress:
                task_id = progress.add_task("Đang đọc", total=None)
                stats = run_speak(
                    source_epub,
                    output_path,
                    speaker,
                    lang,
                    fresh,
                    checkpoint_key_path=input_file,
                    on_progress=lambda done, total: progress.update(
                        task_id, completed=done, total=total
                    ),
                    on_warning=lambda msg: console.print(f"[yellow]! {msg}[/]"),
                )
        except (SpeakerError, AudiobookError) as error:
            console.print(
                f"[red]{error}[/]\nTiến độ đã được lưu — chạy lại lệnh để tiếp tục."
            )
            raise typer.Exit(1)

    console.print(f"[green]✓ Xong:[/] {output_path}")
    ok = stats["segments"] - len(stats["failed"])
    console.print(f"  Đoạn đọc OK: {ok}/{stats['segments']}")
    if stats["failed"]:
        console.print(
            "[yellow]  Các đoạn sau lỗi TTS, đã thay bằng khoảng lặng — nên soát tay:[/]"
        )
        for segment_id in stats["failed"]:
            console.print(f"    - {segment_id}")


@app.command()
def check(
    model: Optional[str] = typer.Option(None, "--model", help="Model Ollama cần kiểm tra"),
):
    """Kiểm tra môi trường: Ollama, model, Calibre."""
    try:
        cfg = load_config()
    except ConfigError as error:
        console.print(f"[red]{error}[/]")
        raise typer.Exit(1)
    chosen_model = model or cfg.model
    problems = 0

    import ollama

    try:
        names = _list_model_names(ollama.Client(host=cfg.ollama_host))
        console.print(f"[green]✓[/] Ollama đang chạy tại {cfg.ollama_host}")
        if any(n == chosen_model or n.split(":")[0] == chosen_model for n in names):
            console.print(f"[green]✓[/] Model {chosen_model} đã có")
        else:
            problems += 1
            console.print(f"[red]✗[/] Model {chosen_model} chưa có — chạy: ollama pull {chosen_model}")
    except Exception:
        problems += 1
        console.print(
            f"[red]✗[/] Không kết nối được Ollama tại {cfg.ollama_host} — "
            "cài từ https://ollama.com rồi chạy: ollama serve"
        )

    if find_ebook_convert():
        console.print("[green]✓[/] Calibre (ebook-convert) đã có")
    else:
        console.print(
            "[yellow]![/] Chưa có Calibre — chỉ cần khi dịch PDF/MOBI/AZW3. "
            "Cài từ https://calibre-ebook.com/download"
        )

    import importlib.util

    if importlib.util.find_spec("voxcpm") is not None:
        console.print("[green]✓[/] TTS (voxcpm) đã cài")
    else:
        console.print(
            "[yellow]![/] Chưa cài TTS — chỉ cần cho lệnh speak. "
            "Cài: uv tool install --force 'ditali[tts]'"
        )
    if find_ffmpeg():
        console.print("[green]✓[/] ffmpeg đã có")
    else:
        console.print(
            "[yellow]![/] Chưa có ffmpeg — chỉ cần cho lệnh speak. "
            "Cài: brew install ffmpeg"
        )

    raise typer.Exit(1 if problems else 0)


if __name__ == "__main__":
    app()
