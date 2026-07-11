# ditali

Dịch ebook (EPUB, PDF, MOBI/AZW3) từ tiếng Anh hoặc tiếng Đức sang tiếng Việt,
giữ nguyên định dạng, chạy hoàn toàn local bằng [Ollama](https://ollama.com).

## Cài đặt

Yêu cầu: Python ≥ 3.11, [uv](https://docs.astral.sh/uv/), Ollama đang chạy.
Calibre chỉ cần khi dịch PDF/MOBI/AZW3.

```bash
uv tool install .          # từ thư mục repo
ollama pull gemma3:12b     # hoặc bản Gemma mới hơn / size khác
ditali check               # kiểm tra môi trường
```

Chọn size model theo RAM: máy 16GB → `gemma3:12b`; 32GB trở lên → `gemma3:27b`
(dịch tốt hơn rõ rệt, nhất là tiếng Đức). Đổi model mặc định trong
`~/.config/ditali/config.toml`:

```toml
model = "gemma3:27b"
ollama_host = "http://localhost:11434"
```

## Dùng

```bash
ditali translate sach.epub              # → sach.vi.epub
ditali translate sach.pdf -o ~/Books/   # convert bằng Calibre rồi dịch
ditali translate sach.epub --from de    # ép nguồn tiếng Đức
ditali translate sach.epub --fresh      # bỏ checkpoint, dịch lại từ đầu
```

Dịch local chậm (một cuốn sách có thể mất vài giờ). Cứ Ctrl+C thoải mái —
tiến độ lưu tự động, chạy lại lệnh là tiếp tục chỗ cũ.

## Phát triển

```bash
uv sync
uv run pytest
```
