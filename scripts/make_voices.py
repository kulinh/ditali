"""Tạo giọng mẫu đóng gói cho ditali speak.

Chạy MỘT LẦN trên máy đã cài ditali[tts] (Mac của bạn), không phải trong CI:

    uv run --extra tts python scripts/make_voices.py            # cả 3 ngôn ngữ
    uv run --extra tts python scripts/make_voices.py vi --seed 7

Với mỗi ngôn ngữ, script sinh một câu mẫu bằng VoxCPM (giọng ngẫu nhiên theo
seed) và ghi cặp file vào src/ditali/voices/{lang}.wav + {lang}.txt.
Nghe thử file wav; chưa ưng thì chạy lại với --seed khác; ưng rồi commit.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ditali.audiobook import write_wav
from ditali.speaker import MODEL_ID, VOICES_DIR

SAMPLE_TEXTS = {
    "vi": "Ngày xưa, ở một ngôi làng nhỏ ven sông, có một cậu bé rất thích đọc sách.",
    "en": "Once upon a time, in a small village by the river, there lived a boy who loved books.",
    "de": "Es war einmal ein Junge in einem kleinen Dorf am Fluss, der Bücher über alles liebte.",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("langs", nargs="*", default=list(SAMPLE_TEXTS),
                        help="Ngôn ngữ cần tạo (mặc định: vi en de)")
    parser.add_argument("--seed", type=int, default=42, help="Seed đổi giọng")
    args = parser.parse_args()

    from voxcpm import VoxCPM

    model = VoxCPM.from_pretrained(MODEL_ID, load_denoiser=False)
    VOICES_DIR.mkdir(exist_ok=True)
    for lang in args.langs:
        text = SAMPLE_TEXTS[lang]
        print(f"Đang tạo giọng {lang} (seed={args.seed})…")
        wav = model.generate(text=text, cfg_value=2.0, inference_timesteps=10,
                             seed=args.seed)
        write_wav(VOICES_DIR / f"{lang}.wav", wav, model.tts_model.sample_rate)
        (VOICES_DIR / f"{lang}.txt").write_text(text + "\n", encoding="utf-8")
        print(f"  → {VOICES_DIR / f'{lang}.wav'}")
    print("Nghe thử các file wav, ưng thì commit; muốn giọng khác chạy lại với --seed khác.")


if __name__ == "__main__":
    main()
