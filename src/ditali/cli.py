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
from .checkpoint import Checkpoint
from .config import ConfigError, load_config
from .converter import ConverterError, convert_to_epub, find_ebook_convert, needs_conversion
from .extractor import Block, extract_blocks
from .lang import detect_language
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
    lang = source_lang or detect_source_language(book, blocks)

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

    pending = [b for b in blocks if b.id not in cp.translations]
    total = len(blocks)
    done = total - len(pending)
    if on_progress:
        on_progress(done, total)
    for batch in make_batches(pending):
        cp.add(translator.translate_batch(batch, lang))
        done += len(batch)
        if on_progress:
            on_progress(done, total)

    title, meta_map = _translate_metadata(book, translator, lang)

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
):
    """Dịch một ebook sang tiếng Việt, xuất ra EPUB."""
    if not input_file.is_file():
        console.print(f"[red]Không tìm thấy file: {input_file}[/]")
        raise typer.Exit(1)
    if source is not None and source not in ("en", "de"):
        console.print("[red]--from chỉ nhận en hoặc de[/]")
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

    raise typer.Exit(1 if problems else 0)


if __name__ == "__main__":
    app()
