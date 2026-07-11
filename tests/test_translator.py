import pytest

from ditali.extractor import Block
from ditali.translator import TranslationError, Translator
from tests.fakes import FakeOllamaClient, RaisingClient


def blk(i, html):
    return Block(id=f"d#{i}", doc_href="d", index=i, inner_html=html)


def make(client):
    return Translator(model="fake", host="http://unused", client=client)


def test_happy_path_batch():
    t = make(FakeOllamaClient())
    result = t.translate_batch([blk(0, "Hello"), blk(1, "Hi <em>you</em>")], "en")
    assert [r.status for r in result] == ["ok", "ok"]
    assert result[0].text == "VI:Hello"
    assert result[1].text == "VI:Hi <em>you</em>"
    assert [r.block_id for r in result] == ["d#0", "d#1"]


def test_garbage_once_recovers_on_batch_retry():
    client = FakeOllamaClient(garbage_calls=1)
    result = make(client).translate_batch([blk(0, "Hello")], "en")
    assert result[0].status == "ok"
    assert client.calls == 2


def test_tag_breaking_falls_back_to_plain():
    # transform drops all tags -> tags_match fails for tagged blocks at every
    # HTML attempt; the plain-text attempt succeeds with stripped source
    client = FakeOllamaClient(transform=lambda s: "VI plain")
    result = make(client).translate_batch([blk(0, "Hi <em>you</em>")], "en")
    assert result[0].status == "plain"
    assert result[0].text == "VI plain"


def test_permanent_garbage_keeps_original():
    client = FakeOllamaClient(garbage_calls=10**9)
    result = make(client).translate_batch([blk(0, "Hi <em>you</em>")], "en")
    assert result[0].status == "kept"
    assert result[0].text == "Hi <em>you</em>"


def test_connection_error_raises_translation_error(monkeypatch):
    monkeypatch.setattr("ditali.translator.time.sleep", lambda s: None)
    with pytest.raises(TranslationError):
        make(RaisingClient()).translate_batch([blk(0, "Hello")], "en")


def test_response_error_raises_immediately_without_retry(monkeypatch):
    import ollama

    sleeps = []
    monkeypatch.setattr("ditali.translator.time.sleep", sleeps.append)

    class ResponseErrorClient:
        def __init__(self):
            self.calls = 0

        def chat(self, model, messages, options=None):
            self.calls += 1
            raise ollama.ResponseError("model not found")

    client = ResponseErrorClient()
    with pytest.raises(TranslationError):
        make(client).translate_batch([blk(0, "Hello")], "en")
    assert client.calls == 1
    assert sleeps == []


def test_connection_error_sleeps_only_between_attempts(monkeypatch):
    sleeps = []
    monkeypatch.setattr("ditali.translator.time.sleep", sleeps.append)
    with pytest.raises(TranslationError):
        make(RaisingClient()).translate_batch([blk(0, "Hello")], "en")
    assert sleeps == [1, 2]
