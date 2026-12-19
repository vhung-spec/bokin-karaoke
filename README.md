# BOKIN Karaoke Studio

Làm video karaoke nhạc vàng, bolero: chữ chạy từng tiếng theo giọng hát, hai hàng xen kẽ, chấm báo vào, nhạc dạo. Chạy
trên máy, không cần GPU, không cần mạng, không gọi dịch vụ trả phí.

Trạng thái: **K0, K1 xong** (xuất một bài bằng lệnh). K2 (màn biên tập bằng tai), K3–K5 đang làm. Xem
`docs/discovery.md` (K0) và mục "Đã kiểm" bên dưới.

## Cài đặt (một lần)

Cần Python 3.11 hoặc 3.12 và FFmpeg có bộ lọc `ass` (libass), libx264, AAC. Dùng môi trường Python **riêng**, không
dùng chung môi trường của dự án phối nhạc.

```bash
python -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

Trên Windows: `.venv\Scripts\pip install -r requirements.txt`. FFmpeg đặt ở PATH, hoặc chỉ đường bằng biến
`BOKIN_FFMPEG` và `BOKIN_FFPROBE`.

```bash
.venv/bin/python -m bokin_karaoke kiem-may
```

## Làm một bài bằng lệnh

1. Tạo dự án từ nhạc đệm, lời và mốc có sẵn (mốc từng chữ của Suno, LRC, hoặc dự án khác):

   ```bash
   .venv/bin/python -m bokin_karaoke tao "Du an/Ten bai" --ten "Tên bài" --dem nhac-dem.wav --loi loi.txt --moc suno-words.json --co-giong ban-co-giong.wav --nen nen.mp4 --phach timeline.json --tong "La thứ"
   ```

   - `--dem`: nhạc đệm **không giọng** đã xuất (gốc thời gian của cả dự án là mẫu đầu tiên của tệp này).
   - `--loi`: lời đã duyệt, UTF-8. Nhãn đoạn trên dòng riêng (`[Điệp khúc]`), lặp lại bằng `[Lặp lại: Điệp khúc]`.
     Lời không bao giờ bị đổi theo nguồn mốc.
   - `--moc`: mốc của **cùng lần hát**. Mốc của lần hát khác thêm `--goi-y` (chỉ là gợi ý).
   - Bản đệm đã chèn thêm dạo hoặc cắt so với nguồn mốc: `--chen 1:34.545+4000` (chèn 4 giây tại 1:34.545 của nguồn),
     `--chen 2:10-2500` (cắt 2,5 giây). Lệch đều cả bài: `--lech-ms 120`. Neo từng điểm: `--neo 1:02.40=1:04.40`.
   - `--co-giong`, `--giong`: tự kiểm đồng bộ với nhạc đệm (khác phiên bản, khác lần hát thì cảnh báo, không tự dịch).

2. Kiểm: `.venv/bin/python -m bokin_karaoke kiem "Du an/Ten bai" --chinh-thuc`. Ba vùng đáng nghe nhất ở đầu kết quả.

3. Sửa (màn biên tập sẽ làm thay ở K2), ví dụ chia một dòng quá dài:

   ```bash
   .venv/bin/python -m bokin_karaoke sua "Du an/Ten bai" '{"op": "split_line", "line_id": "L15", "before": "L15T09"}'
   ```

4. Xem thử 15 giây (cùng chữ, phông, bộ lọc như bản cuối):

   ```bash
   .venv/bin/python -m bokin_karaoke xem-thu "Du an/Ten bai" --tu 0:40 --den 0:55
   ```

5. Xuất. Mỗi lần xuất một thư mục mới trong `xuat/`, không ghi đè; dựng trong thư mục tạm rồi mới đổi tên:

   ```bash
   .venv/bin/python -m bokin_karaoke xuat "Du an/Ten bai" --hat-mau
   ```

   Ra: `karaoke.mp4` (chỉ tiếng nhạc đệm), `hat_mau.mp4` (cùng hình, tiếng là bản có giọng đã duyệt, chỉ khi có
   `--hat-mau` và bản có giọng khớp nhạc đệm), `lyrics.ass`, `lyrics.lrc`, `project.json` (bản chụp), `qc.json`,
   `render_manifest.json` (mã băm nguồn, lệnh FFmpeg, phiên bản, thời gian từng bước). Video 1920×1080, 30 fps, H.264
   yuv420p, AAC-LC 48 kHz stereo 256 kbps, faststart. Mỗi bản được kiểm lại: luồng, số khung, giải mã toàn bộ, tiếng
   khớp tệp nguồn từng mẫu (lệch ≤ 5 ms).

Thay nền hoặc logo trên bài đã duyệt: `gan "Du an/Ten bai" background nen-moi.mp4` rồi `xuat` (mốc, ID, nhạc đệm giữ
nguyên).

## Bài thật

Bản duyệt hiện có của bài thử thật chỉ có bản **có giọng**. Cần xuất **nhạc đệm không giọng** từ dự án phối nhạc
(cùng độ dài, cùng gốc thời gian, cùng đường cong âm lượng) rồi chạy bước 1 trên máy có tệp:

```bash
.venv/bin/python -m bokin_karaoke ban-duyet "<thư mục bản duyệt>"
```

lệnh này đọc bản kê (kiểm mã băm từng tệp) và đề xuất vai cho từng tệp; sau đó `tao ... --ban-duyet "<thư mục bản
duyệt>" --dem <nhạc đệm vừa xuất> --loi loi.txt --moc suno-words.json`.

## Bài thử tổng hợp

```bash
.venv/bin/python -m bokin_karaoke bai-thu /tmp/bai-thu
```

Tạo một bài **tự làm** dài 5:12 có đáp án từng tiếng, mốc kiểu Suno có lỗi cố ý, nhạc đệm có chèn dạo 4 giây, giọng
khác lần hát, hai bản mix có dấu nhận diện khác nhau. Chỉ để thử đường dựng; **không** phải bằng chứng căn giọng tốt.

## Đã kiểm

```bash
.venv/bin/python -m pytest -q
```

`tests/test_core.py` (không cần FFmpeg) và `tests/test_export.py` (cần FFmpeg, ~3 phút). Gồm bộ mẫu Bến đò trăng (13
bài thử của bộ mẫu, ASS giống từng byte, `check_video.py` PASS) và các ca T01–T14 làm được trên máy:

| Ca | Bài kiểm |
|---|---|
| T01 NFC/NFD | `test_t01_*` |
| T02 điệp khúc lặp | `test_t02_*` |
| T03 vào sớm, nghỉ 460 ms, ngân 3,3 s | `test_t03_*` |
| T04 chèn dạo 4 s | `test_t04_*` (chỉ dịch câu sau, nhập lại không dịch hai lần) |
| T05 khác lần hát | `test_t05_*` (cảnh báo, không tự dịch) |
| T06 thêm tiếng, gộp, thiếu | `test_t06_*` |
| T07 dòng dài, chữ khó, lệnh ASS | `test_t07_*` |
| T08 kết quả AI sau khi khóa | `test_t08_*` |
| T09 dấu nhận diện đệm/mix/nền | `test_t09_*` (kiểm trên tệp đã mã hóa) |
| T10 nền 8 s, bài dài | `test_t09_t10_*`, bài 5:12 dựng tay (xem báo cáo K1) |
| T11 xem thử cùng PTS | `test_t11_*` |
| T12 đường dẫn tiếng Việt, không ghi đè, tắt giữa chừng | `test_t12_*` |
| T13 không mạng, không GPU | `test_t13_*` |
| T14 thay nền, logo | `test_t14_*` |

T11 phần "seek, 0,75×" và T06 phần "nút nghe đúng đoạn" thuộc màn biên tập (K2).

## Giấy phép

Mã của app viết riêng cho BOKIN. Phông Noto: SIL Open Font License 1.1 (`fonts/NOTICE_Noto.txt`). FFmpeg dùng như
chương trình riêng (bản trên máy là GPL vì có libx264). Không kèm mô hình AI nào; mô hình chỉ được thêm sau khi xác
minh giấy phép thương mại (không dùng trọng số CC BY-NC).
