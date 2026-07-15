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


def _has_direct_text(tag: Tag) -> bool:
    """True if tag has translatable text not inside any nested block tag."""
    for text_node in tag.find_all(string=True):
        node = text_node.parent
        inside_nested_block = False
        while node is not None and node is not tag:
            if node.name in BLOCK_TAGS:
                inside_nested_block = True
                break
            node = node.parent
        if not inside_nested_block and is_translatable(str(text_node)):
            return True
    return False


def iter_block_tags(soup: BeautifulSoup) -> Iterator[Tag]:
    """Canonical walk: BLOCK_TAGS with translatable text, doc order.

    A candidate is emitted if it is not inside pre/code, its text is
    translatable, and it is either a leaf (no nested block tags) or has
    translatable direct text of its own. Once a tag is emitted its whole
    subtree is claimed, so no descendant is also emitted (no overlap).
    Parents that merely wrap emitted children (e.g. blockquote > p with no
    direct text) are skipped; parents whose nested blocks are all filtered
    out, or that mix direct text with nested blocks, are emitted whole.

    builder.apply_to_html re-runs this walk to match blocks by index, so any
    change here must keep extraction and re-insertion in lockstep.
    """
    claimed: set[int] = set()
    for tag in soup.find_all(BLOCK_TAGS):
        if any(id(parent) in claimed for parent in tag.parents):
            continue
        if any(parent.name in SKIP_PARENTS for parent in tag.parents):
            continue
        if not is_translatable(tag.get_text()):
            continue
        if tag.find(BLOCK_TAGS) is None or _has_direct_text(tag):
            claimed.add(id(tag))
            yield tag


def extract_blocks_from_html(html: str, doc_href: str) -> list[Block]:
    soup = BeautifulSoup(html, "html.parser")
    return [
        Block(id=f"{doc_href}#{i}", doc_href=doc_href, index=i, inner_html=tag.decode_contents())
        for i, tag in enumerate(iter_block_tags(soup))
    ]


def select_page_range(
    blocks: list[Block], start_page: int | None, end_page: int | None
) -> list[Block]:
    """Blocks belonging to documents start_page..end_page (1-based).

    A "page" is one document with translatable blocks, in extraction order —
    the closest stable unit an EPUB offers, since display pages depend on the
    reader. None means unbounded on that side.
    """
    hrefs = list(dict.fromkeys(b.doc_href for b in blocks))
    selected = set(hrefs[(start_page or 1) - 1 : end_page])
    return [b for b in blocks if b.doc_href in selected]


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
