# Giọng mẫu đóng gói

Thư mục này chứa các cặp file giọng tham chiếu cho VoxCPM, mỗi ngôn ngữ một cặp:

- `vi.wav` + `vi.txt` — giọng đọc tiếng Việt
- `en.wav` + `en.txt` — giọng đọc tiếng Anh
- `de.wav` + `de.txt` — giọng đọc tiếng Đức

File `.wav`: vài giây audio mẫu (mono). File `.txt`: transcript đúng của audio đó.
Giọng cố định giúp audiobook nhất quán — không có mẫu, VoxCPM sinh giọng
ngẫu nhiên mỗi đoạn.

Tạo/đổi giọng bằng `scripts/make_voices.py` trên máy đã cài `ditali[tts]`,
nghe thử, ưng thì commit file vào đây. Chưa có file thì `ditali speak` vẫn
chạy nhưng cảnh báo giọng có thể không ổn định.
