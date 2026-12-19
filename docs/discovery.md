# K0 · Đo hiện trạng (19/12/2026)

Bản này nằm trong repo công khai nên **không** ghi đường dẫn máy của chủ, mã bài Suno, tên repo riêng hay nội dung bản
kê nội bộ. Phần chi tiết đó đã báo riêng cho chủ trong phiên làm việc.

## Máy đã chạy (máy phiên làm việc trên cloud, không phải máy đích của chủ)

| Mục | Giá trị |
|---|---|
| Hệ điều hành | Linux 6.18 (Ubuntu), 4 CPU, 15 GB RAM, **không GPU** |
| Python của app | 3.12.3, môi trường riêng `.venv` (không đụng Python của dự án phối nhạc) |
| Thư viện | numpy 2.5.5, fastapi 0.118.3, uvicorn 0.58.0, pillow 13.0.0, fonttools 4.69.1, pytest 9.2.0 |
| FFmpeg | 6.1.1 (Ubuntu), có bộ lọc `ass` (libass 0.17.1), libx264, aac, soxr, bản GPL |
| Phông | Noto Sans Bold/Regular, Noto Serif Italic (OFL 1.1, kèm `fonts/NOTICE_Noto.txt`) |
| Mạng | Không vào được huggingface.co và nơi tải trọng số Whisper: chưa thử được M2, M3 (K4) |

Lệnh kiểm máy: `python -m bokin_karaoke kiem-may`.

## Bộ mẫu (Bến đò trăng)

- `SHA256SUMS.txt`: mọi tệp khớp.
- `python -m unittest discover -s tests -v`: 13/13 đạt.
- `python karaoke_demo.py --ass-only` và dựng MP4: ASS giống hệt `reference/lyrics.ass` từng byte.
- `python check_video.py`: PASS. Số điểm vàng từng khung lệch tối đa 84 px (~2,5%) so với `reference/check_video.json`,
  do máy này dùng libass 0.17.1, bản mẫu dựng trên FFmpeg 7.1 / libass 0.17.3.
- `python score_timing.py example/demo.json example/shift_200ms.json`: 24/24, trung vị +200 ms (đúng như README).
- Phát hiện: ba chấm báo vào của bộ mẫu là ký tự `●`, **Noto Sans không có ký tự này**; bộ mẫu hiện được là nhờ phông
  của hệ thống. App vẽ chấm bằng hình tròn vector của ASS (không cần phông, máy nào cũng như nhau), và chặn xuất nếu
  libass báo thiếu chữ.

## App làm lại bộ mẫu

- `compile_ass` của app (mẫu `moon-v1`, chấm báo dạng ký tự) ra **đúng từng byte** `reference/lyrics.ass`.
- `python -m bokin_karaoke tu-du-an <thư mục> tests/fixtures/starter/example/demo.json` rồi `xuat <thư mục> --nhap`:
  MP4 đạt `check_video.py` của bộ mẫu (PASS), 12 giây trên máy 4 CPU.

## Dữ liệu thật

| Cần | Tìm thấy | Ghi chú |
|---|---|---|
| Bài thử thật được chỉ định (bản 2) | Có bản kê bản duyệt | Bản duyệt chỉ có **bản có giọng AI** (WAV 24-bit 44,1 kHz, ~4:51) và MP3. **Không có nhạc đệm không giọng, không stems.** |
| Nhạc đệm không giọng | Không | Phải xuất từ dự án phối nhạc (dàn nhạc và giọng được dựng riêng trước khi trộn): việc của dự án phối nhạc, app không sửa dự án đó. |
| Mốc từng chữ của Suno, phân tích phách | Chỉ trên máy Windows của chủ | Có lời bài hát nên không đưa vào repo. |
| Tệp âm thanh | Chỉ trên máy Windows của chủ | Máy phiên làm việc không truy cập được. |

Kết luận: **chưa dựng được video karaoke thật của bài thử** trong phiên này. Mọi bước đã có lệnh chạy trên máy chủ
(xem README, mục "Bài thật").

## Dữ liệu thử thay thế

`python -m bokin_karaoke bai-thu <thư mục>` tạo một bài **tổng hợp** dài 5:12 (lời tự viết, nhạc và "giọng" là âm tổng
hợp, có đáp án từng tiếng) và mốc kiểu Suno có lỗi cố ý (gộp chữ, thêm "ơi", thiếu chữ, mất dấu, đuôi ngân bị cắt
sớm). Dùng để thử đường dựng, không dùng để kết luận chất lượng căn giọng.
