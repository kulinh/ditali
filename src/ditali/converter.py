from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

CONVERTIBLE_SUFFIXES = {".pdf", ".mobi", ".azw", ".azw3"}

EXTRA_SEARCH_DIRS = [
    Path("/Applications/calibre.app/Contents/MacOS"),
    Path("C:/Program Files/Calibre2"),
]

INSTALL_HINT = (
    "Không tìm thấy Calibre (ebook-convert). "
    "Cài từ https://calibre-ebook.com/download rồi chạy lại."
)


class ConverterError(Exception):
    pass


def needs_conversion(path: Path) -> bool:
    return path.suffix.lower() in CONVERTIBLE_SUFFIXES


def find_ebook_convert() -> Path | None:
    found = shutil.which("ebook-convert")
    if found:
        return Path(found)
    for directory in EXTRA_SEARCH_DIRS:
        for name in ("ebook-convert", "ebook-convert.exe"):
            candidate = directory / name
            if candidate.exists():
                return candidate
    return None


def convert_to_epub(input_path: Path, work_dir: Path, timeout: float = 1800) -> Path:
    exe = find_ebook_convert()
    if exe is None:
        raise ConverterError(INSTALL_HINT)
    output = work_dir / (input_path.stem + ".epub")
    try:
        result = subprocess.run(
            [str(exe), str(input_path), str(output)],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConverterError(
            f"ebook-convert quá {int(timeout)}s không xong — file nguồn có thể bị hỏng."
        ) from exc
    if result.returncode != 0 or not output.exists():
        raise ConverterError(
            f"ebook-convert lỗi (exit {result.returncode}):\n{result.stderr[-2000:]}"
        )
    return output
