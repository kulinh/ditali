from ditali.lang import detect_language


def test_detects_english():
    assert detect_language(["The cat sat on the mat and it was happy."]) == "en"


def test_detects_german():
    assert detect_language(["Die Katze saß auf der Matte und sie war glücklich."]) == "de"


def test_none_when_unsure():
    assert detect_language(["12345 !!!"]) is None
    assert detect_language([]) is None
