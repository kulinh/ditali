from ebooklib import epub

from ditali.extractor import (
    Block,
    extract_blocks,
    extract_blocks_from_html,
    is_translatable,
    select_page_range,
)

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


def test_parent_text_kept_when_nested_block_filtered():
    html = "<li>Intro sentence before sublist <ul><li>7</li></ul></li>"
    blocks = extract_blocks_from_html(html, "x.xhtml")
    assert len(blocks) == 1
    assert blocks[0].inner_html == "Intro sentence before sublist <ul><li>7</li></ul>"


def test_parent_with_direct_text_and_emitted_child():
    html = "<li>Intro sentence: <ul><li>Sub A</li><li>7</li></ul></li>"
    blocks = extract_blocks_from_html(html, "x.xhtml")
    assert len(blocks) == 1
    assert blocks[0].inner_html == "Intro sentence: <ul><li>Sub A</li><li>7</li></ul>"


def test_nested_emitted_child_still_wins():
    html = "<blockquote><p>Real text.</p></blockquote>"
    blocks = extract_blocks_from_html(html, "x.xhtml")
    assert len(blocks) == 1
    assert blocks[0].inner_html == "Real text."


def test_skip_parents_actually_exercised():
    html = "<pre><table><td>inside pre</td></table></pre><p>outside</p>"
    blocks = extract_blocks_from_html(html, "x.xhtml")
    assert len(blocks) == 1
    assert blocks[0].inner_html == "outside"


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


def _range_blocks():
    return [
        Block("a.xhtml#0", "a.xhtml", 0, "a0"),
        Block("a.xhtml#1", "a.xhtml", 1, "a1"),
        Block("b.xhtml#0", "b.xhtml", 0, "b0"),
        Block("c.xhtml#0", "c.xhtml", 0, "c0"),
    ]


def test_select_page_range_slices_by_document():
    blocks = _range_blocks()
    assert select_page_range(blocks, 2, 3) == blocks[2:4]


def test_select_page_range_start_only_goes_to_end():
    blocks = _range_blocks()
    assert select_page_range(blocks, 2, None) == blocks[2:]


def test_select_page_range_end_only_starts_at_beginning():
    blocks = _range_blocks()
    assert select_page_range(blocks, None, 1) == blocks[:2]


def test_select_page_range_none_none_returns_all():
    blocks = _range_blocks()
    assert select_page_range(blocks, None, None) == blocks


def test_select_page_range_beyond_book_is_empty():
    assert select_page_range(_range_blocks(), 4, 9) == []
