# Dịch theo khoảng trang (`--start-page` / `--end-page`) — GitHub issue #2

## Bối cảnh

Issue #2 đề nghị thêm option chỉ định trang bắt đầu/kết thúc khi dịch, để chỉ
dịch phần nằm giữa:

```bash
ditali translate sach.epub --start-page 10 --end-page 50
```

EPUB không có khái niệm "trang" cố định (trang hiển thị phụ thuộc thiết bị và
cỡ chữ). Đơn vị ổn định gần nhất là **document trong sách** — mỗi file HTML
trong spine, thường tương ứng một chương. Spec này map "page" = document thứ N
(đánh số từ 1, theo thứ tự xuất hiện trong sách, chỉ tính document có văn bản
dịch được).

## Hành vi

- `ditali translate sach.epub --start-page 10 --end-page 50`: chỉ dịch các
  block thuộc document 10–50; phần còn lại giữ nguyên bản gốc trong EPUB đầu ra.
- Có thể dùng riêng lẻ: chỉ `--start-page` (dịch từ đó đến hết) hoặc chỉ
  `--end-page` (dịch từ đầu đến đó).
- Đánh số 1-based, tính trên các document có block dịch được (document chỉ chứa
  ảnh không tính).
- Khi khoảng chọn KHÔNG phủ toàn bộ sách: bỏ qua bước dịch title/TOC — tránh
  mục lục tiếng Việt trỏ vào chương chưa dịch. Khi khoảng phủ đủ (hoặc không
  truyền option): hành vi như cũ.
- Detect ngôn ngữ nguồn dựa trên block trong khoảng đã chọn.
- Progress và thống kê tính trên block trong khoảng.
- Checkpoint hoạt động như cũ (resume theo block id); xong thì xoá như hiện tại.

## Validate

- `--start-page`/`--end-page` phải ≥ 1 (typer `min=1`, exit 2).
- `--start-page` > `--end-page` → lỗi tiếng Việt, exit 2.
- Khoảng chọn không trúng document nào (vd. start vượt quá số document) →
  `TranslationError` tiếng Việt, exit 1, kèm tổng số document của sách.

## Thiết kế

- `extractor.select_page_range(blocks, start_page, end_page) -> list[Block]`:
  helper thuần, lấy thứ tự document từ `dict.fromkeys(b.doc_href)`, cắt lát
  1-based, trả block trong khoảng.
- `run_translation(..., start_page=None, end_page=None)`: lọc block sau khi
  extract; `pending`/`total`/detect-lang dùng danh sách đã lọc; dịch metadata
  chỉ khi danh sách lọc == toàn bộ block.
- CLI `translate`: thêm 2 option, validate start ≤ end, truyền xuống
  `run_translation`.
- README: bổ sung tài liệu 2 option, ghi rõ "trang" = document/chương.

## Không làm (YAGNI)

- Không hỗ trợ số trang PDF gốc (Calibre convert làm mất thông tin trang).
- Không gộp nhiều lần chạy partial thành một checkpoint lâu dài.
- Không thêm option tương tự cho `speak` (issue chỉ xin cho translate).
