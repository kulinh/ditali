import pytest
from ebooklib import epub


@pytest.fixture
def sample_epub(tmp_path):
    """A small English EPUB: 2 chapters, inline tags, pre/code, numeric li, TOC."""
    book = epub.EpubBook()
    book.set_identifier("test-123")
    book.set_title("A Little Book")
    book.set_language("en")

    c1 = epub.EpubHtml(title="Chapter One", file_name="ch1.xhtml", lang="en")
    c1.content = (
        "<html><body>"
        "<h1>Chapter One</h1>"
        "<p>The cat sat on the mat.</p>"
        '<p>It was <em>very</em> happy, see the <a href="ch2.xhtml">note</a>.</p>'
        '<pre><code>print("keep me")</code></pre>'
        "</body></html>"
    )
    c2 = epub.EpubHtml(title="Chapter Two", file_name="ch2.xhtml", lang="en")
    c2.content = (
        "<html><body>"
        "<h1>Chapter Two</h1>"
        "<ul><li>First item of the list</li><li>42</li></ul>"
        "<p>The end of the story.</p>"
        "</body></html>"
    )
    book.add_item(c1)
    book.add_item(c2)
    book.toc = (
        epub.Link("ch1.xhtml", "Chapter One", "ch1"),
        epub.Link("ch2.xhtml", "Chapter Two", "ch2"),
    )
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", c1, c2]

    path = tmp_path / "sample.epub"
    epub.write_epub(str(path), book)
    return path
