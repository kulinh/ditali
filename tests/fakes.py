import re
from types import SimpleNamespace

_BLOCK_RE = re.compile(r"\[\[(\d+)\]\]\s*(.*?)(?=\s*\[\[\d+\]\]|\Z)", re.S)


def _resp(content: str):
    return SimpleNamespace(message=SimpleNamespace(content=content))


class FakeOllamaClient:
    """Deterministic stand-in for ollama.Client.

    Echoes each [[n]] block back through `transform` (default: prefix 'VI:').
    The first `garbage_calls` chat() calls return unparseable text instead.
    """

    def __init__(self, transform=None, garbage_calls=0):
        self.transform = transform or (lambda s: f"VI:{s}")
        self.garbage_calls = garbage_calls
        self.calls = 0

    def chat(self, model, messages, options=None):
        self.calls += 1
        if self.calls <= self.garbage_calls:
            return _resp("I cannot help with markers today.")
        user = messages[-1]["content"]
        parts = [f"[[{n}]] {self.transform(t)}" for n, t in _BLOCK_RE.findall(user)]
        return _resp("\n\n".join(parts))


class RaisingClient:
    def chat(self, model, messages, options=None):
        raise ConnectionError("connection refused")
