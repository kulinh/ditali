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


def test_parse_response_none_on_duplicate_markers():
    # A literal "[[1]]" inside the source text can make the model echo an
    # extra marker; the set-based check alone would silently drop it and
    # let blocks shift into each other's slots.
    assert parse_response("[[1]] a [[2]] b [[1]] c", 2) is None


def test_tags_match():
    assert tags_match("a <em>b</em> c", "x <em>y</em> z")
    assert not tags_match("a <em>b</em>", "a b")
    assert not tags_match('<a href="#">x</a>', "<em>x</em>")
    assert tags_match("plain", "thuần")


def test_strip_tags():
    assert strip_tags('It was <em>very</em> <a href="#">nice</a>.') == "It was very nice."
