from ebooklib import ITEM_DOCUMENT, epub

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


def _nested_toc_epub(path):
    """A small EPUB whose toc nests Chapter One under a Section."""
    book = epub.EpubBook()
    book.set_identifier("test-456")
    book.set_title("A Nested Book")
    book.set_language("en")

    c1 = epub.EpubHtml(title="Chapter One", file_name="ch1.xhtml", lang="en")
    c1.content = "<html><body><h1>Chapter One</h1><p>Text one.</p></body></html>"
    c2 = epub.EpubHtml(title="Chapter Two", file_name="ch2.xhtml", lang="en")
    c2.content = "<html><body><h1>Chapter Two</h1><p>Text two.</p></body></html>"
    book.add_item(c1)
    book.add_item(c2)
    book.toc = (
        (epub.Section("Part One"), (epub.Link("ch1.xhtml", "Chapter One", "ch1"),)),
        epub.Link("ch2.xhtml", "Chapter Two", "ch2"),
    )
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", c1, c2]
    epub.write_epub(str(path), book)
    return path


def test_nested_toc_roundtrip(tmp_path):
    src = _nested_toc_epub(tmp_path / "nested.epub")
    book = epub.read_epub(str(src), options={"ignore_ncx": True})

    # ebooklib round-trips the nested shape faithfully: a (Section, children)
    # tuple stays a tuple (rebuilt from nav.xhtml), the flat Link stays a Link.
    assert isinstance(book.toc[0], tuple)
    section, children = book.toc[0]
    assert isinstance(section, epub.Section)
    assert isinstance(children[0], epub.Link)
    assert not isinstance(book.toc[1], tuple)

    assert collect_toc_titles(book) == ["Part One", "Chapter One", "Chapter Two"]

    apply_toc_titles(
        book,
        {
            "Part One": "Phần Một",
            "Chapter One": "Chương Một",
            "Chapter Two": "Chương Hai",
        },
    )
    assert collect_toc_titles(book) == ["Phần Một", "Chương Một", "Chương Hai"]

    out = tmp_path / "out.epub"
    write_book(book, out)

    result = epub.read_epub(str(out), options={"ignore_ncx": True})
    assert collect_toc_titles(result) == ["Phần Một", "Chương Một", "Chương Hai"]
