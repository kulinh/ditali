from ebooklib import epub


def test_sample_epub_opens(sample_epub):
    book = epub.read_epub(str(sample_epub), options={"ignore_ncx": True})
    assert book.get_metadata("DC", "title")[0][0] == "A Little Book"
