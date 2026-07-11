# Ditali — CLI dịch ebook Anh/Đức → Việt

**Ngày:** 2026-07-11
**Trạng thái:** Đã duyệt thiết kế

## Mục tiêu

CLI đơn giản dịch ebook (EPUB, PDF, MOBI/AZW3) từ tiếng Anh hoặc tiếng Đức sang tiếng Việt, xuất ra EPUB giữ nguyên định dạng. Chạy trên macOS (chính) và Windows. Dịch bằng model local qua Ollama (Gemma), miễn phí, offline.

## Phạm vi

**Có:**
- Đầu vào: EPUB trực tiếp; PDF/MOBI/AZW3 convert sang EPUB qua Calibre (`ebook-convert`).
- Đầu ra: EPUB tiếng Việt giữ nguyên cấu trúc chương, CSS, hình ảnh, mục lục; metadata ngôn ngữ đổi thành `vi`; dịch cả tiêu đề sách và nhãn mục lục.
- Nguồn: tiếng Anh hoặc tiếng Đức, tự nhận diện từ metadata EPUB, override bằng `--from`.
- Checkpoint/resume tự động.
- Lệnh `check` chẩn đoán môi trường.

**Không (YAGNI):**
- Không hỗ trợ API cloud (Claude/GPT/DeepL) — có thể thêm sau.
- Không GUI, không dịch song ngữ, không glossary tùy chỉnh (bản đầu).
- Không xử lý PDF/MOBI trong code — dựa hoàn toàn vào Calibre.

## Giao diện CLI

```bash
ditali translate sach.epub                    # → sach.vi.epub cùng thư mục
ditali translate sach.pdf -o ~/Books/         # convert qua Calibre rồi dịch
ditali translate sach.epub --from de          # ép nguồn tiếng Đức (mặc định: auto)
ditali translate sach.epub --model gemma3:27b # override model
ditali translate sach.epub --fresh            # bỏ checkpoint, dịch lại từ đầu
ditali check                                  # kiểm tra Ollama, model, Calibre
```

- Config: `~/.config/ditali/config.toml` (macOS/Linux), `%APPDATA%\ditali\config.toml` (Windows) — dùng `platformdirs`. Chứa: model mặc định, host Ollama. Flag CLI override config.
- Model mặc định: bản Gemma mới nhất trên Ollama tại thời điểm cài đặt (xác định khi triển khai, chọn size theo RAM máy); không khóa cứng trong code — luôn đọc từ config/flag.

## Kiến trúc

Python 3.11+, quản lý bằng `uv`, entry point console script `ditali`.

Thư viện: `ebooklib` (đọc/ghi EPUB), `beautifulsoup4` + `lxml` (xử lý XHTML), `ollama` (client), `typer` (CLI), `rich` (progress), `platformdirs` (đường dẫn config/cache).

Module tách rời, mỗi module test độc lập:

| Module | Trách nhiệm | Vào → Ra |
|---|---|---|
| `converter` | Gọi Calibre `ebook-convert` cho PDF/MOBI/AZW3 | đường dẫn file → đường dẫn EPUB tạm |
| `extractor` | Duyệt EPUB, tách block văn bản cần dịch | EPUB → danh sách `Block(id, doc_href, inner_html)` |
| `translator` | Batch block, gọi Ollama, validate kết quả | list block + ngôn ngữ nguồn → list bản dịch |
| `checkpoint` | Lưu/đọc tiến độ dịch | trạng thái ↔ file JSON trong cache dir |
| `builder` | Ghép bản dịch vào EPUB, cập nhật metadata/TOC | EPUB gốc + bản dịch → EPUB đầu ra |
| `cli` | Typer app, wiring, progress bar, thông báo lỗi | — |

## Luồng xử lý

1. **Convert** (nếu không phải EPUB): chạy `ebook-convert input output.epub`. Tìm binary theo PATH; trên macOS thêm `/Applications/calibre.app/Contents/MacOS/`, trên Windows thêm đường dẫn cài mặc định của Calibre.
2. **Tách block**: với mỗi content document (XHTML), parse bằng BeautifulSoup, lấy các block-level element chứa văn bản: `p`, `h1`–`h6`, `li`, `blockquote`, `td`/`th`, `caption`, `figcaption`, `dt`/`dd`. Bỏ qua block rỗng, block chỉ chứa số/ký hiệu, và nội dung trong `pre`/`code`. Block giữ **inner HTML** (thẻ inline: `em`, `i`, `b`, `strong`, `a`, `span`, `sup`…). Mỗi block có id ổn định: `(doc_href, thứ tự trong doc)`.
3. **Nhận diện ngôn ngữ**: đọc `dc:language` trong metadata; nếu thiếu/mơ hồ, đoán từ ~10 block đầu bằng heuristic từ vựng đơn giản (không thêm dependency); `--from` override tất cả.
4. **Dịch theo batch**: gộp block liền kề đến ngưỡng ~1.500 ký tự (tối đa 5 block/batch). Prompt gửi Ollama (`/api/chat`): system prompt cố định yêu cầu dịch văn học tự nhiên sang tiếng Việt, giữ nguyên thẻ HTML, không thêm bình luận; user message chứa các block đánh số `[[1]]`, `[[2]]`… Nhiệt độ thấp (0.3).
5. **Validate từng batch**: (a) đủ số block trả về; (b) tập thẻ HTML mỗi block khớp bản gốc. Sai → retry cả batch 1 lần; vẫn sai → dịch từng block riêng lẻ; block vẫn sai thẻ → dịch bản text thuần (strip thẻ inline, chấp nhận mất định dạng inline ở block đó); vẫn lỗi (Ollama trả rác) → giữ nguyên văn gốc, ghi nhận vào báo cáo cuối phiên.
6. **Ghép**: thay inner HTML từng block bằng bản dịch trong cây BeautifulSoup, serialize lại vào EPUB. Dịch `dc:title` và các nhãn trong nav/NCX cùng cơ chế. Đặt `dc:language = vi`.
7. **Xuất**: ghi `ten-file.vi.epub` (hoặc vào thư mục `-o`). Không bao giờ ghi đè file gốc.

## Checkpoint / Resume

- File trạng thái: `<cache_dir>/ditali/<sha256-12 ký tự của file gốc>.json`, chứa: đường dẫn gốc, model, ngôn ngữ nguồn, map `block_id → bản dịch`.
- Ghi ra đĩa sau mỗi batch (atomic write: ghi file tạm rồi rename).
- Chạy lại cùng file: bỏ qua block đã có trong checkpoint. `--fresh` xóa checkpoint trước khi chạy.
- Đổi model giữa chừng → cảnh báo (bản dịch sẽ lẫn hai model) nhưng vẫn cho tiếp tục.
- Dịch xong, xuất file thành công → xóa checkpoint.

## Xử lý lỗi & UX

- `ditali check` và đầu lệnh `translate` kiểm tra: Ollama có phản hồi không (kèm hướng dẫn `ollama serve`), model có trong `ollama list` không (kèm lệnh `ollama pull <model>` chính xác), Calibre có không (chỉ khi đầu vào cần convert, kèm link cài).
- Ollama rớt giữa chừng (timeout/connection): retry 3 lần có backoff; vẫn lỗi → thoát sạch sẽ với thông báo, tiến độ đã lưu.
- Cuối phiên: in tóm tắt — số block dịch OK, số block fallback text thuần, số block giữ nguyên gốc (kèm vị trí để soát tay).
- Progress bar (`rich`): block đã dịch/tổng, tốc độ block/phút, ETA.

## Kiểm thử

- `pytest`. EPUB mẫu nhỏ (2 chương, có inline tags, ảnh, TOC) làm fixture, sinh bằng script trong `tests/`.
- Unit: extractor (tách đúng block, bỏ qua đúng thứ), builder (ghép đúng chỗ, không phá cấu trúc — so sánh cây DOM), checkpoint (ghi/đọc/resume), translator validate (đếm block, so thẻ, luồng fallback) với fake Ollama client.
- Integration: dịch EPUB mẫu end-to-end với fake client → mở lại EPUB kết quả, kiểm tra nội dung + metadata.
- Không test tự động phần gọi Calibre/Ollama thật (kiểm tay qua `ditali check`).

## Rủi ro đã biết

- Chất lượng Đức→Việt của Gemma local kém hơn Anh→Việt; người dùng chấp nhận đánh đổi (miễn phí/offline). Kiến trúc `translator` tách rời nên sau này thêm backend API dễ dàng.
- PDF convert qua Calibre có thể ra EPUB xấu (header/footer lẫn vào text) — giới hạn của nguồn PDF, ngoài phạm vi tool.
