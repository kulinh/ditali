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
