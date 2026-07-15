# ditali

Biến ebook thành **bản dịch tiếng Việt** hoặc **audiobook** ngay trên máy của bạn:

- `ditali translate` — dịch ebook (EPUB, PDF, MOBI/AZW3) từ tiếng Anh hoặc tiếng
  Đức sang tiếng Việt, giữ nguyên định dạng, dùng model local qua
  [Ollama](https://ollama.com).
- `ditali speak` — đọc ebook (tiếng Việt, Anh hoặc Đức) thành audiobook M4B có
  chương, dùng model TTS [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) local.

Tất cả chạy offline, miễn phí, không gửi nội dung sách đi đâu. Ghép hai lệnh
lại là có quy trình trọn vẹn: sách tiếng Anh → dịch → nghe bản tiếng Việt.

```bash
ditali translate sach.epub        # → sach.vi.epub
ditali speak sach.vi.epub         # → sach.vi.m4b
```

## Tính năng

**Dịch (`translate`)**

- **Giữ nguyên định dạng**: cấu trúc chương, hình ảnh, CSS, in nghiêng/in đậm,
  link chú thích đều giữ nguyên. Dịch cả tiêu đề sách và mục lục; metadata
  ngôn ngữ đổi thành `vi`.
- **Nhiều định dạng đầu vào**: EPUB dịch trực tiếp; PDF, MOBI, AZW, AZW3
  tự convert qua [Calibre](https://calibre-ebook.com) trước khi dịch.
- **Tự nhận diện ngôn ngữ nguồn** (Anh/Đức) từ metadata hoặc nội dung,
  override được bằng `--from`.
- **An toàn với model local**: kết quả dịch được kiểm tra thẻ HTML từng block;
  block nào model làm hỏng sẽ tự thử lại theo chuỗi fallback (dịch lại cả batch
  → dịch từng block → dịch bản text thuần → giữ nguyên gốc). File kết quả
  không bao giờ bị hỏng cấu trúc; block giữ nguyên gốc được liệt kê cuối phiên
  để soát tay. Không bao giờ ghi đè file gốc.

**Audiobook (`speak`)**

- **M4B có chương**: mỗi chương sách thành một chapter trong file audio, kèm
  tiêu đề và tác giả — mở được bằng Apple Books, BookPlayer, và hầu hết app
  audiobook.
- **Ba ngôn ngữ**: vi, en, de — tự nhận diện từ metadata hoặc nội dung,
  override bằng `--lang`.
- **Giọng đọc nhất quán**: dùng giọng mẫu đóng gói sẵn theo ngôn ngữ, hoặc tự
  đưa giọng của bạn qua `--voice` + `--voice-text` (voice cloning từ vài giây
  audio mẫu).
- **Chịu lỗi**: đoạn nào TTS hỏng sau 3 lần thử sẽ thay bằng khoảng lặng và
  liệt kê cuối phiên; TTS hỏng liên tiếp nhiều đoạn thì dừng hẳn thay vì xuất
  ra audiobook toàn khoảng lặng.

**Chung cho cả hai lệnh**

- **Checkpoint & resume**: tiến độ lưu tự động. Ctrl+C thoải mái, chạy lại
  lệnh là tiếp tục đúng chỗ cũ — quan trọng vì chạy local chậm (một cuốn sách
  có thể mất vài giờ, sách dài cứ để chạy qua đêm).
- **Thanh tiến độ** với số block/đoạn đã xử lý và thời gian còn lại; kết thúc
  phiên có tóm tắt những chỗ cần soát tay.

## Yêu cầu

| Thành phần | Ghi chú |
|---|---|
| Python ≥ 3.11 | riêng phần TTS cần 3.11 hoặc 3.12 |
| [uv](https://docs.astral.sh/uv/) | để cài đặt |
| [Ollama](https://ollama.com) | cho `translate` — cần đang chạy (`ollama serve`) |
| [Calibre](https://calibre-ebook.com/download) | chỉ cần khi dịch PDF/MOBI/AZW3 |
| [ffmpeg](https://ffmpeg.org) | chỉ cần cho `speak` (đóng gói M4B) |

Chạy được trên macOS và Windows (phát triển và dùng chính trên macOS).

## Cài đặt

```bash
git clone https://github.com/kulinh/ditali.git
cd ditali
uv tool install .
```

**Dùng lệnh dịch** — cần Ollama và một model:

```bash
ollama pull gemma3:12b     # hoặc bản Gemma mới hơn / size khác
```

Chọn size model theo RAM: máy 16GB → `gemma3:12b`; 32GB trở lên → `gemma3:27b`
(dịch tốt hơn rõ rệt, nhất là tiếng Đức).

**Dùng lệnh audiobook** (tùy chọn, cần Python 3.11/3.12):

```bash
uv tool install --force '.[tts]'
brew install ffmpeg        # macOS; Windows tải từ ffmpeg.org
```

Lần chạy `speak` đầu tiên sẽ tải model VoxCPM2 từ HuggingFace (vài GB).

**Kiểm tra môi trường** — báo trạng thái Ollama, model, Calibre, TTS, ffmpeg:

```bash
ditali check
```

## Hướng dẫn sử dụng

### Dịch sách — `ditali translate`

```bash
ditali translate sach.epub                      # → sach.vi.epub cùng thư mục
ditali translate sach.pdf -o ~/Books/           # convert bằng Calibre rồi dịch
ditali translate sach.epub --from de            # ép nguồn tiếng Đức
ditali translate sach.epub --model gemma3:27b   # đổi model cho lần chạy này
ditali translate sach.epub --fresh              # bỏ checkpoint, dịch lại từ đầu
ditali translate sach.epub --start-page 10 --end-page 50  # chỉ dịch trang 10–50
```

| Option | Ý nghĩa |
|---|---|
| `-o, --output` | File hoặc thư mục đầu ra (mặc định: `ten-file.vi.epub` cùng thư mục) |
| `--from` | Ngôn ngữ nguồn `en`/`de` (mặc định: tự nhận diện) |
| `--model` | Model Ollama, override config |
| `--fresh` | Bỏ checkpoint, dịch lại từ đầu |
| `--start-page` | Dịch từ trang thứ N (mặc định: từ đầu sách) |
| `--end-page` | Dịch đến hết trang thứ N (mặc định: đến cuối sách) |

EPUB không có khái niệm trang cố định, nên "trang" ở đây là một document trong
sách — mỗi file HTML, thường tương ứng một chương. Phần ngoài khoảng chọn được
giữ nguyên bản gốc trong file xuất ra; khi dịch một phần, tựa sách và mục lục
cũng giữ nguyên.

Kết thúc phiên sẽ có tóm tắt: bao nhiêu block dịch OK, bao nhiêu block mất
định dạng inline, bao nhiêu block giữ nguyên gốc (kèm vị trí để soát tay).

### Tạo audiobook — `ditali speak`

```bash
ditali speak sach.vi.epub                       # → sach.vi.m4b cùng thư mục
ditali speak sach.epub                          # đọc thẳng sách gốc EN/DE
ditali speak sach.pdf -o ~/Audiobooks/          # convert rồi đọc
ditali speak sach.epub --lang en                # ép ngôn ngữ đọc
ditali speak sach.epub --voice giong.wav --voice-text "transcript của audio mẫu"
ditali speak sach.epub --fresh                  # bỏ checkpoint, đọc lại từ đầu
```

| Option | Ý nghĩa |
|---|---|
| `-o, --output` | File hoặc thư mục đầu ra (mặc định: `ten-file.m4b` cùng thư mục) |
| `--lang` | Ngôn ngữ sách `vi`/`en`/`de` (mặc định: tự nhận diện) |
| `--voice` | File audio mẫu (vài giây, mono) để cố định giọng đọc |
| `--voice-text` | Transcript đúng của audio mẫu — bắt buộc khi dùng `--voice` |
| `--fresh` | Bỏ checkpoint, tổng hợp lại từ đầu |

Tốc độ trên Mac khoảng 1.5–2× thời lượng audio (sách 10 tiếng nghe ≈ 15–20
tiếng chạy) — cứ để qua đêm, Ctrl+C và chạy lại lúc nào cũng được. Đổi giọng
hoặc đổi ngôn ngữ giữa chừng thì checkpoint tự làm lại từ đầu để audiobook
không bị lẫn hai giọng.

Không đưa `--voice` thì dùng giọng mẫu đóng gói trong `src/ditali/voices/`
(tạo bằng `scripts/make_voices.py`); chưa có giọng mẫu cho ngôn ngữ đó thì
VoxCPM tự sinh giọng — có thể thay đổi giữa các đoạn, tool sẽ cảnh báo.

## Cấu hình

File config (tùy chọn):

- macOS/Linux: `~/.config/ditali/config.toml`
- Windows: `%APPDATA%\ditali\config.toml`

```toml
model = "gemma3:27b"
ollama_host = "http://localhost:11434"
```

Flag CLI luôn override config. Checkpoint (bản dịch dở và wav từng đoạn) lưu
ở thư mục cache của hệ điều hành (`~/Library/Caches/ditali` trên macOS),
tự xóa khi xong việc.

## Cách hoạt động

**Dịch:**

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

**Audiobook:**

1. Cùng bước 1–2 như trên, rồi cắt văn bản mỗi chương thành các đoạn cỡ vừa
   cho TTS (theo câu, không cắt giữa câu).
2. Tổng hợp từng đoạn bằng VoxCPM2 với giọng mẫu cố định; mỗi đoạn xong lưu
   wav vào checkpoint ngay (resume theo đoạn).
3. Ghép toàn bộ wav bằng ffmpeg thành một file `.m4b` (AAC 64k) với chapter
   marks theo chương sách và metadata tiêu đề/tác giả.

Kiến trúc module tách rời (`converter` → `extractor` → `translator`/`chunker`
→ `speaker` + `checkpoint` → `builder`/`audiobook`, CLI ở `cli.py`), backend
dịch và TTS đều cô lập trong một class nên sau này thêm backend khác
(Claude/GPT, TTS khác) không đụng phần còn lại.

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
