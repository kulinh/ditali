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


def test_split_sentences_keeps_curly_closing_quotes():
    text = 'He said ”go.” Then left.'
    expected = ['He said ”go.”', 'Then left.']
    assert split_sentences(text) == expected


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
