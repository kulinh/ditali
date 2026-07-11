# Ditali Ebook Translator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A CLI (`ditali`) that translates EPUB/PDF/MOBI/AZW3 ebooks from English or German into Vietnamese, producing a formatting-preserving Vietnamese EPUB, using a local Ollama model (Gemma).

**Architecture:** Pipeline of isolated modules: `converter` (Calibre → EPUB) → `extractor` (EPUB → text blocks) → `translator` (Ollama batch translation with validation/fallback) → `checkpoint` (resume support) → `builder` (blocks → translated EPUB). `cli` wires them with Typer + Rich.

**Tech Stack:** Python ≥3.11, `uv`, `ebooklib`, `beautifulsoup4`, `ollama`, `typer`, `rich`, `platformdirs`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-07-11-ditali-ebook-translator-design.md`

## Global Constraints

- Python `>=3.11`; project managed with `uv`; src layout (`src/ditali/`).
- **Parser invariant:** every BeautifulSoup parse uses `"html.parser"` — extractor and builder MUST walk documents identically (same parser, same `iter_block_tags`) so block indices line up.
- Block id format: `f"{doc_href}#{index}"`. Metadata pseudo-blocks use `doc_href = "__meta__"`.
- `Translation.status` values: exactly `"ok"`, `"plain"`, `"kept"`.
- Default model `gemma3:12b`, default host `http://localhost:11434` — only in `config.py` constants, never hardcoded elsewhere.
- Never overwrite the input file. Default output: `<stem>.vi.epub` next to input.
- Checkpoint is keyed by the ORIGINAL input file bytes (not the Calibre-converted temp EPUB — conversion is not byte-deterministic).
- Batch limits: max 1500 chars, max 5 blocks per request. Ollama temperature 0.3.
- CLI user-facing messages in Vietnamese. Code, comments, commit messages in English.
- All commands below run from `/opt/ditali`. Run tests with `uv run pytest`.

---

### Task 1: Project scaffold + sample EPUB fixture

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/ditali/__init__.py`, `tests/__init__.py`, `tests/conftest.py`, `tests/test_fixture.py`

**Interfaces:**
- Produces: pytest fixture `sample_epub` (returns `Path` to a small English EPUB with 2 chapters, inline tags, a `pre/code` block, a numeric-only `<li>`, and a TOC). All later tasks' tests may use it.

- [ ] **Step 1: Write `pyproject.toml`**

```toml
[project]
name = "ditali"
version = "0.1.0"
description = "Translate ebooks (EN/DE) into Vietnamese using local Ollama models"
requires-python = ">=3.11"
dependencies = [
    "ebooklib>=0.18",
    "beautifulsoup4>=4.12",
    "ollama>=0.4",
    "typer>=0.12",
    "rich>=13",
    "platformdirs>=4",
]

[project.scripts]
ditali = "ditali.cli:app"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[dependency-groups]
dev = ["pytest>=8"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 2: Write `.gitignore`**

```
.venv/
__pycache__/
*.egg-info/
.pytest_cache/
dist/
```

- [ ] **Step 3: Write `src/ditali/__init__.py`**

```python
__version__ = "0.1.0"
```

Also create empty `tests/__init__.py`.

- [ ] **Step 4: Write `tests/conftest.py`**

```python
import pytest
from ebooklib import epub


@pytest.fixture
def sample_epub(tmp_path):
    """A small English EPUB: 2 chapters, inline tags, pre/code, numeric li, TOC."""
    book = epub.EpubBook()
    book.set_identifier("test-123")
    book.set_title("A Little Book")
    book.set_language("en")

    c1 = epub.EpubHtml(title="Chapter One", file_name="ch1.xhtml", lang="en")
    c1.content = (
        "<html><body>"
        "<h1>Chapter One</h1>"
        "<p>The cat sat on the mat.</p>"
        '<p>It was <em>very</em> happy, see the <a href="ch2.xhtml">note</a>.</p>'
        '<pre><code>print("keep me")</code></pre>'
        "</body></html>"
    )
    c2 = epub.EpubHtml(title="Chapter Two", file_name="ch2.xhtml", lang="en")
    c2.content = (
        "<html><body>"
        "<h1>Chapter Two</h1>"
        "<ul><li>First item of the list</li><li>42</li></ul>"
        "<p>The end of the story.</p>"
        "</body></html>"
    )
    book.add_item(c1)
    book.add_item(c2)
    book.toc = (
        epub.Link("ch1.xhtml", "Chapter One", "ch1"),
        epub.Link("ch2.xhtml", "Chapter Two", "ch2"),
    )
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", c1, c2]

    path = tmp_path / "sample.epub"
    epub.write_epub(str(path), book)
    return path
```

- [ ] **Step 5: Write `tests/test_fixture.py` (smoke test)**

```python
from ebooklib import epub


def test_sample_epub_opens(sample_epub):
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    assert book.get_metadata("DC", "title")[0][0] == "A Little Book"
```

- [ ] **Step 6: Install and run**

Run: `uv sync && uv run pytest -v`
Expected: 1 test PASS. (If `ebooklib` API differs, fix the fixture, not the test intent.)

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml .gitignore src tests uv.lock
git commit -m "feat: project scaffold with sample EPUB fixture"
```

---

### Task 2: Config module

**Files:**
- Create: `src/ditali/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `Config` dataclass: `model: str`, `ollama_host: str`
  - `load_config(path: Path | None = None) -> Config` — missing file → defaults
  - `config_path() -> Path`, `cache_dir() -> Path` (platformdirs-based)
  - Constants `APP_NAME = "ditali"`, `DEFAULT_MODEL = "gemma3:12b"`, `DEFAULT_HOST = "http://localhost:11434"`

- [ ] **Step 1: Write failing tests `tests/test_config.py`**

```python
from pathlib import Path

from ditali.config import Config, DEFAULT_HOST, DEFAULT_MODEL, load_config


def test_defaults_when_file_missing(tmp_path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg == Config(model=DEFAULT_MODEL, ollama_host=DEFAULT_HOST)


def test_reads_values_from_toml(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('model = "gemma3:27b"\nollama_host = "http://box:11434"\n')
    cfg = load_config(p)
    assert cfg.model == "gemma3:27b"
    assert cfg.ollama_host == "http://box:11434"


def test_partial_toml_keeps_defaults(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('model = "llama3"\n')
    cfg = load_config(p)
    assert cfg.model == "llama3"
    assert cfg.ollama_host == DEFAULT_HOST
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError: ditali.config`

- [ ] **Step 3: Implement `src/ditali/config.py`**

```python
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_cache_dir, user_config_dir

APP_NAME = "ditali"
DEFAULT_MODEL = "gemma3:12b"
DEFAULT_HOST = "http://localhost:11434"


@dataclass
class Config:
    model: str = DEFAULT_MODEL
    ollama_host: str = DEFAULT_HOST


def config_path() -> Path:
    return Path(user_config_dir(APP_NAME)) / "config.toml"


def cache_dir() -> Path:
    return Path(user_cache_dir(APP_NAME))


def load_config(path: Path | None = None) -> Config:
    path = path or config_path()
    if not path.exists():
        return Config()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return Config(
        model=data.get("model", DEFAULT_MODEL),
        ollama_host=data.get("ollama_host", DEFAULT_HOST),
    )
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_config.py -v`
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
git add src/ditali/config.py tests/test_config.py
git commit -m "feat: config loading with platformdirs defaults"
```

---

### Task 3: Extractor — blocks out of EPUB documents

**Files:**
- Create: `src/ditali/extractor.py`
- Test: `tests/test_extractor.py`

**Interfaces:**
- Consumes: `sample_epub` fixture (Task 1)
- Produces:
  - `Block` frozen dataclass: `id: str`, `doc_href: str`, `index: int`, `inner_html: str`
  - `iter_block_tags(soup) -> Iterator[Tag]` — THE canonical document walk; builder (Task 8) reuses it
  - `extract_blocks_from_html(html: str, doc_href: str) -> list[Block]`
  - `extract_blocks(book: epub.EpubBook) -> list[Block]` — skips nav items
  - `is_translatable(text: str) -> bool`
  - Constants `BLOCK_TAGS`, `SKIP_PARENTS`

- [ ] **Step 1: Write failing tests `tests/test_extractor.py`**

```python
from ebooklib import epub

from ditali.extractor import Block, extract_blocks, extract_blocks_from_html, is_translatable

HTML = (
    "<html><body>"
    "<h1>Title</h1>"
    "<p>First <em>styled</em> paragraph.</p>"
    "<p>   </p>"
    "<ul><li>An item</li><li>42</li></ul>"
    '<pre><code>x = 1</code></pre>'
    "<blockquote><p>Nested quote text.</p></blockquote>"
    "</body></html>"
)


def test_extracts_translatable_blocks_in_order():
    blocks = extract_blocks_from_html(HTML, "ch.xhtml")
    htmls = [b.inner_html for b in blocks]
    assert htmls == [
        "Title",
        "First <em>styled</em> paragraph.",
        "An item",
        "Nested quote text.",
    ]


def test_block_ids_are_href_hash_index():
    blocks = extract_blocks_from_html(HTML, "ch.xhtml")
    assert [b.id for b in blocks] == [f"ch.xhtml#{i}" for i in range(4)]
    assert blocks[0] == Block(id="ch.xhtml#0", doc_href="ch.xhtml", index=0, inner_html="Title")


def test_skips_pre_code_empty_and_numeric():
    blocks = extract_blocks_from_html(HTML, "ch.xhtml")
    joined = " ".join(b.inner_html for b in blocks)
    assert "x = 1" not in joined
    assert "42" not in joined


def test_innermost_block_wins():
    # blockquote>p: only the p is a block, not the blockquote
    blocks = extract_blocks_from_html(HTML, "ch.xhtml")
    assert blocks[3].inner_html == "Nested quote text."


def test_is_translatable():
    assert is_translatable("Hello")
    assert not is_translatable("   ")
    assert not is_translatable("42")
    assert not is_translatable("§ 12.3")


def test_extract_blocks_from_sample_epub(sample_epub):
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    blocks = extract_blocks(book)
    texts = [b.inner_html for b in blocks]
    assert "The cat sat on the mat." in texts
    assert 'It was <em>very</em> happy, see the <a href="ch2.xhtml">note</a>.' in texts
    assert "First item of the list" in texts
    # pre/code and numeric li skipped
    joined = " ".join(texts)
    assert "keep me" not in joined
    assert "42" not in [t.strip() for t in texts]
    # nav document skipped: no duplicate "Chapter One" beyond the h1s
    assert texts.count("Chapter One") == 1
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: FAIL with `ModuleNotFoundError: ditali.extractor`

- [ ] **Step 3: Implement `src/ditali/extractor.py`**

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

from bs4 import BeautifulSoup
from bs4.element import Tag
from ebooklib import ITEM_DOCUMENT, epub

BLOCK_TAGS = [
    "p", "h1", "h2", "h3", "h4", "h5", "h6",
    "li", "blockquote", "td", "th", "caption", "figcaption", "dt", "dd",
]
SKIP_PARENTS = {"pre", "code"}


@dataclass(frozen=True)
class Block:
    id: str
    doc_href: str
    index: int
    inner_html: str


def is_translatable(text: str) -> bool:
    return any(ch.isalpha() for ch in text)


def iter_block_tags(soup: BeautifulSoup) -> Iterator[Tag]:
    """Canonical walk: innermost BLOCK_TAGS with translatable text, doc order.

    builder.apply_to_html re-runs this walk to match blocks by index, so any
    change here must keep extraction and re-insertion in lockstep.
    """
    for tag in soup.find_all(BLOCK_TAGS):
        if tag.find(BLOCK_TAGS) is not None:
            continue
        if any(parent.name in SKIP_PARENTS for parent in tag.parents):
            continue
        if not is_translatable(tag.get_text()):
            continue
        yield tag


def extract_blocks_from_html(html: str, doc_href: str) -> list[Block]:
    soup = BeautifulSoup(html, "html.parser")
    return [
        Block(id=f"{doc_href}#{i}", doc_href=doc_href, index=i, inner_html=tag.decode_contents())
        for i, tag in enumerate(iter_block_tags(soup))
    ]


def _is_nav(item) -> bool:
    return isinstance(item, epub.EpubNav) or "nav" in (getattr(item, "properties", None) or [])


def extract_blocks(book: epub.EpubBook) -> list[Block]:
    blocks: list[Block] = []
    for item in book.get_items_of_type(ITEM_DOCUMENT):
        if _is_nav(item):
            continue
        html = item.get_content().decode("utf-8")
        blocks.extend(extract_blocks_from_html(html, item.get_name()))
    return blocks
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: 6 PASS. If the sample-epub test fails on serialization details (e.g. attribute order), loosen the assertion to substring checks — the intent is presence, not byte equality.

- [ ] **Step 5: Commit**

```bash
git add src/ditali/extractor.py tests/test_extractor.py
git commit -m "feat: block extractor with canonical document walk"
```

---

### Task 4: Language detection heuristic

**Files:**
- Create: `src/ditali/lang.py`
- Test: `tests/test_lang.py`

**Interfaces:**
- Produces: `detect_language(texts: list[str]) -> str | None` — returns `"en"`, `"de"`, or `None` when unsure.

- [ ] **Step 1: Write failing tests `tests/test_lang.py`**

```python
from ditali.lang import detect_language


def test_detects_english():
    assert detect_language(["The cat sat on the mat and it was happy."]) == "en"


def test_detects_german():
    assert detect_language(["Die Katze saß auf der Matte und sie war glücklich."]) == "de"


def test_none_when_unsure():
    assert detect_language(["12345 !!!"]) is None
    assert detect_language([]) is None
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_lang.py -v`
Expected: FAIL with `ModuleNotFoundError: ditali.lang`

- [ ] **Step 3: Implement `src/ditali/lang.py`**

```python
from __future__ import annotations

# Common stopwords; ambiguous words (e.g. "in") are counted for one side only.
EN_WORDS = {
    "the", "and", "of", "to", "in", "is", "was", "that", "it", "he", "she",
    "for", "with", "as", "his", "her", "on", "at", "by", "not", "this",
}
DE_WORDS = {
    "der", "die", "das", "und", "ist", "nicht", "mit", "ein", "eine", "zu",
    "den", "von", "sich", "des", "auf", "für", "im", "dem", "war", "sie", "er",
}


def detect_language(texts: list[str]) -> str | None:
    words = [
        w.strip(".,;:!?\"'()").lower()
        for text in texts
        for w in text.split()
    ]
    en = sum(w in EN_WORDS for w in words)
    de = sum(w in DE_WORDS for w in words)
    if en == de:
        return None
    return "en" if en > de else "de"
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_lang.py -v`
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
git add src/ditali/lang.py tests/test_lang.py
git commit -m "feat: EN/DE stopword language detection"
```

---

### Task 5: Translator — pure helpers (batching, prompt, parsing, validation)

**Files:**
- Create: `src/ditali/translator.py` (helpers only; `Translator` class comes in Task 6)
- Test: `tests/test_translator_helpers.py`

**Interfaces:**
- Consumes: `Block` (Task 3)
- Produces:
  - `Translation` dataclass: `block_id: str`, `text: str`, `status: str` (`"ok" | "plain" | "kept"`)
  - `TranslationError(Exception)`
  - `make_batches(blocks, max_chars=1500, max_blocks=5) -> list[list[Block]]`
  - `format_batch(blocks) -> str` — `[[1]] html\n\n[[2]] html…`
  - `parse_response(text: str, count: int) -> list[str] | None`
  - `tags_match(original: str, translated: str) -> bool`
  - `strip_tags(html: str) -> str`
  - `SYSTEM_PROMPT` (format placeholder `{source}`), `LANG_NAMES = {"en": "English", "de": "German"}`

- [ ] **Step 1: Write failing tests `tests/test_translator_helpers.py`**

```python
from ditali.extractor import Block
from ditali.translator import (
    format_batch,
    make_batches,
    parse_response,
    strip_tags,
    tags_match,
)


def blk(i, html):
    return Block(id=f"d#{i}", doc_href="d", index=i, inner_html=html)


def test_make_batches_respects_max_blocks():
    blocks = [blk(i, "short") for i in range(12)]
    batches = make_batches(blocks, max_chars=1500, max_blocks=5)
    assert [len(b) for b in batches] == [5, 5, 2]


def test_make_batches_respects_max_chars():
    blocks = [blk(i, "x" * 900) for i in range(3)]
    batches = make_batches(blocks, max_chars=1500, max_blocks=5)
    assert [len(b) for b in batches] == [1, 1, 1]


def test_make_batches_never_splits_a_block():
    blocks = [blk(0, "x" * 9000)]
    assert make_batches(blocks) == [blocks]


def test_format_batch_numbers_from_one():
    text = format_batch([blk(0, "Hello"), blk(1, "World <em>x</em>")])
    assert text == "[[1]] Hello\n\n[[2]] World <em>x</em>"


def test_parse_response_roundtrip():
    raw = "[[1]] Xin chào\n\n[[2]] Thế giới <em>x</em>"
    assert parse_response(raw, 2) == ["Xin chào", "Thế giới <em>x</em>"]


def test_parse_response_tolerates_preamble_and_order():
    raw = "Here you go:\n[[2]] Hai\n[[1]] Một"
    assert parse_response(raw, 2) == ["Một", "Hai"]


def test_parse_response_none_on_missing_block():
    assert parse_response("[[1]] chỉ một", 2) is None
    assert parse_response("no markers", 1) is None


def test_tags_match():
    assert tags_match("a <em>b</em> c", "x <em>y</em> z")
    assert not tags_match("a <em>b</em>", "a b")
    assert not tags_match('<a href="#">x</a>', "<em>x</em>")
    assert tags_match("plain", "thuần")


def test_strip_tags():
    assert strip_tags('It was <em>very</em> <a href="#">nice</a>.') == "It was very nice."
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_translator_helpers.py -v`
Expected: FAIL with `ModuleNotFoundError: ditali.translator`

- [ ] **Step 3: Implement helpers in `src/ditali/translator.py`**

```python
from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass

from bs4 import BeautifulSoup

from .extractor import Block

LANG_NAMES = {"en": "English", "de": "German"}

SYSTEM_PROMPT = """You are a professional literary translator. Translate the given text blocks from {source} into Vietnamese.

Rules:
- Translate into natural, fluent literary Vietnamese; preserve tone and meaning.
- Keep every HTML tag exactly as in the source; translate only the text between tags.
- Keep the [[n]] block markers. Output every block, in order, each starting with its [[n]] marker.
- Output nothing besides the translated blocks: no comments, no notes, no explanations."""

MARKER_RE = re.compile(r"\[\[(\d+)\]\]\s*(.*?)(?=\s*\[\[\d+\]\]|\Z)", re.S)


class TranslationError(Exception):
    pass


@dataclass
class Translation:
    block_id: str
    text: str
    status: str  # "ok" | "plain" | "kept"


def make_batches(
    blocks: list[Block], max_chars: int = 1500, max_blocks: int = 5
) -> list[list[Block]]:
    batches: list[list[Block]] = []
    current: list[Block] = []
    size = 0
    for block in blocks:
        too_big = size + len(block.inner_html) > max_chars or len(current) >= max_blocks
        if current and too_big:
            batches.append(current)
            current, size = [], 0
        current.append(block)
        size += len(block.inner_html)
    if current:
        batches.append(current)
    return batches


def format_batch(blocks: list[Block]) -> str:
    return "\n\n".join(f"[[{i + 1}]] {b.inner_html}" for i, b in enumerate(blocks))


def parse_response(text: str, count: int) -> list[str] | None:
    found = {int(n): t.strip() for n, t in MARKER_RE.findall(text)}
    if set(found) != set(range(1, count + 1)):
        return None
    return [found[i] for i in range(1, count + 1)]


def tag_signature(html: str) -> Counter:
    soup = BeautifulSoup(html, "html.parser")
    return Counter(tag.name for tag in soup.find_all(True))


def tags_match(original: str, translated: str) -> bool:
    return tag_signature(original) == tag_signature(translated)


def strip_tags(html: str) -> str:
    return BeautifulSoup(html, "html.parser").get_text()
```

(`time` import is used by Task 6's retry loop; leave it.)

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_translator_helpers.py -v`
Expected: 9 PASS

- [ ] **Step 5: Commit**

```bash
git add src/ditali/translator.py tests/test_translator_helpers.py
git commit -m "feat: translation batching, prompt, parsing and tag validation"
```

---

### Task 6: Translator class with fallback chain

**Files:**
- Modify: `src/ditali/translator.py` (append `Translator` class)
- Create: `tests/fakes.py`
- Test: `tests/test_translator.py`

**Interfaces:**
- Consumes: helpers from Task 5, `Block` from Task 3
- Produces:
  - `Translator(model: str, host: str, client=None)` — `client` injectable; default `ollama.Client(host=host)`
  - `Translator.translate_batch(blocks: list[Block], source_lang: str) -> list[Translation]` — never raises for bad model output (falls back), raises `TranslationError` only when Ollama is unreachable after 3 attempts
  - `tests/fakes.py`: `FakeOllamaClient(transform=None, garbage_calls=0)` and `RaisingClient` for later tasks

Fallback chain (spec §Luồng xử lý 5): batch attempt → 1 batch retry → per-block attempt → per-block plain-text attempt (`status="plain"`, result stripped of tags) → keep original (`status="kept"`).

- [ ] **Step 1: Write `tests/fakes.py`**

```python
import re
from types import SimpleNamespace

_BLOCK_RE = re.compile(r"\[\[(\d+)\]\]\s*(.*?)(?=\s*\[\[\d+\]\]|\Z)", re.S)


def _resp(content: str):
    return SimpleNamespace(message=SimpleNamespace(content=content))


class FakeOllamaClient:
    """Deterministic stand-in for ollama.Client.

    Echoes each [[n]] block back through `transform` (default: prefix 'VI:').
    The first `garbage_calls` chat() calls return unparseable text instead.
    """

    def __init__(self, transform=None, garbage_calls=0):
        self.transform = transform or (lambda s: f"VI:{s}")
        self.garbage_calls = garbage_calls
        self.calls = 0

    def chat(self, model, messages, options=None):
        self.calls += 1
        if self.calls <= self.garbage_calls:
            return _resp("I cannot help with markers today.")
        user = messages[-1]["content"]
        parts = [f"[[{n}]] {self.transform(t)}" for n, t in _BLOCK_RE.findall(user)]
        return _resp("\n\n".join(parts))


class RaisingClient:
    def chat(self, model, messages, options=None):
        raise ConnectionError("connection refused")
```

- [ ] **Step 2: Write failing tests `tests/test_translator.py`**

```python
import pytest

from ditali.extractor import Block
from ditali.translator import TranslationError, Translator
from tests.fakes import FakeOllamaClient, RaisingClient


def blk(i, html):
    return Block(id=f"d#{i}", doc_href="d", index=i, inner_html=html)


def make(client):
    return Translator(model="fake", host="http://unused", client=client)


def test_happy_path_batch():
    t = make(FakeOllamaClient())
    result = t.translate_batch([blk(0, "Hello"), blk(1, "Hi <em>you</em>")], "en")
    assert [r.status for r in result] == ["ok", "ok"]
    assert result[0].text == "VI:Hello"
    assert result[1].text == "VI:Hi <em>you</em>"
    assert [r.block_id for r in result] == ["d#0", "d#1"]


def test_garbage_once_recovers_on_batch_retry():
    client = FakeOllamaClient(garbage_calls=1)
    result = make(client).translate_batch([blk(0, "Hello")], "en")
    assert result[0].status == "ok"
    assert client.calls == 2


def test_tag_breaking_falls_back_to_plain():
    # transform drops all tags -> tags_match fails for tagged blocks at every
    # HTML attempt; the plain-text attempt succeeds with stripped source
    client = FakeOllamaClient(transform=lambda s: "VI plain")
    result = make(client).translate_batch([blk(0, "Hi <em>you</em>")], "en")
    assert result[0].status == "plain"
    assert result[0].text == "VI plain"


def test_permanent_garbage_keeps_original():
    client = FakeOllamaClient(garbage_calls=10**9)
    result = make(client).translate_batch([blk(0, "Hi <em>you</em>")], "en")
    assert result[0].status == "kept"
    assert result[0].text == "Hi <em>you</em>"


def test_connection_error_raises_translation_error(monkeypatch):
    monkeypatch.setattr("ditali.translator.time.sleep", lambda s: None)
    with pytest.raises(TranslationError):
        make(RaisingClient()).translate_batch([blk(0, "Hello")], "en")
```

- [ ] **Step 3: Run to verify failure**

Run: `uv run pytest tests/test_translator.py -v`
Expected: FAIL with `ImportError: cannot import name 'Translator'`

- [ ] **Step 4: Append `Translator` to `src/ditali/translator.py`**

```python
class Translator:
    def __init__(self, model: str, host: str, client=None):
        self.model = model
        self.host = host
        if client is None:
            import ollama

            client = ollama.Client(host=host)
        self.client = client

    def _chat(self, system: str, user: str) -> str:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = self.client.chat(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    options={"temperature": 0.3},
                )
                return response.message.content or ""
            except Exception as error:
                last_error = error
                time.sleep(2**attempt)
        raise TranslationError(
            f"Ollama request failed after 3 attempts: {last_error}"
        ) from last_error

    def _request(self, blocks: list[Block], source_lang: str) -> list[str] | None:
        system = SYSTEM_PROMPT.format(source=LANG_NAMES[source_lang])
        raw = self._chat(system, format_batch(blocks))
        return parse_response(raw, len(blocks))

    def translate_batch(self, blocks: list[Block], source_lang: str) -> list[Translation]:
        for _ in range(2):  # first attempt + one batch retry
            texts = self._request(blocks, source_lang)
            if texts is not None and all(
                tags_match(b.inner_html, t) for b, t in zip(blocks, texts)
            ):
                return [Translation(b.id, t, "ok") for b, t in zip(blocks, texts)]
        return [self._translate_single(b, source_lang) for b in blocks]

    def _translate_single(self, block: Block, source_lang: str) -> Translation:
        texts = self._request([block], source_lang)
        if texts is not None and tags_match(block.inner_html, texts[0]):
            return Translation(block.id, texts[0], "ok")
        plain = Block(block.id, block.doc_href, block.index, strip_tags(block.inner_html))
        texts = self._request([plain], source_lang)
        if texts is not None:
            return Translation(block.id, strip_tags(texts[0]), "plain")
        return Translation(block.id, block.inner_html, "kept")
```

- [ ] **Step 5: Run to verify pass**

Run: `uv run pytest tests/test_translator.py -v`
Expected: 5 PASS

- [ ] **Step 6: Commit**

```bash
git add src/ditali/translator.py tests/fakes.py tests/test_translator.py
git commit -m "feat: Translator with batch retry and per-block fallback chain"
```

---

### Task 7: Checkpoint — save/resume translation progress

**Files:**
- Create: `src/ditali/checkpoint.py`
- Test: `tests/test_checkpoint.py`

**Interfaces:**
- Consumes: `Translation` (Task 5), `cache_dir()` (Task 2)
- Produces:
  - `file_key(path: Path) -> str` — first 12 hex chars of sha256 of file bytes
  - `Checkpoint(source_path: Path, model: str, directory: Path | None = None)` — loads existing state on init; attributes `path: Path`, `model: str`, `stored_model: str | None`, `translations: dict[str, Translation]`
  - `Checkpoint.add(translations: list[Translation]) -> None` — merge + atomic save
  - `Checkpoint.delete() -> None` — remove state file and clear in-memory state

- [ ] **Step 1: Write failing tests `tests/test_checkpoint.py`**

```python
from ditali.checkpoint import Checkpoint, file_key
from ditali.translator import Translation


def make_source(tmp_path):
    p = tmp_path / "book.epub"
    p.write_bytes(b"fake epub bytes")
    return p


def test_file_key_stable_and_short(tmp_path):
    p = make_source(tmp_path)
    assert file_key(p) == file_key(p)
    assert len(file_key(p)) == 12


def test_add_persists_and_reloads(tmp_path):
    src = make_source(tmp_path)
    cp = Checkpoint(src, model="gemma3:12b", directory=tmp_path / "cache")
    cp.add([Translation("ch1#0", "Xin chào", "ok"), Translation("ch1#1", "b", "plain")])

    cp2 = Checkpoint(src, model="gemma3:12b", directory=tmp_path / "cache")
    assert cp2.stored_model == "gemma3:12b"
    assert cp2.translations["ch1#0"].text == "Xin chào"
    assert cp2.translations["ch1#1"].status == "plain"


def test_fresh_checkpoint_is_empty(tmp_path):
    cp = Checkpoint(make_source(tmp_path), model="m", directory=tmp_path / "cache")
    assert cp.translations == {}
    assert cp.stored_model is None


def test_delete_removes_file(tmp_path):
    src = make_source(tmp_path)
    cp = Checkpoint(src, model="m", directory=tmp_path / "cache")
    cp.add([Translation("a#0", "x", "ok")])
    assert cp.path.exists()
    cp.delete()
    assert not cp.path.exists()
    assert cp.translations == {}
    cp.delete()  # idempotent


def test_unicode_survives_roundtrip(tmp_path):
    src = make_source(tmp_path)
    cp = Checkpoint(src, model="m", directory=tmp_path / "cache")
    cp.add([Translation("a#0", "Đàn cò trắng bay lượn", "ok")])
    cp2 = Checkpoint(src, model="m", directory=tmp_path / "cache")
    assert cp2.translations["a#0"].text == "Đàn cò trắng bay lượn"
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_checkpoint.py -v`
Expected: FAIL with `ModuleNotFoundError: ditali.checkpoint`

- [ ] **Step 3: Implement `src/ditali/checkpoint.py`**

```python
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .config import cache_dir
from .translator import Translation


def file_key(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


class Checkpoint:
    def __init__(self, source_path: Path, model: str, directory: Path | None = None):
        directory = directory or cache_dir()
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / f"{file_key(source_path)}.json"
        self.model = model
        self.stored_model: str | None = None
        self.translations: dict[str, Translation] = {}
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.stored_model = data.get("model")
            self.translations = {
                block_id: Translation(block_id, entry["text"], entry["status"])
                for block_id, entry in data["blocks"].items()
            }

    def add(self, translations: list[Translation]) -> None:
        for t in translations:
            self.translations[t.block_id] = t
        self._save()

    def _save(self) -> None:
        data = {
            "model": self.model,
            "blocks": {
                t.block_id: {"text": t.text, "status": t.status}
                for t in self.translations.values()
            },
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def delete(self) -> None:
        self.path.unlink(missing_ok=True)
        self.translations = {}
        self.stored_model = None
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_checkpoint.py -v`
Expected: 5 PASS

- [ ] **Step 5: Commit**

```bash
git add src/ditali/checkpoint.py tests/test_checkpoint.py
git commit -m "feat: atomic JSON checkpoint keyed by source file hash"
```

---

### Task 8: Builder — write translations back into the EPUB

**Files:**
- Create: `src/ditali/builder.py`
- Test: `tests/test_builder.py`

**Interfaces:**
- Consumes: `iter_block_tags` (Task 3 — MUST reuse, do not re-implement the walk)
- Produces:
  - `apply_to_html(html: str, doc_href: str, translations: dict[str, str]) -> str` — `translations` maps block id → translated inner html; untranslated blocks stay untouched
  - `translated_book(book, translations: dict[str, str]) -> None` — mutates all non-nav content docs, sets `dc:language` to `vi`
  - `collect_toc_titles(book) -> list[str]`, `apply_toc_titles(book, mapping: dict[str, str]) -> None`
  - `set_title(book, title: str) -> None`
  - `write_book(book, output_path: Path) -> None`
  - `DC_NS = "http://purl.org/dc/elements/1.1/"`

- [ ] **Step 1: Write failing tests `tests/test_builder.py`**

```python
from ebooklib import epub

from ditali.builder import (
    apply_to_html,
    apply_toc_titles,
    collect_toc_titles,
    set_title,
    translated_book,
    write_book,
)
from ditali.extractor import extract_blocks

HTML = (
    "<html><body>"
    "<h1>Title</h1>"
    "<p>First <em>styled</em> paragraph.</p>"
    "<pre><code>x = 1</code></pre>"
    "</body></html>"
)


def test_apply_replaces_by_block_id():
    out = apply_to_html(
        HTML,
        "ch.xhtml",
        {"ch.xhtml#0": "Tiêu đề", "ch.xhtml#1": "Đoạn <em>kiểu</em> đầu tiên."},
    )
    assert "Tiêu đề" in out
    assert "Đoạn <em>kiểu</em> đầu tiên." in out
    assert "Title" not in out


def test_apply_leaves_untranslated_and_code_untouched():
    out = apply_to_html(HTML, "ch.xhtml", {"ch.xhtml#0": "Tiêu đề"})
    assert "First <em>styled</em> paragraph." in out
    assert "x = 1" in out


def test_apply_preserves_structure():
    out = apply_to_html(HTML, "ch.xhtml", {"ch.xhtml#0": "Tiêu đề"})
    for tag in ("<h1>", "<p>", "<pre>", "<code>"):
        assert tag in out


def test_translated_book_end_to_end(sample_epub, tmp_path):
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    blocks = extract_blocks(book)
    translations = {b.id: f"VI:{b.inner_html}" for b in blocks}

    translated_book(book, translations)
    set_title(book, "Cuốn Sách Nhỏ")
    apply_toc_titles(book, {"Chapter One": "Chương Một", "Chapter Two": "Chương Hai"})

    out = tmp_path / "out.epub"
    write_book(book, out)

    result = epub.read_epub(str(out), options={"ignore_ncx": True})
    assert result.get_metadata("DC", "language")[0][0] == "vi"
    assert result.get_metadata("DC", "title")[0][0] == "Cuốn Sách Nhỏ"

    contents = b"".join(
        item.get_content()
        for item in result.get_items_of_type(ITEM_DOCUMENT)
    ).decode("utf-8")
    assert "VI:The cat sat on the mat." in contents
    assert 'print("keep me")' in contents


def test_collect_toc_titles(sample_epub):
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    titles = collect_toc_titles(book)
    assert "Chapter One" in titles
    assert "Chapter Two" in titles
```

(Add `from ebooklib import ITEM_DOCUMENT, epub` at the top of the test file.)

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_builder.py -v`
Expected: FAIL with `ModuleNotFoundError: ditali.builder`

- [ ] **Step 3: Implement `src/ditali/builder.py`**

```python
from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup
from ebooklib import ITEM_DOCUMENT, epub

from .extractor import _is_nav, iter_block_tags

DC_NS = "http://purl.org/dc/elements/1.1/"


def _replace_inner_html(tag, new_html: str) -> None:
    fragment = BeautifulSoup(f"<wrap>{new_html}</wrap>", "html.parser").wrap
    tag.clear()
    for child in list(fragment.contents):
        tag.append(child)


def apply_to_html(html: str, doc_href: str, translations: dict[str, str]) -> str:
    soup = BeautifulSoup(html, "html.parser")
    # materialize before mutating; iter_block_tags order matches extractor's
    for index, tag in enumerate(list(iter_block_tags(soup))):
        key = f"{doc_href}#{index}"
        if key in translations:
            _replace_inner_html(tag, translations[key])
    return str(soup)


def translated_book(book: epub.EpubBook, translations: dict[str, str]) -> None:
    for item in book.get_items_of_type(ITEM_DOCUMENT):
        if _is_nav(item):
            continue
        html = item.get_content().decode("utf-8")
        new_html = apply_to_html(html, item.get_name(), translations)
        item.set_content(new_html.encode("utf-8"))
    book.metadata.setdefault(DC_NS, {})["language"] = [("vi", {})]


def collect_toc_titles(book: epub.EpubBook) -> list[str]:
    titles: list[str] = []

    def walk(entries):
        for entry in entries:
            if isinstance(entry, tuple):
                section, children = entry
                titles.append(section.title)
                walk(children)
            else:
                titles.append(entry.title)

    walk(book.toc)
    return titles


def apply_toc_titles(book: epub.EpubBook, mapping: dict[str, str]) -> None:
    def walk(entries):
        for entry in entries:
            if isinstance(entry, tuple):
                section, children = entry
                section.title = mapping.get(section.title, section.title)
                walk(children)
            else:
                entry.title = mapping.get(entry.title, entry.title)

    walk(book.toc)


def set_title(book: epub.EpubBook, title: str) -> None:
    book.metadata.setdefault(DC_NS, {})["title"] = [(title, {})]


def write_book(book: epub.EpubBook, output_path: Path) -> None:
    epub.write_epub(str(output_path), book)
```

Note: `_is_nav` moves from private use — if importing a `_`-prefixed name feels wrong, rename it to `is_nav` in `extractor.py` and update both call sites.

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_builder.py -v`
Expected: 5 PASS. Known wrinkle: `epub.write_epub` may warn about NCX; warnings are fine, failures are not. If `book.toc` round-trip loses Links on read, adapt `collect_toc_titles` assertions to whatever `read_epub` produces (tuples vs Links) — handle both shapes as coded.

- [ ] **Step 5: Commit**

```bash
git add src/ditali/builder.py tests/test_builder.py
git commit -m "feat: builder writes translations back into EPUB with metadata"
```

---

### Task 9: Converter — PDF/MOBI/AZW3 via Calibre

**Files:**
- Create: `src/ditali/converter.py`
- Test: `tests/test_converter.py`

**Interfaces:**
- Produces:
  - `ConverterError(Exception)`
  - `needs_conversion(path: Path) -> bool` — true for `.pdf .mobi .azw .azw3` (case-insensitive)
  - `find_ebook_convert() -> Path | None` — PATH lookup plus macOS/Windows default install dirs
  - `convert_to_epub(input_path: Path, work_dir: Path) -> Path` — raises `ConverterError` with install hint when Calibre missing or conversion fails

- [ ] **Step 1: Write failing tests `tests/test_converter.py`**

```python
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


def test_convert_raises_when_calibre_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    src = tmp_path / "book.pdf"
    src.write_bytes(b"%PDF fake")
    with pytest.raises(ConverterError, match="calibre-ebook.com"):
        convert_to_epub(src, tmp_path)
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_converter.py -v`
Expected: FAIL with `ModuleNotFoundError: ditali.converter`

- [ ] **Step 3: Implement `src/ditali/converter.py`**

```python
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

CONVERTIBLE_SUFFIXES = {".pdf", ".mobi", ".azw", ".azw3"}

EXTRA_SEARCH_DIRS = [
    Path("/Applications/calibre.app/Contents/MacOS"),
    Path("C:/Program Files/Calibre2"),
]

INSTALL_HINT = (
    "Không tìm thấy Calibre (ebook-convert). "
    "Cài từ https://calibre-ebook.com/download rồi chạy lại."
)


class ConverterError(Exception):
    pass


def needs_conversion(path: Path) -> bool:
    return path.suffix.lower() in CONVERTIBLE_SUFFIXES


def find_ebook_convert() -> Path | None:
    found = shutil.which("ebook-convert")
    if found:
        return Path(found)
    for directory in EXTRA_SEARCH_DIRS:
        for name in ("ebook-convert", "ebook-convert.exe"):
            candidate = directory / name
            if candidate.exists():
                return candidate
    return None


def convert_to_epub(input_path: Path, work_dir: Path) -> Path:
    exe = find_ebook_convert()
    if exe is None:
        raise ConverterError(INSTALL_HINT)
    output = work_dir / (input_path.stem + ".epub")
    result = subprocess.run(
        [str(exe), str(input_path), str(output)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not output.exists():
        raise ConverterError(
            f"ebook-convert lỗi (exit {result.returncode}):\n{result.stderr[-2000:]}"
        )
    return output
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_converter.py -v`
Expected: 5 PASS

- [ ] **Step 5: Commit**

```bash
git add src/ditali/converter.py tests/test_converter.py
git commit -m "feat: Calibre-based conversion to EPUB"
```

---

### Task 10: CLI — `translate` + `check`, orchestration, README

**Files:**
- Create: `src/ditali/cli.py`, `README.md`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `app` (Typer application, console script target)
  - `resolve_output(input_file: Path, output: Path | None) -> Path`
  - `detect_source_language(book, blocks) -> str` — raises `TranslationError` when undeterminable
  - `run_translation(epub_path, output_path, translator, source_lang, fresh, checkpoint_key_path=None, checkpoint_dir=None, on_progress=None, on_warning=None) -> dict` — the whole pipeline minus conversion; returns `{"ok": n, "plain": n, "kept": n, "kept_ids": [block ids]}`; deletes checkpoint on success

- [ ] **Step 1: Write failing tests `tests/test_cli.py`**

```python
import pytest
from ebooklib import ITEM_DOCUMENT, epub

from ditali.cli import detect_source_language, resolve_output, run_translation
from ditali.extractor import extract_blocks
from ditali.translator import TranslationError, Translator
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


def test_fresh_retranslates_everything(sample_epub, tmp_path):
    cp_dir = tmp_path / "cp"
    _seed_checkpoint(sample_epub, cp_dir)
    run_translation(
        sample_epub, tmp_path / "o.epub", make_translator(), "en", True,
        checkpoint_dir=cp_dir,
    )
    assert "SEEDED" not in all_text(tmp_path / "o.epub")
```

(Add `from ditali.checkpoint import Checkpoint` and `from ditali.translator import Translation` to the imports.)

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_cli.py -v`
Expected: FAIL with `ModuleNotFoundError: ditali.cli`

- [ ] **Step 3: Implement `src/ditali/cli.py`**

```python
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
from .config import load_config
from .converter import ConverterError, convert_to_epub, find_ebook_convert, needs_conversion
from .extractor import Block, extract_blocks
from .lang import detect_language
from .translator import TranslationError, Translator, make_batches, strip_tags

app = typer.Typer(help="Dịch ebook Anh/Đức sang tiếng Việt bằng model local (Ollama).")
console = Console()


def resolve_output(input_file: Path, output: Path | None) -> Path:
    default_name = input_file.stem + ".vi.epub"
    if output is None:
        return input_file.with_name(default_name)
    if output.is_dir():
        return output / default_name
    return output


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
    book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
    blocks = extract_blocks(book)
    if not blocks:
        raise TranslationError("Không tìm thấy văn bản nào để dịch trong file này.")
    lang = source_lang or detect_source_language(book, blocks)

    cp = Checkpoint(checkpoint_key_path or epub_path, translator.model, directory=checkpoint_dir)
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
    builder.write_book(book, output_path)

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
    input_file: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="File hoặc thư mục đầu ra"),
    source: Optional[str] = typer.Option(None, "--from", help="Ngôn ngữ nguồn: en hoặc de"),
    model: Optional[str] = typer.Option(None, "--model", help="Model Ollama"),
    fresh: bool = typer.Option(False, "--fresh", help="Bỏ checkpoint, dịch lại từ đầu"),
):
    """Dịch một ebook sang tiếng Việt, xuất ra EPUB."""
    if source is not None and source not in ("en", "de"):
        console.print("[red]--from chỉ nhận en hoặc de[/]")
        raise typer.Exit(2)
    cfg = load_config()
    chosen_model = model or cfg.model
    output_path = resolve_output(input_file, output)
    if output_path.resolve() == input_file.resolve():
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
    cfg = load_config()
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
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_cli.py -v`
Expected: 9 PASS

- [ ] **Step 5: Run the whole suite**

Run: `uv run pytest -v`
Expected: ALL PASS (≈38 tests)

- [ ] **Step 6: Smoke-check the console script**

Run: `uv run ditali --help && uv run ditali translate --help`
Expected: help text in Vietnamese listing `translate` and `check`; no traceback. (`ditali check` will report Ollama missing in this environment — that's the correct behavior, not an error.)

- [ ] **Step 7: Write `README.md`**

````markdown
# ditali

Dịch ebook (EPUB, PDF, MOBI/AZW3) từ tiếng Anh hoặc tiếng Đức sang tiếng Việt,
giữ nguyên định dạng, chạy hoàn toàn local bằng [Ollama](https://ollama.com).

## Cài đặt

Yêu cầu: Python ≥ 3.11, [uv](https://docs.astral.sh/uv/), Ollama đang chạy.
Calibre chỉ cần khi dịch PDF/MOBI/AZW3.

```bash
uv tool install .          # từ thư mục repo
ollama pull gemma3:12b     # hoặc bản Gemma mới hơn / size khác
ditali check               # kiểm tra môi trường
```

Chọn size model theo RAM: máy 16GB → `gemma3:12b`; 32GB trở lên → `gemma3:27b`
(dịch tốt hơn rõ rệt, nhất là tiếng Đức). Đổi model mặc định trong
`~/.config/ditali/config.toml`:

```toml
model = "gemma3:27b"
ollama_host = "http://localhost:11434"
```

## Dùng

```bash
ditali translate sach.epub              # → sach.vi.epub
ditali translate sach.pdf -o ~/Books/   # convert bằng Calibre rồi dịch
ditali translate sach.epub --from de    # ép nguồn tiếng Đức
ditali translate sach.epub --fresh      # bỏ checkpoint, dịch lại từ đầu
```

Dịch local chậm (một cuốn sách có thể mất vài giờ). Cứ Ctrl+C thoải mái —
tiến độ lưu tự động, chạy lại lệnh là tiếp tục chỗ cũ.

## Phát triển

```bash
uv sync
uv run pytest
```
````

- [ ] **Step 8: Commit**

```bash
git add src/ditali/cli.py tests/test_cli.py README.md
git commit -m "feat: CLI with translate/check commands, progress and resume"
```

---

## Final verification (after all tasks)

- [ ] `uv run pytest -v` — all green.
- [ ] `uv run ditali --help` — clean help output.
- [ ] Manual smoke test on the target machine (user's Mac, not this environment): `ollama pull` the chosen Gemma, run `ditali check`, then translate a real small EPUB and open the result in a reader. This is the only step that exercises real Ollama/Calibre and it happens outside CI.
