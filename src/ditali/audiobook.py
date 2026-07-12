from __future__ import annotations

import itertools
import shutil
import subprocess
import wave
from pathlib import Path

FFMPEG_HINT = (
    "Không tìm thấy ffmpeg — cần để đóng gói audiobook M4B. "
    "Cài bằng: brew install ffmpeg (macOS) hoặc tải từ https://ffmpeg.org/download.html"
)

EXTRA_SEARCH_DIRS = [
    Path("/opt/homebrew/bin"),
    Path("/usr/local/bin"),
    Path("C:/Program Files/ffmpeg/bin"),
]


class AudiobookError(Exception):
    pass


def find_ffmpeg() -> Path | None:
    found = shutil.which("ffmpeg")
    if found:
        return Path(found)
    for directory in EXTRA_SEARCH_DIRS:
        for name in ("ffmpeg", "ffmpeg.exe"):
            candidate = directory / name
            if candidate.exists():
                return candidate
    return None


def write_wav(path: Path, samples, rate: int) -> None:
    """Write mono float samples in [-1, 1] as 16-bit PCM."""
    import numpy as np

    data = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm = (data * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(pcm.tobytes())


def write_silence(path: Path, rate: int, ms: int = 500) -> None:
    frames = int(rate * ms / 1000)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"\x00\x00" * frames)


def wav_duration_ms(path: Path) -> int:
    with wave.open(str(path), "rb") as f:
        return round(f.getnframes() * 1000 / f.getframerate())


def _escape(value: str) -> str:
    # ffmetadata: escape '=', ';', '#', '\' and newline with backslash.
    value = value.replace("\\", "\\\\")
    for ch in "=;#\n":
        value = value.replace(ch, f"\\{ch}")
    return value


def ffmetadata(
    title: str | None, author: str | None, chapter_marks: list[tuple[str, int, int]]
) -> str:
    lines = [";FFMETADATA1"]
    if title:
        lines.append(f"title={_escape(title)}")
    if author:
        lines.append(f"artist={_escape(author)}")
    for name, start, end in chapter_marks:
        lines += [
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={start}",
            f"END={end}",
            f"title={_escape(name)}",
        ]
    return "\n".join(lines) + "\n"


def build_m4b(
    wavs: list[tuple[Path, int]],
    chapter_titles: list[str],
    output: Path,
    work_dir: Path,
    title: str | None = None,
    author: str | None = None,
    timeout: float = 3600,
) -> None:
    """Concat segment wavs (same format) into one AAC .m4b with chapters."""
    exe = find_ffmpeg()
    if exe is None:
        raise AudiobookError(FFMPEG_HINT)

    concat = work_dir / "concat.txt"
    quoted = [str(p).replace("'", "'\\''") for p, _ in wavs]
    concat.write_text("".join(f"file '{q}'\n" for q in quoted), encoding="utf-8")

    marks: list[tuple[str, int, int]] = []
    cursor = 0
    for chapter_index, group in itertools.groupby(wavs, key=lambda entry: entry[1]):
        start = cursor
        for path, _ in group:
            cursor += wav_duration_ms(path)
        marks.append((chapter_titles[chapter_index], start, cursor))
    meta = work_dir / "ffmetadata.txt"
    meta.write_text(ffmetadata(title, author, marks), encoding="utf-8")

    cmd = [
        str(exe), "-y",
        "-f", "concat", "-safe", "0", "-i", str(concat),
        "-i", str(meta), "-map_metadata", "1",
        "-c:a", "aac", "-b:a", "64k",
        "-f", "ipod", str(output),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise AudiobookError(
            f"ffmpeg quá {int(timeout)}s không xong — thử lại hoặc kiểm tra dung lượng đĩa."
        ) from exc
    if result.returncode != 0 or not output.exists():
        raise AudiobookError(
            f"ffmpeg lỗi (exit {result.returncode}):\n{result.stderr[-2000:]}"
        )
