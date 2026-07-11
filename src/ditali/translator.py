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
