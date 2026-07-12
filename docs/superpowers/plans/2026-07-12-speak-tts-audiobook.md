# ditali speak (VoxCPM TTS Audiobook) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Thêm lệnh `ditali speak` chuyển ebook (EPUB/PDF/MOBI/AZW3) thành audiobook M4B bằng VoxCPM2 chạy local, đọc được cả sách gốc (EN/DE) lẫn bản dịch tiếng Việt.

**Architecture:** Ba module mới theo kiến trúc tách rời hiện có: `chunker.py` (Block → đoạn text TTS), `speaker.py` (bọc VoxCPM như `Translator` bọc Ollama, engine inject được để test), `audiobook.py` (wav IO + đóng gói M4B bằng ffmpeg như `converter.py` gọi Calibre). Cache segment wav + manifest (class `AudioCache` thêm vào `checkpoint.py`) cho phép Ctrl+C/resume. CLI `speak` mirror cấu trúc `translate`.

**Tech Stack:** Python 3.11+, voxcpm (optional extra), numpy, stdlib `wave`, ffmpeg (external), typer/rich/ebooklib sẵn có.

**Spec:** `docs/superpowers/specs/2026-07-12-speak-tts-audiobook-design.md`

## Global Constraints

- Python core: `requires-python = ">=3.11"`; extra `tts` chỉ cài được trên Python `< 3.13` (constraint của voxcpm) — dùng environment marker.
- KHÔNG import `voxcpm`, `numpy` ở top-level của bất kỳ module nào ditali core dùng — chỉ lazy-import bên trong hàm/property, để `ditali translate`/`check` chạy được khi chưa cài extra.
- Mọi thông báo lỗi hướng tới người dùng viết bằng tiếng Việt, kèm hướng khắc phục (theo pattern `INSTALL_HINT` của `converter.py`).
- Không bao giờ ghi đè file nguồn (guard `is_same_file` như `translate`).
- Model TTS mặc định: `openbmb/VoxCPM2`. Đoạn TTS tối đa 600 ký tự. Retry mỗi đoạn: 3 lần thử (1 + 2 retry). Đoạn hỏng hẳn → chèn 500ms khoảng lặng, ghi nhận để báo cuối phiên. 5 đoạn hỏng liên tiếp → dừng (tránh cả sách thành khoảng lặng).
- Chạy test: `uv run pytest` (từ `/opt/ditali`). Test không được tải model thật hay cần mạng; test cần ffmpeg phải `skipif` khi máy không có.
- Commit message theo convention repo (`feat:`/`fix:`/`test:`/`docs:`), kết thúc bằng dòng `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`.

---

### Task 1: Chunker — Block → đoạn TTS

**Files:**
- Create: `src/ditali/chunker.py`
- Test: `tests/test_chunker.py`

**Interfaces:**
- Consumes: `Block` (từ `ditali.extractor`: dataclass frozen với `id, doc_href, index, inner_html`), `strip_tags(html) -> str` (từ `ditali.translator`).
- Produces (Task 6 dùng):
  - `Chapter` — dataclass frozen: `index: int, doc_href: str, title: str`
  - `Segment` — dataclass frozen: `id: str, chapter_index: int, text: str`
  - `chunk_blocks(blocks: list[Block], max_chars: int = 600) -> tuple[list[Chapter], list[Segment]]`
  - `split_sentences(text: str) -> list[str]` (helper, test riêng)

- [ ] **Step 1: Viết test fail**

```python
# tests/test_chunker.py
from ditali.chunker import Chapter, Segment, chunk_blocks, split_sentences
from ditali.extractor import Block


def make_block(doc, index, html):
    return Block(id=f"{doc}#{index}", doc_href=doc, index=index, inner_html=html)


def test_split_sentences_basic():
    assert split_sentences("One. Two! Three?") == ["One.", "Two!", "Three?"]


def test_split_sentences_no_trailing_punctuation():
    assert split_sentences("Chapter One") == ["Chapter One"]


def test_split_sentences_keeps_closing_quotes():
    assert split_sentences('He said "go." Then left.') == ['He said "go."', "Then left."]


def test_chunk_respects_max_chars():
    sentences = " ".join(f"Sentence number {i}." for i in range(50))
    blocks = [make_block("ch1.xhtml", 0, sentences)]
    _, segments = chunk_blocks(blocks, max_chars=100)
    assert len(segments) > 1
    assert all(len(s.text) <= 100 for s in segments)


def test_chunk_merges_small_blocks_within_chapter():
    blocks = [
        make_block("ch1.xhtml", 0, "Title"),
        make_block("ch1.xhtml", 1, "Short one."),
        make_block("ch1.xhtml", 2, "Short two."),
    ]
    _, segments = chunk_blocks(blocks)
    assert len(segments) == 1
    assert segments[0].text == "Title Short one. Short two."


def test_chunk_never_packs_across_chapters():
    blocks = [
        make_block("ch1.xhtml", 0, "First chapter text."),
        make_block("ch2.xhtml", 0, "Second chapter text."),
    ]
    chapters, segments = chunk_blocks(blocks)
    assert [c.doc_href for c in chapters] == ["ch1.xhtml", "ch2.xhtml"]
    assert [s.chapter_index for s in segments] == [0, 1]


def test_chapter_title_from_first_block_stripped_and_truncated():
    blocks = [make_block("ch1.xhtml", 0, "<em>Chapter</em> One" + " x" * 100)]
    chapters, _ = chunk_blocks(blocks)
    assert chapters[0].title.startswith("Chapter One")
    assert len(chapters[0].title) <= 60


def test_inline_tags_stripped_from_segments():
    blocks = [make_block("ch1.xhtml", 0, 'It was <em>very</em> <a href="x">nice</a>.')]
    _, segments = chunk_blocks(blocks)
    assert segments[0].text == "It was very nice."


def test_very_long_sentence_hard_split():
    blocks = [make_block("ch1.xhtml", 0, "word " * 200)]
    _, segments = chunk_blocks(blocks, max_chars=100)
    assert all(len(s.text) <= 100 for s in segments)


def test_segment_ids_unique_and_ordered():
    blocks = [
        make_block("ch1.xhtml", 0, "One. " * 100),
        make_block("ch2.xhtml", 0, "Two. " * 100),
    ]
    _, segments = chunk_blocks(blocks, max_chars=80)
    ids = [s.id for s in segments]
    assert ids == sorted(ids)
    assert len(ids) == len(set(ids))
```

- [ ] **Step 2: Chạy test, xác nhận fail**

Run: `uv run pytest tests/test_chunker.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'ditali.chunker'`

- [ ] **Step 3: Implement**

```python
# src/ditali/chunker.py
from __future__ import annotations

import re
from dataclasses import dataclass

from .extractor import Block
from .translator import strip_tags

MAX_CHARS = 600

# A sentence: text up to terminal punctuation (plus closing quotes/brackets),
# or a trailing punctuation-less remainder (headings, list items).
_SENTENCE_RE = re.compile(r"[^.!?…]*[.!?…]+[\"'”’)\]]*\s*|[^.!?…]+$", re.S)


@dataclass(frozen=True)
class Chapter:
    index: int
    doc_href: str
    title: str


@dataclass(frozen=True)
class Segment:
    id: str
    chapter_index: int
    text: str


def split_sentences(text: str) -> list[str]:
    return [m.group(0).strip() for m in _SENTENCE_RE.finditer(text) if m.group(0).strip()]


def _hard_split(sentence: str, limit: int) -> list[str]:
    parts: list[str] = []
    while len(sentence) > limit:
        cut = sentence.rfind(",", 0, limit)
        if cut <= 0:
            cut = sentence.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        parts.append(sentence[:cut].strip())
        sentence = sentence[cut:].lstrip(", ")
    if sentence.strip():
        parts.append(sentence.strip())
    return parts


def _pack(sentences: list[str], limit: int) -> list[str]:
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        pieces = _hard_split(sentence, limit) if len(sentence) > limit else [sentence]
        for piece in pieces:
            if current and len(current) + 1 + len(piece) > limit:
                chunks.append(current)
                current = ""
            current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks


def _make_chapters(blocks: list[Block]) -> list[Chapter]:
    chapters: list[Chapter] = []
    seen: set[str] = set()
    for block in blocks:
        if block.doc_href in seen:
            continue
        seen.add(block.doc_href)
        title = strip_tags(block.inner_html).strip()[:60] or block.doc_href
        chapters.append(Chapter(len(chapters), block.doc_href, title))
    return chapters


def chunk_blocks(
    blocks: list[Block], max_chars: int = MAX_CHARS
) -> tuple[list[Chapter], list[Segment]]:
    chapters = _make_chapters(blocks)
    segments: list[Segment] = []
    for chapter in chapters:
        sentences: list[str] = []
        for block in blocks:
            if block.doc_href != chapter.doc_href:
                continue
            text = strip_tags(block.inner_html).strip()
            if text:
                sentences.extend(split_sentences(text))
        for chunk in _pack(sentences, max_chars):
            segments.append(
                Segment(f"{chapter.index:03d}-{len(segments):05d}", chapter.index, chunk)
            )
    return chapters, segments
```

- [ ] **Step 4: Chạy test, xác nhận pass**

Run: `uv run pytest tests/test_chunker.py -v`
Expected: PASS toàn bộ. Chạy thêm `uv run pytest` để chắc không vỡ gì khác.

- [ ] **Step 5: Commit**

```bash
git add src/ditali/chunker.py tests/test_chunker.py
git commit -m "feat: chunker splits blocks into TTS-sized segments per chapter

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 2: Audiobook — wav IO, ffmetadata, find_ffmpeg

**Files:**
- Create: `src/ditali/audiobook.py`
- Modify: `pyproject.toml` (thêm `numpy` vào dev group — test cần, còn runtime numpy đến từ extra `tts`)
- Test: `tests/test_audiobook.py`

**Interfaces:**
- Produces (Task 3, 6 dùng):
  - `AudiobookError(Exception)`
  - `FFMPEG_HINT: str`
  - `find_ffmpeg() -> Path | None`
  - `write_wav(path: Path, samples, rate: int) -> None` — samples là numpy float array [-1, 1], ghi PCM 16-bit mono (lazy-import numpy)
  - `write_silence(path: Path, rate: int, ms: int = 500) -> None` — không cần numpy
  - `wav_duration_ms(path: Path) -> int`
  - `ffmetadata(title: str | None, author: str | None, chapter_marks: list[tuple[str, int, int]]) -> str` — chapter_marks là (tên, start_ms, end_ms)

- [ ] **Step 1: Thêm numpy vào dev group trong `pyproject.toml`**

```toml
[dependency-groups]
dev = ["pytest>=8", "numpy>=1.26"]
```

Run: `uv sync` — Expected: cài numpy vào env dev.

- [ ] **Step 2: Viết test fail**

```python
# tests/test_audiobook.py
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
```

- [ ] **Step 3: Chạy test, xác nhận fail**

Run: `uv run pytest tests/test_audiobook.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'ditali.audiobook'`

- [ ] **Step 4: Implement**

```python
# src/ditali/audiobook.py
from __future__ import annotations

import shutil
import wave
from pathlib import Path

FFMPEG_HINT = (
    "Không tìm thấy ffmpeg — cần để đóng gói audiobook M4B. "
    "Cài bằng: brew install ffmpeg (macOS) hoặc tải từ https://ffmpeg.org/download.html"
)

EXTRA_SEARCH_DIRS = [
    Path("/opt/homebrew/bin"),
    Path("/usr/local/bin"),
    Path("C:/Program Files/ffmpeg/bin"),
]


class AudiobookError(Exception):
    pass


def find_ffmpeg() -> Path | None:
    found = shutil.which("ffmpeg")
    if found:
        return Path(found)
    for directory in EXTRA_SEARCH_DIRS:
        for name in ("ffmpeg", "ffmpeg.exe"):
            candidate = directory / name
            if candidate.exists():
                return candidate
    return None


def write_wav(path: Path, samples, rate: int) -> None:
    """Write mono float samples in [-1, 1] as 16-bit PCM."""
    import numpy as np

    data = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm = (data * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(pcm.tobytes())


def write_silence(path: Path, rate: int, ms: int = 500) -> None:
    frames = int(rate * ms / 1000)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"\x00\x00" * frames)


def wav_duration_ms(path: Path) -> int:
    with wave.open(str(path), "rb") as f:
        return round(f.getnframes() * 1000 / f.getframerate())


def _escape(value: str) -> str:
    # ffmetadata: escape '=', ';', '#', '\' and newline with backslash.
    value = value.replace("\\", "\\\\")
    for ch in "=;#\n":
        value = value.replace(ch, f"\\{ch}")
    return value


def ffmetadata(
    title: str | None, author: str | None, chapter_marks: list[tuple[str, int, int]]
) -> str:
    lines = [";FFMETADATA1"]
    if title:
        lines.append(f"title={_escape(title)}")
    if author:
        lines.append(f"artist={_escape(author)}")
    for name, start, end in chapter_marks:
        lines += [
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={start}",
            f"END={end}",
            f"title={_escape(name)}",
        ]
    return "\n".join(lines) + "\n"
```

- [ ] **Step 5: Chạy test, xác nhận pass**

Run: `uv run pytest tests/test_audiobook.py -v`
Expected: PASS toàn bộ.

- [ ] **Step 6: Commit**

```bash
git add src/ditali/audiobook.py tests/test_audiobook.py pyproject.toml uv.lock
git commit -m "feat: audiobook wav IO, ffmetadata and ffmpeg discovery

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 3: Audiobook — build_m4b bằng ffmpeg

**Files:**
- Modify: `src/ditali/audiobook.py` (thêm `build_m4b`)
- Test: `tests/test_audiobook.py` (thêm test, skipif không có ffmpeg)

**Interfaces:**
- Consumes: `find_ffmpeg`, `wav_duration_ms`, `ffmetadata`, `AudiobookError`, `FFMPEG_HINT` (Task 2).
- Produces (Task 6 dùng):
  - `build_m4b(wavs: list[tuple[Path, int]], chapter_titles: list[str], output: Path, work_dir: Path, title: str | None = None, author: str | None = None, timeout: float = 3600) -> None` — `wavs` là (đường dẫn wav, chapter_index) theo đúng thứ tự phát; mọi wav phải cùng sample rate/format.

- [ ] **Step 1: Viết test fail**

Thêm vào cuối `tests/test_audiobook.py`:

```python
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
```

- [ ] **Step 2: Chạy test, xác nhận fail**

Run: `uv run pytest tests/test_audiobook.py -v`
Expected: FAIL — `ImportError: cannot import name 'build_m4b'`

- [ ] **Step 3: Implement**

Thêm vào `src/ditali/audiobook.py` (import thêm `itertools`, `subprocess` ở đầu file):

```python
def build_m4b(
    wavs: list[tuple[Path, int]],
    chapter_titles: list[str],
    output: Path,
    work_dir: Path,
    title: str | None = None,
    author: str | None = None,
    timeout: float = 3600,
) -> None:
    """Concat segment wavs (same format) into one AAC .m4b with chapters."""
    exe = find_ffmpeg()
    if exe is None:
        raise AudiobookError(FFMPEG_HINT)

    concat = work_dir / "concat.txt"
    quoted = [str(p).replace("'", "'\\''") for p, _ in wavs]
    concat.write_text("".join(f"file '{q}'\n" for q in quoted), encoding="utf-8")

    marks: list[tuple[str, int, int]] = []
    cursor = 0
    for chapter_index, group in itertools.groupby(wavs, key=lambda entry: entry[1]):
        start = cursor
        for path, _ in group:
            cursor += wav_duration_ms(path)
        marks.append((chapter_titles[chapter_index], start, cursor))
    meta = work_dir / "ffmetadata.txt"
    meta.write_text(ffmetadata(title, author, marks), encoding="utf-8")

    cmd = [
        str(exe), "-y",
        "-f", "concat", "-safe", "0", "-i", str(concat),
        "-i", str(meta), "-map_metadata", "1",
        "-c:a", "aac", "-b:a", "64k",
        "-f", "ipod", str(output),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise AudiobookError(
            f"ffmpeg quá {int(timeout)}s không xong — thử lại hoặc kiểm tra dung lượng đĩa."
        ) from exc
    if result.returncode != 0 or not output.exists():
        raise AudiobookError(
            f"ffmpeg lỗi (exit {result.returncode}):\n{result.stderr[-2000:]}"
        )
```

Lưu ý: `wav_duration_ms` trên file rác sẽ raise `wave.Error` trước khi gọi ffmpeg — test `bad_input` chấp nhận cả hai loại exception.

- [ ] **Step 4: Chạy test, xác nhận pass**

Run: `uv run pytest tests/test_audiobook.py -v`
Expected: PASS (hoặc SKIP các test ffmpeg nếu máy không có — cài ffmpeg để chạy đủ: `apt-get install -y ffmpeg` / `brew install ffmpeg`).

- [ ] **Step 5: Commit**

```bash
git add src/ditali/audiobook.py tests/test_audiobook.py
git commit -m "feat: build_m4b packages segment wavs into chaptered M4B via ffmpeg

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 4: Speaker — bọc VoxCPM, giọng mẫu đóng gói

**Files:**
- Create: `src/ditali/speaker.py`
- Create: `src/ditali/voices/README.md` (giữ chỗ cho file giọng mẫu)
- Modify: `tests/fakes.py` (thêm `FakeVoxEngine`)
- Test: `tests/test_speaker.py`

**Interfaces:**
- Produces (Task 6 dùng):
  - `SpeakerError(Exception)`, `TTS_INSTALL_HINT: str`, `MODEL_ID = "openbmb/VoxCPM2"`, `VOICES_DIR: Path`
  - `bundled_voice(lang: str) -> tuple[Path, str] | None` — (wav path, transcript) nếu có `voices/{lang}.wav` + `voices/{lang}.txt`
  - `resolve_voice(lang: str, voice: Path | None, voice_text: str | None) -> tuple[Path | None, str | None]` — validate cặp --voice/--voice-text, fallback bundled
  - `Speaker(model_id=MODEL_ID, voice_wav=None, voice_text=None, engine=None, retry_delay=1.0)` với:
    - `speaker.synthesize(text: str)` → numpy array (retry 3 lần thử, raise `SpeakerError` khi hết)
    - `speaker.sample_rate: int` (property, load engine)
    - `speaker.voice_wav`, `speaker.voice_text` — mutable, run_speak gán bundled voice sau khi biết lang
  - Engine thật là `voxcpm.VoxCPM` (lazy import trong property `engine`); fake engine cần `.generate(text=..., prompt_wav_path=..., prompt_text=..., cfg_value=..., inference_timesteps=...)` và `.tts_model.sample_rate`

- [ ] **Step 1: Thêm FakeVoxEngine vào `tests/fakes.py`**

Thêm vào cuối file:

```python
class FakeVoxEngine:
    """Stand-in for voxcpm.VoxCPM: returns 0.1s of silence per call.

    Raises RuntimeError when the text contains any marker in `fail_texts`.
    """

    def __init__(self, fail_texts=()):
        self.tts_model = SimpleNamespace(sample_rate=16000)
        self.fail_texts = tuple(fail_texts)
        self.calls = []

    def generate(self, text, **kwargs):
        self.calls.append(text)
        if any(marker in text for marker in self.fail_texts):
            raise RuntimeError("synthesis failed")
        import numpy as np

        return np.zeros(1600, dtype=np.float32)
```

- [ ] **Step 2: Viết test fail**

```python
# tests/test_speaker.py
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
```

- [ ] **Step 3: Chạy test, xác nhận fail**

Run: `uv run pytest tests/test_speaker.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'ditali.speaker'`

- [ ] **Step 4: Implement**

```python
# src/ditali/speaker.py
from __future__ import annotations

import time
from pathlib import Path

MODEL_ID = "openbmb/VoxCPM2"
VOICES_DIR = Path(__file__).parent / "voices"

TTS_INSTALL_HINT = (
    "Chưa cài phần TTS. Cài bằng: uv tool install --force 'ditali[tts]' "
    "(cần Python 3.11 hoặc 3.12). Lần chạy đầu sẽ tải model VoxCPM từ HuggingFace."
)


class SpeakerError(Exception):
    pass


def bundled_voice(lang: str) -> tuple[Path, str] | None:
    wav = VOICES_DIR / f"{lang}.wav"
    txt = VOICES_DIR / f"{lang}.txt"
    if wav.exists() and txt.exists():
        return wav, txt.read_text(encoding="utf-8").strip()
    return None


def resolve_voice(
    lang: str, voice: Path | None, voice_text: str | None
) -> tuple[Path | None, str | None]:
    if voice is not None:
        if voice_text is None:
            raise SpeakerError("--voice cần kèm --voice-text là transcript của audio mẫu.")
        if not voice.is_file():
            raise SpeakerError(f"Không tìm thấy file giọng mẫu: {voice}")
        return voice, voice_text
    found = bundled_voice(lang)
    if found:
        return found
    return None, None


class Speaker:
    def __init__(
        self,
        model_id: str = MODEL_ID,
        voice_wav: Path | None = None,
        voice_text: str | None = None,
        engine=None,
        retry_delay: float = 1.0,
    ):
        self.model_id = model_id
        self.voice_wav = voice_wav
        self.voice_text = voice_text
        self.retry_delay = retry_delay
        self._engine = engine

    @property
    def engine(self):
        if self._engine is None:
            try:
                from voxcpm import VoxCPM
            except ImportError as error:
                raise SpeakerError(TTS_INSTALL_HINT) from error
            self._engine = VoxCPM.from_pretrained(self.model_id, load_denoiser=False)
        return self._engine

    @property
    def sample_rate(self) -> int:
        return self.engine.tts_model.sample_rate

    def synthesize(self, text: str):
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                return self.engine.generate(
                    text=text,
                    prompt_wav_path=str(self.voice_wav) if self.voice_wav else None,
                    prompt_text=self.voice_text,
                    cfg_value=2.0,
                    inference_timesteps=10,
                )
            except SpeakerError:
                raise  # missing voxcpm — retrying will not help
            except Exception as error:
                last_error = error
                if attempt < 2:
                    time.sleep(self.retry_delay)
        raise SpeakerError(f"TTS lỗi sau 3 lần thử: {last_error}") from last_error
```

Tạo `src/ditali/voices/README.md`:

```markdown
# Giọng mẫu đóng gói

Thư mục này chứa các cặp file giọng tham chiếu cho VoxCPM, mỗi ngôn ngữ một cặp:

- `vi.wav` + `vi.txt` — giọng đọc tiếng Việt
- `en.wav` + `en.txt` — giọng đọc tiếng Anh
- `de.wav` + `de.txt` — giọng đọc tiếng Đức

File `.wav`: vài giây audio mẫu (mono). File `.txt`: transcript đúng của audio đó.
Giọng cố định giúp audiobook nhất quán — không có mẫu, VoxCPM sinh giọng
ngẫu nhiên mỗi đoạn.

Tạo/đổi giọng bằng `scripts/make_voices.py` trên máy đã cài `ditali[tts]`,
nghe thử, ưng thì commit file vào đây. Chưa có file thì `ditali speak` vẫn
chạy nhưng cảnh báo giọng có thể không ổn định.
```

Lưu ý API: chữ ký `generate` lấy theo tài liệu VoxCPM2 hiện tại (`text`, `prompt_wav_path`, `prompt_text`, `cfg_value`, `inference_timesteps`). Nếu phiên bản voxcpm cài thực tế đổi tên tham số (kiểm tra bằng `python -c "from voxcpm import VoxCPM; help(VoxCPM.generate)"` trên máy có extra), chỉ được sửa duy nhất phần gọi `self.engine.generate(...)` trong `synthesize` — mọi interface khác giữ nguyên.

- [ ] **Step 5: Chạy test, xác nhận pass**

Run: `uv run pytest tests/test_speaker.py -v`
Expected: PASS toàn bộ.

- [ ] **Step 6: Commit**

```bash
git add src/ditali/speaker.py src/ditali/voices/README.md tests/fakes.py tests/test_speaker.py
git commit -m "feat: Speaker wraps VoxCPM with retry, bundled voice resolution

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 5: AudioCache — checkpoint cho segment wav

**Files:**
- Modify: `src/ditali/checkpoint.py` (thêm class `AudioCache`; thêm `import shutil`)
- Test: `tests/test_checkpoint.py` (thêm test)

**Interfaces:**
- Consumes: `file_key(path) -> str`, `cache_dir()` (đã có trong `checkpoint.py`/`config.py`).
- Produces (Task 6 dùng):
  - `AudioCache(source_path: Path, params: dict, directory: Path | None = None)` — thư mục `{file_key}-audio/` + `manifest.json`; nếu manifest cũ có `params` khác → xóa sạch wav cũ (đổi voice/model là làm lại)
  - `cache.dir: Path`, `cache.failed: set[str]`
  - `cache.wav_path(segment_id: str) -> Path`
  - `cache.has(segment_id: str) -> bool`
  - `cache.mark_failed(segment_id: str) -> None` (lưu manifest ngay)
  - `cache.delete() -> None` (xóa cả thư mục)

- [ ] **Step 1: Viết test fail**

Thêm vào cuối `tests/test_checkpoint.py`:

```python
from ditali.checkpoint import AudioCache


PARAMS = {"model": "m", "voice": "v", "lang": "vi"}


def make_source(tmp_path):
    src = tmp_path / "book.epub"
    src.write_text("epub bytes")
    return src


def test_audio_cache_stores_and_finds_segments(tmp_path):
    cache = AudioCache(make_source(tmp_path), PARAMS, directory=tmp_path / "cache")
    assert not cache.has("000-00001")
    cache.wav_path("000-00001").write_bytes(b"wav")
    assert cache.has("000-00001")


def test_audio_cache_survives_reopen(tmp_path):
    src = make_source(tmp_path)
    cache = AudioCache(src, PARAMS, directory=tmp_path / "cache")
    cache.wav_path("000-00001").write_bytes(b"wav")
    cache.mark_failed("000-00002")
    reopened = AudioCache(src, PARAMS, directory=tmp_path / "cache")
    assert reopened.has("000-00001")
    assert reopened.failed == {"000-00002"}


def test_audio_cache_wipes_on_param_change(tmp_path):
    src = make_source(tmp_path)
    cache = AudioCache(src, PARAMS, directory=tmp_path / "cache")
    cache.wav_path("000-00001").write_bytes(b"wav")
    cache.mark_failed("000-00002")
    changed = AudioCache(src, {**PARAMS, "voice": "other"}, directory=tmp_path / "cache")
    assert not changed.has("000-00001")
    assert changed.failed == set()


def test_audio_cache_corrupted_manifest_starts_fresh(tmp_path):
    src = make_source(tmp_path)
    cache = AudioCache(src, PARAMS, directory=tmp_path / "cache")
    cache.wav_path("000-00001").write_bytes(b"wav")
    cache.manifest_path.write_text("{not json", encoding="utf-8")
    reopened = AudioCache(src, PARAMS, directory=tmp_path / "cache")
    assert not reopened.has("000-00001")
    assert reopened.failed == set()


def test_audio_cache_delete_removes_directory(tmp_path):
    cache = AudioCache(make_source(tmp_path), PARAMS, directory=tmp_path / "cache")
    cache.wav_path("000-00001").write_bytes(b"wav")
    cache.delete()
    assert not cache.dir.exists()
```

- [ ] **Step 2: Chạy test, xác nhận fail**

Run: `uv run pytest tests/test_checkpoint.py -v`
Expected: FAIL — `ImportError: cannot import name 'AudioCache'`

- [ ] **Step 3: Implement**

Thêm `import shutil` vào đầu `src/ditali/checkpoint.py`, rồi thêm class ở cuối file:

```python
class AudioCache:
    """Per-book directory of synthesized segment wavs plus a manifest.

    The manifest records the synthesis params (model, voice, lang) and the
    ids of segments that failed and were replaced with silence. A params
    mismatch (or corrupted manifest) wipes the cache: mixing voices in one
    audiobook is never wanted.
    """

    def __init__(self, source_path: Path, params: dict, directory: Path | None = None):
        base = directory or cache_dir()
        self.dir = base / f"{file_key(source_path)}-audio"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.dir / "manifest.json"
        self.params = params
        self.failed: set[str] = set()
        stored = None
        if self.manifest_path.exists():
            try:
                data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
                stored = data["params"]
                self.failed = set(data["failed"])
            except (ValueError, KeyError, TypeError):
                stored = None
        if stored != params:
            for wav in self.dir.glob("*.wav"):
                wav.unlink()
            self.failed = set()
            self._save()

    def wav_path(self, segment_id: str) -> Path:
        return self.dir / f"{segment_id}.wav"

    def has(self, segment_id: str) -> bool:
        return self.wav_path(segment_id).exists()

    def mark_failed(self, segment_id: str) -> None:
        self.failed.add(segment_id)
        self._save()

    def _save(self) -> None:
        data = {"params": self.params, "failed": sorted(self.failed)}
        tmp = self.manifest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.manifest_path)

    def delete(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
        self.failed = set()
```

- [ ] **Step 4: Chạy test, xác nhận pass**

Run: `uv run pytest tests/test_checkpoint.py -v`
Expected: PASS toàn bộ.

- [ ] **Step 5: Commit**

```bash
git add src/ditali/checkpoint.py tests/test_checkpoint.py
git commit -m "feat: AudioCache checkpoints segment wavs with params-keyed manifest

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 6: CLI speak + run_speak + extra `tts`

**Files:**
- Modify: `pyproject.toml` (thêm optional-dependencies `tts`)
- Modify: `src/ditali/cli.py` (imports, `resolve_speak_output`, `detect_speak_language`, `_ensure_tts`, `run_speak`, command `speak`)
- Test: `tests/test_cli_speak.py`

**Interfaces:**
- Consumes: `chunk_blocks` (Task 1), `write_wav`/`write_silence`/`build_m4b`/`find_ffmpeg`/`AudiobookError`/`FFMPEG_HINT` (Task 2–3), `Speaker`/`SpeakerError`/`TTS_INSTALL_HINT`/`bundled_voice`/`resolve_voice` (Task 4), `AudioCache` (Task 5), sẵn có: `extract_blocks`, `detect_language`, `strip_tags`, `convert_to_epub`, `needs_conversion`, `is_same_file`.
- Produces:
  - `resolve_speak_output(input_file: Path, output: Path | None) -> Path` — mặc định `stem + ".m4b"` cùng thư mục
  - `detect_speak_language(book, blocks) -> str` — metadata `dc:language` nhận vi/en/de, fallback `detect_language`, hết cách → `SpeakerError`
  - `run_speak(epub_path, output_path, speaker, lang, fresh, checkpoint_key_path=None, cache_directory=None, on_progress=None, on_warning=None) -> dict` — trả `{"segments": int, "failed": list[str]}`
  - Lệnh `ditali speak` với options: `-o/--output`, `--lang`, `--voice`, `--voice-text`, `--fresh`

- [ ] **Step 1: Thêm extra `tts` vào `pyproject.toml`**

Thêm sau `dependencies`:

```toml
[project.optional-dependencies]
tts = [
    "voxcpm>=2; python_version < '3.13'",
    "numpy>=1.26; python_version < '3.13'",
]
```

Run: `uv lock` — Expected: lock cập nhật, không lỗi. (Không `uv sync --extra tts` — kéo torch nặng, không cần cho test.)

- [ ] **Step 2: Viết test fail**

```python
# tests/test_cli_speak.py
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
```

- [ ] **Step 3: Chạy test, xác nhận fail**

Run: `uv run pytest tests/test_cli_speak.py -v`
Expected: FAIL — `ImportError: cannot import name 'resolve_speak_output'`

- [ ] **Step 4: Implement trong `src/ditali/cli.py`**

Thêm imports (sau các import hiện có):

```python
from .audiobook import AudiobookError, FFMPEG_HINT, build_m4b, find_ffmpeg, write_silence, write_wav
from .checkpoint import AudioCache
from .chunker import chunk_blocks
from .speaker import Speaker, SpeakerError, TTS_INSTALL_HINT, bundled_voice, resolve_voice
```

Thêm các hàm (đặt sau `run_translation`, trước `_list_model_names`):

```python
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
```

Lưu ý: `run_speak` gọi `build_m4b` qua tên module-level của `cli` (đã import) — test monkeypatch `cli.build_m4b` là ăn.

Thêm command (sau `translate`, trước `check`):

```python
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
```

- [ ] **Step 5: Chạy test, xác nhận pass**

Run: `uv run pytest tests/test_cli_speak.py -v` rồi `uv run pytest`
Expected: PASS toàn bộ (cả suite cũ).

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock src/ditali/cli.py tests/test_cli_speak.py
git commit -m "feat: speak command turns ebooks into M4B audiobooks with resume

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 7: check mở rộng, script tạo giọng mẫu, README

**Files:**
- Modify: `src/ditali/cli.py` (command `check`)
- Create: `scripts/make_voices.py`
- Modify: `README.md`
- Test: `tests/test_cli_speak.py` (thêm test check)

**Interfaces:**
- Consumes: `find_ffmpeg` (Task 2), `bundled_voice` (Task 4), `write_wav` (Task 2), `Speaker`/`MODEL_ID` (Task 4).
- Produces: không có interface mới cho code khác.

- [ ] **Step 1: Viết test fail**

Thêm vào `tests/test_cli_speak.py`:

```python
def test_check_reports_tts_status():
    runner = CliRunner()
    result = runner.invoke(app, ["check"])
    # voxcpm chưa cài trong env dev → phải có dòng nhắc TTS (dấu ✓ hoặc !)
    assert "TTS" in result.output
    assert "ffmpeg" in result.output
```

- [ ] **Step 2: Chạy test, xác nhận fail**

Run: `uv run pytest tests/test_cli_speak.py::test_check_reports_tts_status -v`
Expected: FAIL — output của `check` chưa nhắc gì tới TTS/ffmpeg.

- [ ] **Step 3: Implement**

Trong command `check` của `src/ditali/cli.py`, thêm sau khối Calibre (trước `raise typer.Exit(...)`):

```python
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
```

(TTS là optional nên hai mục này chỉ cảnh báo vàng, không tăng `problems`.)

Tạo `scripts/make_voices.py`:

```python
"""Tạo giọng mẫu đóng gói cho ditali speak.

Chạy MỘT LẦN trên máy đã cài ditali[tts] (Mac của bạn), không phải trong CI:

    uv run --extra tts python scripts/make_voices.py            # cả 3 ngôn ngữ
    uv run --extra tts python scripts/make_voices.py vi --seed 7

Với mỗi ngôn ngữ, script sinh một câu mẫu bằng VoxCPM (giọng ngẫu nhiên theo
seed) và ghi cặp file vào src/ditali/voices/{lang}.wav + {lang}.txt.
Nghe thử file wav; chưa ưng thì chạy lại với --seed khác; ưng rồi commit.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ditali.audiobook import write_wav
from ditali.speaker import MODEL_ID, VOICES_DIR

SAMPLE_TEXTS = {
    "vi": "Ngày xưa, ở một ngôi làng nhỏ ven sông, có một cậu bé rất thích đọc sách.",
    "en": "Once upon a time, in a small village by the river, there lived a boy who loved books.",
    "de": "Es war einmal ein Junge in einem kleinen Dorf am Fluss, der Bücher über alles liebte.",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("langs", nargs="*", default=list(SAMPLE_TEXTS),
                        help="Ngôn ngữ cần tạo (mặc định: vi en de)")
    parser.add_argument("--seed", type=int, default=42, help="Seed đổi giọng")
    args = parser.parse_args()

    from voxcpm import VoxCPM

    model = VoxCPM.from_pretrained(MODEL_ID, load_denoiser=False)
    VOICES_DIR.mkdir(exist_ok=True)
    for lang in args.langs:
        text = SAMPLE_TEXTS[lang]
        print(f"Đang tạo giọng {lang} (seed={args.seed})…")
        wav = model.generate(text=text, cfg_value=2.0, inference_timesteps=10,
                             seed=args.seed)
        write_wav(VOICES_DIR / f"{lang}.wav", wav, model.tts_model.sample_rate)
        (VOICES_DIR / f"{lang}.txt").write_text(text + "\n", encoding="utf-8")
        print(f"  → {VOICES_DIR / f'{lang}.wav'}")
    print("Nghe thử các file wav, ưng thì commit; muốn giọng khác chạy lại với --seed khác.")


if __name__ == "__main__":
    main()
```

(Nếu `generate` của phiên bản voxcpm cài thực tế không nhận `seed`, bỏ tham số đó đi — script vẫn dùng được vì mỗi lần chạy tự ra giọng khác.)

Cập nhật `README.md`:
1. Bảng **Yêu cầu**: thêm dòng `| [ffmpeg](https://ffmpeg.org) | chỉ cần cho lệnh speak (tạo audiobook) |`.
2. Mục **Cài đặt**: thêm sau `uv tool install .`:
   ```bash
   # Tùy chọn — muốn tạo audiobook (lệnh speak, cần Python 3.11/3.12):
   uv tool install --force '.[tts]'
   brew install ffmpeg
   ```
3. Mục **Cách dùng**: thêm:
   ```bash
   ditali speak sach.epub                  # đọc sách gốc (EN/DE) → sach.m4b
   ditali speak sach.vi.epub               # đọc bản dịch tiếng Việt
   ditali speak sach.epub --voice giong.wav --voice-text "transcript của mẫu"
   ```
4. Thêm mục **Audiobook (speak)** ngắn sau "Cách hoạt động": chạy local bằng VoxCPM2 (30 ngôn ngữ, có vi/en/de), lần đầu tải model từ HuggingFace; trên Mac tốc độ ~1.5–2× thời lượng audio (sách dài chạy qua đêm, Ctrl+C/resume thoải mái như translate); đoạn TTS hỏng được thay bằng khoảng lặng và liệt kê cuối phiên; giọng mẫu đóng gói trong `src/ditali/voices/` (tạo bằng `scripts/make_voices.py`).
5. Mục **Giới hạn đã biết**: thêm dòng "TTS chưa normalize số/viết tắt/công thức — tên riêng và số đọc có thể chưa chuẩn."

- [ ] **Step 4: Chạy test, xác nhận pass**

Run: `uv run pytest`
Expected: PASS toàn bộ suite.

- [ ] **Step 5: Commit**

```bash
git add src/ditali/cli.py scripts/make_voices.py README.md tests/test_cli_speak.py
git commit -m "feat: check reports TTS status; voice sample script and speak docs

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

## Việc còn lại ngoài plan (làm trên máy người dùng, không phải executor)

1. Trên Mac: `uv tool install --force '.[tts]'`, chạy `scripts/make_voices.py`, nghe thử, commit `src/ditali/voices/*.wav|*.txt`.
2. Chạy thật `ditali speak` với một EPUB nhỏ để xác nhận chữ ký `VoxCPM.generate` của phiên bản cài thực tế khớp (nếu lệch, sửa đúng một chỗ trong `Speaker.synthesize` như ghi chú ở Task 4).
