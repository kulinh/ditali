from __future__ import annotations

import re
from dataclasses import dataclass

from .extractor import Block
from .translator import strip_tags

MAX_CHARS = 600

# A sentence: text up to terminal punctuation (plus closing quotes/brackets),
# or a trailing punctuation-less remainder (headings, list items).
_SENTENCE_RE = re.compile(r"""[^.!?…]*[.!?…]+[\"'"')\]]*\s*|[^.!?…]+$""", re.S)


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
