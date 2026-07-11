from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup
from ebooklib import ITEM_DOCUMENT, epub

from .extractor import _is_nav, iter_block_tags

DC_NS = "http://purl.org/dc/elements/1.1/"


def _replace_inner_html(tag, new_html: str) -> None:
    # NOTE: cannot use `.wrap` attribute access here — BeautifulSoup/Tag
    # defines a real `.wrap()` method, so `soup.wrap` returns that bound
    # method instead of the <wrap> tag. Use `.find("wrap")` explicitly.
    fragment = BeautifulSoup(f"<wrap>{new_html}</wrap>", "html.parser").find("wrap")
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


def _ensure_toc_uids(book: epub.EpubBook) -> None:
    """Backfill missing Link/Section uids before writing.

    ebooklib's NCX writer indexes navPoints by `item.uid`. When a book is
    read back with `options={"ignore_ncx": True}`, `book.toc` is rebuilt
    from the nav document, whose Link/Section entries carry no uid — write
    then crashes deep in lxml with `TypeError: Argument must be bytes or
    unicode, got 'NoneType'`. Assign a synthetic uid to any entry missing
    one so round-tripped books remain writable.
    """
    counter = 0

    def walk(entries):
        nonlocal counter
        for entry in entries:
            if isinstance(entry, tuple):
                section, children = entry
                if not getattr(section, "uid", None):
                    section.uid = f"toc_{counter}"
                    counter += 1
                walk(children)
            else:
                if not getattr(entry, "uid", None):
                    entry.uid = f"toc_{counter}"
                    counter += 1

    walk(book.toc)


def write_book(book: epub.EpubBook, output_path: Path) -> None:
    _ensure_toc_uids(book)
    epub.write_epub(str(output_path), book)
