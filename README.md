# ditali

Dịch ebook (EPUB, PDF, MOBI/AZW3) từ tiếng Anh hoặc tiếng Đức sang tiếng Việt,
giữ nguyên định dạng, chạy hoàn toàn local bằng [Ollama](https://ollama.com) —
miễn phí, offline, không gửi nội dung sách đi đâu.

## Tính năng

- **Giữ nguyên định dạng**: cấu trúc chương, hình ảnh, CSS, in nghiêng/in đậm,
  link chú thích đều giữ nguyên. Dịch cả tiêu đề sách và mục lục; metadata
  ngôn ngữ đổi thành `vi`.
- **Nhiều định dạng đầu vào**: EPUB dịch trực tiếp; PDF, MOBI, AZW, AZW3
  tự convert qua [Calibre](https://calibre-ebook.com) trước khi dịch.
- **Tự nhận diện ngôn ngữ nguồn** (Anh/Đức) từ metadata hoặc nội dung,
  override được bằng `--from`.
- **Checkpoint & resume**: tiến độ lưu tự động sau mỗi batch. Ctrl+C thoải mái,
  chạy lại lệnh là tiếp tục đúng chỗ cũ — quan trọng vì dịch local chậm
  (một cuốn sách có thể mất vài giờ).
- **An toàn với model local**: kết quả dịch được kiểm tra thẻ HTML từng block;
  block nào model làm hỏng sẽ tự thử lại theo chuỗi fallback (dịch lại cả batch
  → dịch từng block → dịch bản text thuần → giữ nguyên gốc). File kết quả
  không bao giờ bị hỏng cấu trúc; block giữ nguyên gốc được liệt kê cuối phiên
  để soát tay. Không bao giờ ghi đè file gốc.

## Yêu cầu

| Thành phần | Ghi chú |
|---|---|
| Python ≥ 3.11 | |
| [uv](https://docs.astral.sh/uv/) | để cài đặt |
| [Ollama](https://ollama.com) | đang chạy (`ollama serve`) |
| [Calibre](https://calibre-ebook.com/download) | chỉ cần khi dịch PDF/MOBI/AZW3 |
| [ffmpeg](https://ffmpeg.org) | chỉ cần cho lệnh speak (tạo audiobook) |

Chạy được trên macOS và Windows (phát triển và dùng chính trên macOS).

## Cài đặt

```bash
git clone https://github.com/kulinh/ditali.git
cd ditali
uv tool install .

# Tùy chọn — muốn tạo audiobook (lệnh speak, cần Python 3.11/3.12):
uv tool install --force '.[tts]'
brew install ffmpeg

ollama pull gemma3:12b     # hoặc bản Gemma mới hơn / size khác
ditali check               # kiểm tra môi trường: Ollama, model, Calibre
```

Chọn size model theo RAM: máy 16GB → `gemma3:12b`; 32GB trở lên → `gemma3:27b`
(dịch tốt hơn rõ rệt, nhất là tiếng Đức).

## Cách dùng

```bash
ditali translate sach.epub              # → sach.vi.epub cùng thư mục
ditali translate sach.pdf -o ~/Books/   # convert bằng Calibre rồi dịch
ditali translate sach.epub --from de    # ép nguồn tiếng Đức (mặc định: tự nhận diện)
ditali translate sach.epub --model gemma3:27b   # đổi model cho lần chạy này
ditali translate sach.epub --fresh      # bỏ checkpoint, dịch lại từ đầu
ditali check                            # chẩn đoán môi trường

ditali speak sach.epub                  # đọc sách gốc (EN/DE) → sach.m4b
ditali speak sach.vi.epub               # đọc bản dịch tiếng Việt
ditali speak sach.epub --voice giong.wav --voice-text "transcript của mẫu"
```

Trong lúc dịch có thanh tiến độ (số block đã dịch / tổng, thời gian còn lại).
Kết thúc phiên sẽ có tóm tắt: bao nhiêu block dịch OK, bao nhiêu block mất
định dạng inline, bao nhiêu block giữ nguyên gốc (kèm vị trí để soát tay).

## Cấu hình

File config (tùy chọn):

- macOS/Linux: `~/.config/ditali/config.toml`
- Windows: `%APPDATA%\ditali\config.toml`

```toml
model = "gemma3:27b"
ollama_host = "http://localhost:11434"
```

Flag CLI luôn override config. Checkpoint lưu ở thư mục cache của hệ điều hành
(`~/Library/Caches/ditali` trên macOS), tự xóa khi dịch xong.

## Cách hoạt động

1. PDF/MOBI/AZW3 → convert sang EPUB bằng `ebook-convert` của Calibre.
2. Tách từng file chương (XHTML) thành các block văn bản (`<p>`, heading,
   `<li>`…), giữ nguyên thẻ inline bên trong; bỏ qua code (`pre`/`code`)
   và block không có chữ.
3. Gộp block liền kề (~1.500 ký tự / tối đa 5 block) thành một request gửi
   Ollama, đánh dấu `[[n]]` từng block, nhiệt độ thấp cho bản dịch ổn định.
4. Kiểm tra kết quả: đủ block, thẻ HTML khớp bản gốc. Hỏng → chuỗi fallback
   như mô tả ở trên. Kết quả lưu checkpoint ngay sau mỗi batch.
5. Ghép bản dịch vào đúng vị trí trong cây HTML, dịch tiêu đề + mục lục,
   xuất `ten-file.vi.epub`.

Kiến trúc module tách rời (`converter` → `extractor` → `translator` +
`checkpoint` → `builder`, CLI ở `cli.py`), backend dịch cô lập trong một
class nên sau này thêm backend API (Claude/GPT) không đụng phần còn lại.

## Audiobook (speak)

`ditali speak` chuyển ebook thành audiobook M4B có chương, chạy hoàn toàn
local bằng [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) (hỗ trợ 30 ngôn
ngữ, có vi/en/de); lần chạy đầu sẽ tải model từ HuggingFace. Trên Mac tốc độ
khoảng 1.5–2× thời lượng audio — sách dài cứ để chạy qua đêm, Ctrl+C và resume
thoải mái như translate. Đoạn nào TTS hỏng sẽ được thay bằng khoảng lặng và
liệt kê cuối phiên để soát tay. Giọng đọc cố định nhờ giọng mẫu đóng gói trong
`src/ditali/voices/` (tạo bằng `scripts/make_voices.py`).

## Giới hạn đã biết

- Chất lượng Đức→Việt của Gemma local kém hơn Anh→Việt.
- PDF nguồn xấu (header/footer lẫn vào text) thì EPUB convert ra cũng xấu —
  giới hạn của Calibre/PDF, không phải của tool.
- Thuộc tính `xml:lang` từng chương vẫn giữ ngôn ngữ gốc (một số app đọc
  TTS có thể chọn sai giọng đọc) — sẽ sửa ở bản sau.
- TTS chưa normalize số/viết tắt/công thức — tên riêng và số đọc có thể
  chưa chuẩn.

## Phát triển

```bash
uv sync
uv run pytest      # 127 test, không cần Ollama/Calibre/VoxCPM thật (dùng fake)
```

Spec thiết kế và kế hoạch triển khai nằm trong `docs/superpowers/`.
