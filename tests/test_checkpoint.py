from ditali.checkpoint import Checkpoint, file_key
from ditali.translator import Translation


def make_source(tmp_path):
    p = tmp_path / "book.epub"
    p.write_bytes(b"fake epub bytes")
    return p


def test_file_key_stable_and_short(tmp_path):
    p = make_source(tmp_path)
    assert file_key(p) == file_key(p)
    assert len(file_key(p)) == 12


def test_add_persists_and_reloads(tmp_path):
    src = make_source(tmp_path)
    cp = Checkpoint(src, model="gemma3:12b", directory=tmp_path / "cache")
    cp.add([Translation("ch1#0", "Xin chào", "ok"), Translation("ch1#1", "b", "plain")])

    cp2 = Checkpoint(src, model="gemma3:12b", directory=tmp_path / "cache")
    assert cp2.stored_model == "gemma3:12b"
    assert cp2.translations["ch1#0"].text == "Xin chào"
    assert cp2.translations["ch1#1"].status == "plain"


def test_fresh_checkpoint_is_empty(tmp_path):
    cp = Checkpoint(make_source(tmp_path), model="m", directory=tmp_path / "cache")
    assert cp.translations == {}
    assert cp.stored_model is None


def test_delete_removes_file(tmp_path):
    src = make_source(tmp_path)
    cp = Checkpoint(src, model="m", directory=tmp_path / "cache")
    cp.add([Translation("a#0", "x", "ok")])
    assert cp.path.exists()
    cp.delete()
    assert not cp.path.exists()
    assert cp.translations == {}
    cp.delete()  # idempotent


def test_unicode_survives_roundtrip(tmp_path):
    src = make_source(tmp_path)
    cp = Checkpoint(src, model="m", directory=tmp_path / "cache")
    cp.add([Translation("a#0", "Đàn cò trắng bay lượn", "ok")])
    cp2 = Checkpoint(src, model="m", directory=tmp_path / "cache")
    assert cp2.translations["a#0"].text == "Đàn cò trắng bay lượn"
