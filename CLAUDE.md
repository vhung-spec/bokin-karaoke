# BOKIN Karaoke Studio: ghi chú cho mỗi phiên làm việc

Đọc trước: `README.md`, `docs/discovery.md`. Kế hoạch của chủ (K0–K5, T01–T14) là tài liệu nội bộ, không có trong repo.

## Quy tắc
- Trả lời chủ dự án bằng **tiếng Việt**, đơn giản, từng bước. Mã và chú thích trong mã bằng tiếng Anh.
- Repo này **công khai**: không commit tài liệu nội bộ, đường dẫn máy của chủ, mã bài Suno, lời bài thật, tệp âm
  thanh thật, nội dung repo riêng tư khác, khóa, token, email.
- Không đổi dự án phối nhạc, bản thu, môi trường Python của nó. App có `.venv` riêng (Python 3.11/3.12).
- Không tự mua dịch vụ, tải dữ liệu riêng lên mạng, đăng video. Chỉ dùng mô hình đã xác minh giấy phép thương mại.
- Không tạo pull request nếu chủ không yêu cầu.
- Báo kết quả máy đo tách riêng khỏi phần cần người nghe. Bài thử tổng hợp không phải bằng chứng căn giọng tốt.

## Mã
- `bokin_karaoke/core/`: `text.py` (NFC, tách tiếng, nhãn đoạn, chặn ký tự ASS), `model.py` (dự án JSON schema 2, ID
  ổn định, ghi nguyên tử), `layout.py` (hai hàng, đọc trước, dọn, thu nhỏ dòng dài, chấm báo vào từ phách), `ass.py`
  (`\k`/`\kf`, làm tròn tuyệt đối; giống từng byte bộ mẫu khi `countin.glyph`), `validate.py`, `clock.py` (lệch,
  neo, chèn/cắt), `seqalign.py`, `edit.py` (thao tác sửa; khóa; `apply_proposal` chỉ nhận khi mốc chưa đổi), `store.py`
  (lịch sử, hoàn tác, xung đột theo revision), `score.py` (như `score_timing.py` của bộ mẫu).
- `bokin_karaoke/importers/`: `timing.py` (Suno words, LRC, dự án; `fill_gaps` chia đều tiếng gộp/thiếu, đánh dấu
  "mốc tạm"), `assets.py` (mã băm, vai, `check_sync`), `bokin_release.py` (bản duyệt BOKIN), `create.py`.
- `bokin_karaoke/media/`: `probe.py` (ffprobe, giải mã), `sync.py` (tương quan chéo trên các cửa sổ 8 s có tiếng).
- `bokin_karaoke/render/`: `video.py` (FFmpeg, đo chữ đã vẽ trên nền magenta, kiểm MP4), `package.py` (xuất trong thư
  mục tạm rồi đổi tên, không ghi đè; xem thử).
- `bokin_karaoke/api/server.py`: máy chủ màn biên tập (FastAPI, chỉ 127.0.0.1; mã phiên trong `/#t=`, header
  `X-Bokin-Token`, GET media được `?t=`; kiểm Host, Origin; POST phải JSON; CSP chặt; chỉ trong thư mục `--goc`, khóa
  dự án dạng `"<số thứ tự gốc>/<đường dẫn tương đối>"`; một việc dựng một lúc). `bokin_karaoke/web/`: trang (chữ của
  người dùng chỉ vào DOM bằng `textContent`, không `innerHTML`; sửa gửi tuần tự theo revision, 409 thì tải lại).
- `bokin_karaoke/testing/synth.py`: bài thử tổng hợp có đáp án (lời tự viết).
- `templates/`: `moon-v1` (như bộ mẫu), `tv-blue-v1`.
- `tests/fixtures/starter/`: bộ mẫu của chủ (bản sao, kiểm thử độc lập; không sửa).

## Kiểm tra
- `.venv/bin/python -m pytest -q` (cần FFmpeg có libass, libx264, aac; bài trang cần Node + Playwright,
  `NODE_PATH=$(npm root -g)` nếu Playwright cài toàn cục).
- Chấm màu bộ mẫu: `python tests/fixtures/starter/check_video.py <karaoke.mp4>` (chỉ cho đúng Bến đò trăng, mẫu moon-v1).
- Máy phiên làm việc: Linux 4 CPU, không GPU, không vào được huggingface.co.

## Nhánh
- Phát triển trên nhánh được giao cho phiên; chưa có `main`.
