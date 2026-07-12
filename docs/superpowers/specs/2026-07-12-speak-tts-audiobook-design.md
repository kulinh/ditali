# ditali speak — chuyển ebook thành audiobook bằng VoxCPM

**Ngày:** 2026-07-12
**Trạng thái:** Đã duyệt thiết kế

## Mục tiêu

Thêm lệnh `ditali speak` chuyển ebook (EPUB, hoặc PDF/MOBI/AZW3 qua Calibre)
thành audiobook M4B bằng [VoxCPM2](https://github.com/OpenBMB/VoxCPM) chạy
hoàn toàn local. Hỗ trợ cả hai luồng:

- Đọc **sách gốc** tiếng Anh hoặc Đức (`ditali speak sach.epub`).
- Đọc **bản dịch** tiếng Việt do ditali tạo ra (`ditali speak sach.vi.epub`).

Môi trường chạy chính: **Mac Apple Silicon** (PyTorch MPS). VoxCPM2 hỗ trợ
30 ngôn ngữ gồm vi/en/de, license Apache-2.0, chạy offline sau lần tải model
đầu tiên.

## Quyết định thiết kế (đã chốt với người dùng)

| Câu hỏi | Quyết định |
|---|---|
| Phần cứng chính | Mac Apple Silicon (MPS; fallback cuda→mps→cpu) |
| Định dạng đầu ra | M4B một file, có chapter markers, đóng gói bằng ffmpeg |
| Giọng đọc | Giọng mẫu đóng gói sẵn theo ngôn ngữ; `--voice` override |
| Hình dáng CLI | Lệnh `speak` riêng, `translate` giữ nguyên |
| Tích hợp | Optional extra `ditali[tts]`, import trực tiếp trong module riêng |

## CLI

```bash
ditali speak sach.epub                 # đọc sách gốc (tự nhận diện EN/DE) → sach.m4b
ditali speak sach.vi.epub              # đọc bản dịch tiếng Việt → sach.vi.m4b
ditali speak sach.epub --lang de       # ép ngôn ngữ
ditali speak sach.epub --voice my.wav --voice-text "transcript của mẫu"
ditali speak sach.epub -o ~/Audiobooks/
ditali speak sach.epub --fresh         # bỏ checkpoint, tạo lại từ đầu
```

- Nhận diện ngôn ngữ: metadata `dc:language` trước (bản dịch ditali đã ghi
  `vi`), fallback `detect_language()` hiện có (EN/DE). `--lang` override.
- PDF/MOBI/AZW3 tự convert qua Calibre như `translate`.
- Output mặc định: cùng thư mục file nguồn, đổi đuôi `.m4b`. Không bao giờ
  ghi đè file nguồn.
- `ditali check` mở rộng: báo trạng thái extra TTS, ffmpeg, model VoxCPM
  đã tải chưa.
- Chưa cài `ditali[tts]` hoặc thiếu ffmpeg → lỗi tiếng Việt thân thiện kèm
  lệnh cài, theo pattern lỗi Calibre hiện tại.

## Kiến trúc module

Giữ kiến trúc tách rời hiện có (`converter` → `extractor` → … → CLI):

| Module | Vai trò |
|---|---|
| `speaker.py` (mới) | Class `Speaker` bọc VoxCPM (tương tự `Translator` bọc Ollama): load `openbmb/VoxCPM2`, device tự chọn cuda→mps→cpu (`optimize=False` khi không phải CUDA), `synthesize(text) -> wav ndarray`. Import `voxcpm` chỉ nằm trong module này; thiếu package → raise lỗi có hướng dẫn cài |
| `chunker.py` (mới) | Ghép/tách `Block` (tái dùng `extractor`) thành đoạn TTS: lấy text thuần (strip inline tags), tách theo câu, mỗi đoạn ~400–600 ký tự. Giữ mapping đoạn → chương để đặt chapter markers |
| `audiobook.py` (mới) | Ghép segment wav theo chương, encode AAC, đóng gói M4B với chapter markers + metadata (tên sách, tác giả) bằng ffmpeg. Tự tìm ffmpeg trong PATH như pattern `find_ebook_convert()` |
| `cli.py` (sửa) | Thêm lệnh `speak`; progress bar theo segment kèm ước lượng thời gian còn lại (phiên chạy nhiều giờ); tóm tắt cuối phiên |

## Data flow & checkpoint

```
EPUB → converter (tái dùng) → extract_blocks (tái dùng) → chunker
     → Speaker.synthesize từng đoạn → ghi segment-NNNNN.wav vào cache
     → xong hết → audiobook.py ghép + encode → sach.m4b → xóa cache
```

- **Resume:** mỗi đoạn xong ghi ngay file wav vào thư mục cache (keyed theo
  hash file nguồn, cùng cơ chế `file_key()` của checkpoint hiện tại) kèm
  manifest JSON (danh sách đoạn, tham số giọng/model). Ctrl+C chạy lại là
  tiếp tục đúng đoạn dở. Manifest lệch tham số (đổi voice/model) → coi như
  fresh. Sách ~10h audio ≈ 5GB wav tạm, xóa sau khi đóng gói.
- **Đoạn lỗi:** retry 2 lần; vẫn hỏng → chèn khoảng lặng ngắn thay thế và
  liệt kê vị trí cuối phiên để soát tay (giống pattern "block giữ nguyên
  gốc" của translate).

## Giọng đọc

- Đóng gói trong package 3 cặp file (audio mẫu 16kHz vài giây + transcript):
  `vi`, `en`, `de` — tạo một lần bằng Voice Design của VoxCPM, giọng đọc
  sách trung tính. Tự chọn theo ngôn ngữ sách. Dùng reference audio cố định
  để giọng nhất quán cả cuốn (VoxCPM không có mẫu sẽ sinh giọng ngẫu nhiên,
  trôi giữa các đoạn).
- `--voice file.wav --voice-text "transcript"` để clone giọng tùy ý.

## Packaging

```toml
[project.optional-dependencies]
tts = ["voxcpm>=2", "soundfile", "numpy"]
```

- Cài: `uv tool install "ditali[tts]"`.
- Extra `tts` yêu cầu Python `<3.13` (constraint của voxcpm) — ghi rõ README.
- ffmpeg là external tool như Calibre: tự tìm trong PATH, hướng dẫn cài
  (`brew install ffmpeg`).

## Testing

- `chunker`: unit test thuần (tách câu, giới hạn độ dài, strip inline tags,
  mapping chương).
- `Speaker`: fake backend, không tải model thật; test thiếu voxcpm → thông
  báo cài đặt đúng.
- `audiobook`: ghép wav nhỏ + chapter metadata; skip nếu không có ffmpeg.
- CLI `speak`: end-to-end với fake Speaker trên fixture EPUB sẵn có.

## Giới hạn đã biết (v1)

- Tốc độ trên Mac chậm hơn realtime (~1.5–2×): sách dài chạy qua đêm là
  bình thường — checkpoint/resume là bắt buộc.
- Lần chạy đầu tải model VoxCPM2 (~vài GB) từ HuggingFace — cần mạng một
  lần, sau đó offline hoàn toàn.
- Text normalization (số, viết tắt, công thức) để ngoài scope v1, chỉnh dần
  sau khi nghe thực tế.
