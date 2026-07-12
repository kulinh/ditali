from __future__ import annotations

import time
from pathlib import Path

MODEL_ID = "openbmb/VoxCPM2"
VOICES_DIR = Path(__file__).parent / "voices"

TTS_INSTALL_HINT = (
    "Chưa cài phần TTS. Cài bằng: uv tool install --force 'ditali[tts]' "
    "(cần Python 3.11 hoặc 3.12). Lần chạy đầu sẽ tải model VoxCPM từ HuggingFace."
)


class SpeakerError(Exception):
    pass


def bundled_voice(lang: str) -> tuple[Path, str] | None:
    wav = VOICES_DIR / f"{lang}.wav"
    txt = VOICES_DIR / f"{lang}.txt"
    if wav.exists() and txt.exists():
        return wav, txt.read_text(encoding="utf-8").strip()
    return None


def resolve_voice(
    lang: str, voice: Path | None, voice_text: str | None
) -> tuple[Path | None, str | None]:
    if voice is not None:
        if voice_text is None:
            raise SpeakerError("--voice cần kèm --voice-text là transcript của audio mẫu.")
        if not voice.is_file():
            raise SpeakerError(f"Không tìm thấy file giọng mẫu: {voice}")
        return voice, voice_text
    found = bundled_voice(lang)
    if found:
        return found
    return None, None


class Speaker:
    def __init__(
        self,
        model_id: str = MODEL_ID,
        voice_wav: Path | None = None,
        voice_text: str | None = None,
        engine=None,
        retry_delay: float = 1.0,
    ):
        self.model_id = model_id
        self.voice_wav = voice_wav
        self.voice_text = voice_text
        self.retry_delay = retry_delay
        self._engine = engine

    @property
    def engine(self):
        if self._engine is None:
            try:
                from voxcpm import VoxCPM
            except ImportError as error:
                raise SpeakerError(TTS_INSTALL_HINT) from error
            self._engine = VoxCPM.from_pretrained(self.model_id, load_denoiser=False)
        return self._engine

    @property
    def sample_rate(self) -> int:
        return self.engine.tts_model.sample_rate

    def synthesize(self, text: str):
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                return self.engine.generate(
                    text=text,
                    prompt_wav_path=str(self.voice_wav) if self.voice_wav else None,
                    prompt_text=self.voice_text,
                    cfg_value=2.0,
                    inference_timesteps=10,
                )
            except SpeakerError:
                raise  # missing voxcpm — retrying will not help
            except Exception as error:
                last_error = error
                if attempt < 2:
                    time.sleep(self.retry_delay)
        raise SpeakerError(f"TTS lỗi sau 3 lần thử: {last_error}") from last_error
