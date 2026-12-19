# BOKIN Karaoke Studio

Làm video karaoke nhạc vàng, bolero: chữ chạy từng tiếng theo giọng hát, hai hàng xen kẽ, chấm báo vào, nhạc dạo. Chạy
trên máy, không cần GPU, không cần mạng, không gọi dịch vụ trả phí.

Trạng thái: **K0–K3 xong về kỹ thuật** (xuất một bài bằng lệnh; màn biên tập bằng tai; nhập bản duyệt BOKIN, neo
theo đoạn, mẫu kênh, xem thử vùng cảnh báo, dựng thử trọn bài). **Chờ người nghe**: chưa bài nào được nghe duyệt. K4–K5
đang làm. Xem `docs/discovery.md` (K0) và mục "Đã kiểm" bên dưới.

## Màn biên tập (dùng hằng ngày)

```bash
.venv/bin/python -m bokin_karaoke mo --goc "D:\Karaoke"
```

Trình duyệt mở trang `http://127.0.0.1:8765/#t=...` (chỉ máy này mở được; mã sau `#t=` đổi mỗi lần chạy, đừng gửi cho
người khác). `--goc` là thư mục làm việc (ghi được nhiều thư mục sau `--goc`; không ghi thì là thư mục đang đứng); trang chỉ đọc, ghi trong các thư mục đó.

- **Tạo bài mới**: chọn thư mục, đặt vai cho từng tệp (Nhạc đệm, Lời, Mốc, Có giọng, Giọng, Nền, Logo), điền tên,
  bấm Tạo dự án. Có bản duyệt BOKIN thì bấm "Đọc bản duyệt" để app đề xuất vai (kiểm mã băm).
- **Nghe**: Space phát/dừng; 1, 2, 3 đổi nguồn Nhạc đệm / Giọng / Có giọng tại đúng chỗ đang nghe; tốc độ 0,5×, 0,75×,
  1×; ← → lùi/tới 2 giây; L lặp dòng đang chọn; P nghe tiếng đang chọn.
- **Đặt mốc bằng tai**: T bấm đầu tiếng kế tiếp (đuôi tiếng trước nếu chưa có); giữ H: nhấn là đầu, nhả là đuôi;
  [ và ] đặt đầu/đuôi tiếng đang chọn tại chỗ đang nghe; Alt+← → dời chỗ vào 10 ms (Shift: 50 ms). Kéo cạnh hoặc thân
  tiếng trên sóng. K khóa tiếng (kết quả tự động sau này không đè). "Đo trễ" đo độ trễ tay + loa (8 tiếng tích).
- **Sửa lời**: tách/gộp tiếng, chia/gộp dòng, sửa lời dòng (giữ mốc các tiếng không đổi).
- Mỗi thao tác lưu ngay (bản số mấy hiện trên thanh trên). Ctrl+Z / Ctrl+Y hoàn tác, làm lại, cả sau khi mở lại.
- **Neo theo đoạn**: chọn tiếng đầu câu bị lệch, nghe tới chỗ đúng, bấm A: tiếng đó và phần còn lại của đoạn dời theo
  (Shift+A: dời tới hết bài, dùng khi bản đệm chèn thêm dạo). Tiếng đã khóa không bị dời; chạm tiếng khác thì từ chối.
- **Cần nghe kiểm**: ba vùng đáng nghe nhất, bấm để nghe đúng chỗ, hoặc "Xem thử" để dựng đúng vùng đó (tiếng theo nguồn
  đang chọn: chọn Có giọng để nghe chữ chạy với giọng hát); danh sách đủ ở "Tất cả mục kiểm".
- **Hai trạng thái** (thẻ bên phải): *Kỹ thuật* là kết quả máy kiểm (lỗi chặn, mục cần nghe); *Người nghe* là lời duyệt
  của người đã nghe (ghi tên, bấm "Đã nghe, đạt" hoặc "Chưa đạt"). Sửa mốc sau khi duyệt thì thành "cần nghe lại";
  đổi mẫu, nền không làm mất lời duyệt. Bản xuất ghi cả hai trạng thái.
- **Mẫu** (thanh trên): mẫu chung và mẫu kênh (thư mục `mau/`); đổi mẫu không đổi mốc.
- **Xem thử 15 s** quanh chỗ đang nghe (cùng chữ, phông, bộ lọc như bản cuối); **Xuất…** chọn mẫu, bản hát mẫu.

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

3. Sửa (hoặc dùng màn biên tập), ví dụ chia một dòng quá dài:

   ```bash
   .venv/bin/python -m bokin_karaoke sua "Du an/Ten bai" '{"op": "split_line", "line_id": "L15", "before": "L15T09"}'
   ```

   Một câu và phần sau nó lệch cùng một khoảng (bản đệm chèn dạo): neo một lần, `--het-bai` để dời tới hết bài:

   ```bash
   .venv/bin/python -m bokin_karaoke neo-doan "Du an/Ten bai" L17T01 1:38.545 --het-bai
   ```

4. Xem thử 15 giây (cùng chữ, phông, bộ lọc như bản cuối):

   ```bash
   .venv/bin/python -m bokin_karaoke xem-thu "Du an/Ten bai" --tu 0:40 --den 0:55
   ```

   Ba vùng cảnh báo nặng nhất, tiếng là bản có giọng (để người nghe xem chữ chạy có theo giọng không):

   ```bash
   .venv/bin/python -m bokin_karaoke xem-thu "Du an/Ten bai" --canh-bao 3 --co-giong
   ```

   Nghe xong, ghi lời duyệt (hoặc bấm trên màn biên tập):

   ```bash
   .venv/bin/python -m bokin_karaoke duyet-nghe "Du an/Ten bai" --nguoi "Tên người nghe" --ghi-chu "đã nghe 3 vùng"
   ```

   Chưa đạt thì thêm `--chua-dat`.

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

## Mẫu kênh

Mỗi kênh một mẫu: dựa trên mẫu gốc (`moon-v1`, `tv-blue-v1`), đổi màu chữ, chữ thương hiệu góc trên, chữ lúc nhạc dạo.
Đặt trong thư mục `mau/` của dự án, hoặc `mau/` của thư mục chứa các dự án của kênh (mọi bài trong đó thấy mẫu này).

```bash
.venv/bin/python -m bokin_karaoke mau-kenh "Du an/mau" kenh-a --dua-tren tv-blue-v1 --ten "Kênh A" --chu-thuong-hieu "KÊNH A KARAOKE" --mau-da-hat "#FFC83C" --mau-chua-hat "#FFFFFF"
```

Lệnh không ghi đè mẫu đã có và vẽ luôn một ảnh xem mẫu (`xem-mau-kenh-a.png`). Xem một mẫu bất kỳ: `xem-mau tv-blue-v1
mau.png`. Dòng dài được thu nhỏ để không tràn khỏi vùng an toàn, ở mọi mẫu.

## Bài thật

Bản duyệt hiện có của bài thử thật chỉ có bản **có giọng**. Cần xuất **nhạc đệm không giọng** từ dự án phối nhạc
(cùng độ dài, cùng gốc thời gian, cùng đường cong âm lượng) rồi chạy bước 1 trên máy có tệp:

```bash
.venv/bin/python -m bokin_karaoke ban-duyet "<thư mục bản duyệt>"
```

lệnh này đọc bản kê (kiểm mã băm từng tệp) và đề xuất vai cho từng tệp: nhạc đệm, bản có giọng, giọng, phách, lời,
mốc thực (tệp mốc từng chữ nếu bản duyệt có). Sau đó `tao ... --ban-duyet "<thư mục bản duyệt>" --dem <nhạc đệm vừa
xuất>` (lời và mốc lấy từ bản duyệt nếu có; ghi `--loi`, `--moc` để dùng tệp khác). Bản duyệt là chỉ đọc: app không
tạo dự án trong đó (màn biên tập lưu dự án vào `karaoke/` của thư mục làm việc). Bản duyệt chỉ có bản có giọng thì app
dừng ở bước xuất và nói thiếu nhạc đệm.

## Bài thử tổng hợp

```bash
.venv/bin/python -m bokin_karaoke bai-thu /tmp/bai-thu
```

Tạo một bài **tự làm** dài 5:12 có đáp án từng tiếng, mốc kiểu Suno có lỗi cố ý, nhạc đệm có chèn dạo 4 giây, giọng
khác lần hát, hai bản mix có dấu nhận diện khác nhau. Chỉ để thử đường dựng; **không** phải bằng chứng căn giọng tốt.

Dựng thử trọn bài (K3), ghi biên bản lỗi và thời gian vào `bien-ban.md`, `bien-ban.json`:

```bash
.venv/bin/python -m bokin_karaoke dung-thu /tmp/dung-thu
```

A: bản duyệt có lời và mốc thực, mẫu kênh, xem thử 3 vùng cảnh báo có giọng, xuất có hát mẫu, chấm với đáp án.
B: bài thứ hai, bản đệm chèn dạo, mix cũ: chấm trước và sau một lần neo đoạn; hát mẫu phải bị từ chối. C: bộ mẫu Bến đò
trăng và `check_video.py`. D: bản duyệt chỉ có bản có giọng: phải dừng, nói thiếu nhạc đệm.

## Đã kiểm

```bash
.venv/bin/python -m pytest -q
```

`tests/test_core.py` (không cần FFmpeg), `tests/test_export.py` (cần FFmpeg, ~3 phút), `tests/test_editor.py` (máy
chủ của màn biên tập: mã phiên, chặn trang lạ, thư mục ngoài; tạo, sửa, xung đột, hoàn tác; và trang thật trong
Chromium: bấm T theo nhạc, kéo trên sóng, Alt+←, Ctrl+Z, khóa, mở lại, chọn mẫu, duyệt nghe, neo đoạn; cần Node và
Playwright), `tests/test_k3.py` (bản duyệt: vai, lời, mốc, sửa tệp bị phát hiện, không ghi vào bản duyệt; neo đoạn;
hai trạng thái; xem thử có giọng; mẫu kênh; dòng dài không tràn; dựng thử C, D). Gồm bộ mẫu Bến đò trăng (13 bài thử của
bộ mẫu, ASS giống từng byte, `check_video.py` PASS) và các ca T01–T14 làm được trên máy:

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

T11 phần "seek, 0,75×": đổi nguồn giữ vị trí, 0,75× đo được 0,75 (thử bằng tay trong Chromium). T06 phần "nút nghe
đúng đoạn": mỗi mục kiểm có tiếng và giờ, bấm là nghe đúng chỗ (`test_t06_issues_carry_where_to_listen`).

## Giấy phép

Mã của app viết riêng cho BOKIN. Phông Noto: SIL Open Font License 1.1 (`fonts/NOTICE_Noto.txt`). FFmpeg dùng như
chương trình riêng (bản trên máy là GPL vì có libx264). Không kèm mô hình AI nào; mô hình chỉ được thêm sau khi xác
minh giấy phép thương mại (không dùng trọng số CC BY-NC).
