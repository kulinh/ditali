from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from .config import cache_dir
from .translator import Translation


def file_key(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


class Checkpoint:
    def __init__(self, source_path: Path, model: str, directory: Path | None = None):
        directory = directory or cache_dir()
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / f"{file_key(source_path)}.json"
        self.model = model
        self.stored_model: str | None = None
        self.translations: dict[str, Translation] = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.stored_model = data.get("model")
                self.translations = {
                    block_id: Translation(block_id, entry["text"], entry["status"])
                    for block_id, entry in data["blocks"].items()
                }
            except (ValueError, KeyError, TypeError, AttributeError):
                # Corrupted or malformed checkpoint (ValueError covers both
                # json.JSONDecodeError and UnicodeDecodeError): fall back to a
                # fresh state; the file is overwritten on the next save.
                self.stored_model = None
                self.translations = {}

    def add(self, translations: list[Translation]) -> None:
        for t in translations:
            self.translations[t.block_id] = t
        self._save()

    def _save(self) -> None:
        data = {
            "model": self.model,
            "blocks": {
                t.block_id: {"text": t.text, "status": t.status}
                for t in self.translations.values()
            },
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def delete(self) -> None:
        self.path.unlink(missing_ok=True)
        self.translations = {}
        self.stored_model = None


class AudioCache:
    """Per-book directory of synthesized segment wavs plus a manifest.

    The manifest records the synthesis params (model, voice, lang) and the
    ids of segments that failed and were replaced with silence. A params
    mismatch (or corrupted manifest) wipes the cache: mixing voices in one
    audiobook is never wanted.
    """

    def __init__(self, source_path: Path, params: dict, directory: Path | None = None):
        base = directory or cache_dir()
        self.dir = base / f"{file_key(source_path)}-audio"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.dir / "manifest.json"
        self.params = params
        self.failed: set[str] = set()
        stored = None
        if self.manifest_path.exists():
            try:
                data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
                stored = data["params"]
                self.failed = set(data["failed"])
            except (ValueError, KeyError, TypeError):
                stored = None
        if stored != params:
            for wav in self.dir.glob("*.wav"):
                wav.unlink()
            self.failed = set()
            self._save()

    def wav_path(self, segment_id: str) -> Path:
        return self.dir / f"{segment_id}.wav"

    def has(self, segment_id: str) -> bool:
        return self.wav_path(segment_id).exists()

    def mark_failed(self, segment_id: str) -> None:
        self.failed.add(segment_id)
        self._save()

    def _save(self) -> None:
        data = {"params": self.params, "failed": sorted(self.failed)}
        tmp = self.manifest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.manifest_path)

    def delete(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
        self.failed = set()
