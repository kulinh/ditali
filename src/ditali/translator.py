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
    matches = MARKER_RE.findall(text)
    if len(matches) != count:
        # A literal "[[n]]" in the source text can make the model echo an
        # extra marker; a dict/set comprehension would silently collapse
        # or drop entries and reshuffle text across blocks. Reject instead.
        return None
    found = {int(n): t.strip() for n, t in matches}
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
                import ollama

                if isinstance(error, ollama.ResponseError):
                    raise TranslationError(
                        f"Ollama returned an error: {error}"
                    ) from error
                last_error = error
                if attempt < 2:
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
