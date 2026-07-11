from __future__ import annotations

# Common stopwords; ambiguous words (e.g. "in") are counted for one side only.
EN_WORDS = {
    "the", "and", "of", "to", "in", "is", "was", "that", "it", "he", "she",
    "for", "with", "as", "his", "her", "on", "at", "by", "not", "this",
}
DE_WORDS = {
    "der", "die", "das", "und", "ist", "nicht", "mit", "ein", "eine", "zu",
    "den", "von", "sich", "des", "auf", "für", "im", "dem", "war", "sie", "er",
}


def detect_language(texts: list[str]) -> str | None:
    words = [
        w.strip(".,;:!?\"'()").lower()
        for text in texts
        for w in text.split()
    ]
    en = sum(w in EN_WORDS for w in words)
    de = sum(w in DE_WORDS for w in words)
    if en == de:
        return None
    return "en" if en > de else "de"
