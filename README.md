# BOKIN Karaoke Studio

Làm video karaoke nhạc vàng, bolero: chữ chạy từng tiếng theo giọng hát, hai hàng xen kẽ, chấm báo vào, nhạc dạo. Chạy
trên máy, không cần GPU, không cần mạng, không gọi dịch vụ trả phí.

Trạng thái: **K0–K3 xong về kỹ thuật** (xuất một bài bằng lệnh; màn biên tập bằng tai; nhập bản duyệt BOKIN, neo
theo đoạn, mẫu kênh, xem thử vùng cảnh báo, dựng thử trọn bài). **K4** (đo căn tự động): công cụ đo và đề xuất xong, đã
đo trên bài thử tổng hợp; chưa đo trên giọng hát thật. **K5** (dựng hàng loạt, đóng gói, bàn giao): xong, thử trên
bài tổng hợp. **K6** (đối soát bài thật đầu tiên, 0.5.3): nguyên nhân 28 ranh giới dời sớm đã tìm ra và sửa ở bước
nhập; lệnh `doi-soat`; xem `docs/can-tu-dong.md` mục K6. Một bài thật đã được nghe duyệt; các ranh giới lệch nhiều
chờ người nghe. **K7** (0.6.0): duyệt theo câu (Đúng / Chữ chạy sớm / Chữ chạy muộn / Chưa rõ; nhích cả câu 20, 50
ms; giữ bản cũ; sửa câu nào chỉ câu đó phải nghe lại), dò phách của nhạc đệm cho chấm báo vào (máy dò thì phải nghe
kiểm; thiếu thì gõ tay 3 phách), ba cổng giao theo bảng quyền `quyen.csv`, thời gian từng công đoạn (`cong_doan.csv`).
**K8** (0.6.1, phần làm trước khi có bài): đợt đo 3 bài thử + ít nhất 5 bài giữ riêng (lệnh `bo-thu`), chưa đo trên bài
thật; 0.6.2: `bo-thu san-sang` (chỉ đọc) trả lời bộ bài đã đủ điều kiện thử trên máy đo chưa, theo từng mã bài. **K9**
(0.7.0): chữ nền trong suốt (MOV) và phụ đề SRT cho Premiere, DaVinci; màu song ca nam / nữ / cùng hát; 0.7.1: bấm Dừng trên
Windows thì tắt hẳn FFmpeg và xóa thư mục tạm. Xem
`docs/discovery.md` (K0) và mục "Đã kiểm" bên dưới.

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
- **Song ca**: bấm nhãn đầu dòng để đổi vai (đơn ca → NAM → NỮ → CÙNG), hoặc các nút "Ai hát dòng này" (tích "cả đoạn"
  để đặt cho cả đoạn). Đổi vai chỉ đổi màu chữ: mốc và lời duyệt nghe giữ nguyên. Xem mục "Song ca".
- Mỗi thao tác lưu ngay (bản số mấy hiện trên thanh trên). Ctrl+Z / Ctrl+Y hoàn tác, làm lại, cả sau khi mở lại.
- **Neo theo đoạn**: chọn tiếng đầu câu bị lệch, nghe tới chỗ đúng, bấm A: tiếng đó và phần còn lại của đoạn dời theo
  (Shift+A: dời tới hết bài, dùng khi bản đệm chèn thêm dạo). Tiếng đã khóa không bị dời; chạm tiếng khác thì từ chối.
- **Cần nghe kiểm**: ba vùng đáng nghe nhất, bấm để nghe đúng chỗ, hoặc "Xem thử" để dựng đúng vùng đó (tiếng theo nguồn
  đang chọn: chọn Có giọng để nghe chữ chạy với giọng hát); danh sách đủ ở "Tất cả mục kiểm".
- **Hai trạng thái** (thẻ bên phải): *Kỹ thuật* là kết quả máy kiểm (lỗi chặn, mục cần nghe); *Người nghe* là lời duyệt
  của người đã nghe (ghi tên, bấm "Đã nghe, đạt" hoặc "Chưa đạt"). Sửa mốc sau khi duyệt thì chỉ các câu bị sửa "cần
  nghe lại", các câu khác giữ duyệt; đổi nhạc đệm thì nghe lại cả bài; đổi mẫu, nền không làm mất lời duyệt. Bản xuất
  ghi cả hai trạng thái. Dưới hai trạng thái là **ba cổng** (mục K7 bên dưới).
- **Duyệt theo câu** (thẻ "Duyệt theo câu", K7): app đưa lần lượt các câu cần nghe. G nghe câu (từ 1,8 s trước tới 0,9
  s sau câu, bằng bản có giọng), rồi chọn một trong bốn: D **Đúng** (sang câu sau), S **Chữ chạy sớm**, M **Chữ chạy
  muộn**, R **Chưa rõ**. Chữ sớm thì bấm +20 hoặc +50 ms (phím `.`, Shift+`.`), chữ muộn thì −20, −50 ms (`,`): cả câu
  dời rồi tự nghe lại. Câu máy đã đề xuất có "Mốc hiện tại / Bản cũ" để so, và "Giữ bản cũ" để về mốc trước đề xuất.
  Câu cần chấm báo vào mà chưa có phách: trong lúc nghe bấm C đúng 3 phách trước chỗ vào hát. J sang câu cần nghe sau.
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
     Lời không bao giờ bị đổi theo nguồn mốc. Bài song ca: ghi vai ngay trong lời (mục "Song ca").
   - `--moc`: mốc của **cùng lần hát**. Mốc của lần hát khác thêm `--goi-y` (chỉ là gợi ý).
   - Bản đệm đã chèn thêm dạo hoặc cắt so với nguồn mốc: `--chen 1:34.545+4000` (chèn 4 giây tại 1:34.545 của nguồn),
     `--chen 2:10-2500` (cắt 2,5 giây). Lệch đều cả bài: `--lech-ms 120`. Neo từng điểm: `--neo 1:02.40=1:04.40`.
   - `--co-giong`, `--giong`: tự kiểm đồng bộ với nhạc đệm (khác phiên bản, khác lần hát thì cảnh báo, không tự dịch).
   - Có `--co-giong` mà chưa có `--giong`: app thử lấy giọng = bản có giọng trừ nhạc đệm, ghi `giong-tach.flac` trong
     dự án. Chỉ làm khi bản có giọng **đúng là** nhạc đệm cộng giọng (cùng tần số mẫu, cùng độ dài, chỗ chỉ có nhạc trừ
     ra im hẳn, nhạc không bị nén hay dời): bản đã master, lệch mẫu, nhạc bị nén khi có giọng thì báo lý do, không ghi gì.
     Không muốn tách: `--khong-tach-giong`. Có giọng tách thì nghe căn và căn tự động (`duoi`) dùng được.
   - `--loi-suno loi-doi-chu.txt`: khi Suno hát theo **lời đã đổi chữ** (Lời Đồng Âm: "Tr iều u" thay cho "Chiều"),
     mốc Suno đi theo lời đó chứ không theo lời hiện. App ghép mốc về từng tiếng của `--loi`: các mảnh đọc giống tiếng
     gốc (k/c, tr/ch, s/x, d/gi/r/v, ph/f, ngh/ng, gh/g, y/i, không so dấu thanh) cộng các chữ kéo dài (chữ cuối lặp lại,
     không dấu: "mưa a", "thuyềnn") là một tiếng; thời gian từ chữ đầu tới hết chữ kéo dài. Một chữ Suno chứa đuôi tiếng
     này và đầu tiếng sau ("a suống") được chia theo số chữ cái; chữ đó dài hơn 150 ms thì tiếng sau ghi "mốc tạm" để nghe.
     Tiếng không đọc ra từ lời đổi chữ vẫn nhận mốc của các mảnh hát thay nó và ghi "khác chữ"; lời hiện không bao giờ
     bị đổi. Đưa nhầm lời đổi chữ vào `--loi` thì app cảnh báo. `nhap-moc` cũng nhận `--loi-suno`.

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
   `lyrics.srt` (phụ đề từng câu), `render_manifest.json` (mã băm nguồn, lệnh FFmpeg, phiên bản, thời gian từng bước). Video 1920×1080, 30 fps, H.264
   yuv420p, AAC-LC 48 kHz stereo 256 kbps, faststart. Mỗi bản được kiểm lại: luồng, số khung, giải mã toàn bộ, tiếng
   khớp tệp nguồn từng mẫu (lệch ≤ 5 ms).

Thay nền hoặc logo trên bài đã duyệt: `gan "Du an/Ten bai" background nen-moi.mp4` rồi `xuat` (mốc, ID, nhạc đệm giữ
nguyên).

## Ghép chữ trong Premiere, DaVinci (K9)

Thêm `--mov-trong-suot` (hoặc tích ô "Cả bản chữ nền trong suốt" khi xuất trên trang; lô: `lo them ... --mov-trong-suot`):

```bash
.venv/bin/python -m bokin_karaoke xuat "Du an/Ten bai" --mov-trong-suot
```

- `chu_trong_suot.mov`: đúng chữ, chấm báo vào, chữ thương hiệu, logo của `karaoke.mp4`, **không có nền, không có tiếng**;
  QuickTime ProRes 4444, 1920×1080, 30 fps, dài đúng bằng nhạc đệm.
- Cách ghép: đặt nền ở đường hình dưới, `chu_trong_suot.mov` ở đường hình trên, nhạc đệm ở đường tiếng; **cả ba bắt đầu
  cùng một chỗ**. Không cắt đầu tệp chữ, không đổi tốc độ. Dự án dựng nên để 30 fps.
- Tệp dùng alpha kiểu *Straight*. Viền chữ có quầng tối hoặc sáng lạ thì phần mềm đang hiểu nhầm kiểu alpha. DaVinci: bấm
  phải vào tệp ở Media Pool → Clip Attributes → Alpha Mode → Straight. Premiere: bấm phải vào tệp → Modify → Interpret
  Footage → phần Alpha, chọn Straight.
- Tệp lớn: khoảng 1,5 GB cho bài 5 phút (bài dày chữ tới 2,5 GB), dựng thêm vài phút. App báo và dừng trước khi dựng nếu
  ổ đĩa còn dưới mức an toàn (khoảng 2,7 GB cho 5 phút).
- App kiểm lại tệp: đúng số khung, giải mã trọn, và so chữ với `karaoke.mp4` ở năm chỗ đang chạy chữ (khác màu hoặc lệch
  khung thì không nhận). **Chưa mở thử trong Premiere, DaVinci thật**: lần đầu dùng nên ghép thử một đoạn ngắn. Bộ mã hóa ProRes là
  của FFmpeg, không phải bản của Apple.
- `lyrics.srt` luôn có trong gói xuất: mỗi câu một phụ đề, từ tiếng đầu tới tiếng cuối (dùng cho phụ đề YouTube hoặc
  phần mềm dựng). SRT không có chữ chạy từng tiếng và không có màu.

## Song ca (K9)

Mỗi dòng có một vai: đơn ca (như trước), nam, nữ, cùng hát, bè. Mỗi vai một màu chữ; chấm báo vào theo màu của dòng.

Cách 1, ghi trong lời (dấu vai không thành tiếng hát, giữ tới dấu vai hoặc nhãn đoạn kế tiếp):

```
[Phiên khúc]
Nam: Câu của giọng nam
Nữ: Câu của giọng nữ
[Điệp khúc - Song ca]
Câu hai người cùng hát
```

Nhận: `Nam:`, `Nữ:`, `Cùng hát:`, `(Nam)`, `(Nữ)` ở đầu dòng; `[Nam]`, `[Nữ]`, `[Song ca]`, `[Điệp khúc - Nữ]` ở dòng riêng.

Cách 2, đặt trên trang (nhãn đầu dòng), hoặc bằng lệnh:

```bash
.venv/bin/python -m bokin_karaoke vai "Du an/Ten bai" --nam L01-L04,L09 --nu L05-L08 --cung L10-L14
```

Không ghi gì sau tên dự án thì lệnh liệt kê vai của từng dòng. Bài đã duyệt nghe đặt vai xong vẫn giữ lời duyệt.

Màu có sẵn trong hai mẫu gốc (nam xanh, nữ hồng, cùng hát vàng). Mẫu kênh đổi được: `mau-kenh ... --mau-nam "#4DB8FF"
--mau-nu "#FF77B0" --mau-cung "#FFD957"`; xem trước: `xem-mau moon-v1 mau.png --song-ca`. Hai vai gần cùng màu thì `kiem` cảnh báo.
Giới hạn: hai người hát hai câu **khác lời cùng lúc** chưa làm được (chữ chạy theo một hàng tiếng).

## Mẫu kênh

Mỗi kênh một mẫu: dựa trên mẫu gốc (`moon-v1`, `tv-blue-v1`), đổi màu chữ, chữ thương hiệu góc trên, chữ lúc nhạc dạo.
Đặt trong thư mục `mau/` của dự án, hoặc `mau/` của thư mục chứa các dự án của kênh (mọi bài trong đó thấy mẫu này).

```bash
.venv/bin/python -m bokin_karaoke mau-kenh "Du an/mau" kenh-a --dua-tren tv-blue-v1 --ten "Kênh A" --chu-thuong-hieu "KÊNH A KARAOKE" --mau-da-hat "#FFC83C" --mau-chua-hat "#FFFFFF"
```

Lệnh không ghi đè mẫu đã có và vẽ luôn một ảnh xem mẫu (`xem-mau-kenh-a.png`). Xem một mẫu bất kỳ: `xem-mau tv-blue-v1
mau.png`. Dòng dài được thu nhỏ để không tràn khỏi vùng an toàn, ở mọi mẫu.

## Căn tự động (K4, chỉ đề xuất)

App **không kèm mô hình nào** và không bật mô hình nào sẵn. Máy chỉ **đề xuất**: đề xuất ghi vào `de-xuat/` của dự án;
nhận thì mỗi tiếng được nhận vẫn mang lý do "nghe kiểm", và chỉ tiếng chưa khóa, chưa bị sửa từ lúc gửi căn mới được
nhận (Ctrl+Z hoàn tác cả lần nhận). Kết quả đo và quyết định giữ, bỏ từng cách: `docs/can-tu-dong.md`.

- **Đuôi theo giọng** (`duoi`, không mô hình, không mạng, dưới 1 giây): đo năng lượng của bản giọng (hoặc bản có
  giọng) để đề xuất đuôi tiếng, nhất là nốt ngân mà mốc nhập cắt sớm. Trên màn biên tập: thẻ "Cần nghe kiểm", chọn
  cách, phạm vi (vùng cảnh báo / tiếng thiếu mốc / tất cả), bấm "Căn". Hoặc bằng lệnh:

  ```bash
  .venv/bin/python -m bokin_karaoke can-tu-dong "Du an/Ten bai" --cach duoi --pham-vi canh-bao
  ```

  Xem tệp trong `de-xuat/`, rồi nhận: `nhan-de-xuat "Du an/Ten bai" "Du an/Ten bai/de-xuat/<tệp>.json"` (hoặc thêm
  `--ap-dung` ở lệnh trên).
- **Mô hình** (tùy chọn, cài riêng, chạy trong tiến trình riêng có giới hạn RAM, mặc định 5000 MB, tắt mô hình trước
  khi dựng video): `whisper-base`, `whisper-small` (stable-ts, MIT), `dragonswing-vi` (wav2vec2 CTC tiếng Việt,
  Apache-2.0). Mỗi câu gửi một cửa sổ 10–25 s có ngữ cảnh; câu chưa biết chỗ thì không đoán, trả "thiếu" kèm lý do.
  Máy và mốc cũ lệch quá 150 ms thì ghi lý do để nghe, không bao giờ lấy trung bình. Cấm trọng số CC BY-NC
  (`nguyenvulebinh/lyric-alignment`, `nguyenvulebinh/wav2vec2-base-vi-vlsp2020`).

  Cài một lần, môi trường Python **thứ hai** (`.venv-ai`, ~6 GB, không đụng `.venv` và dự án phối nhạc):

  ```bash
  python -m venv .venv-ai
  ```

  ```bash
  .venv-ai/bin/pip install torch stable-ts openai-whisper transformers safetensors numpy
  ```

  Tải tệp mô hình (một lần, trên máy có mạng) rồi đăng ký: app chép vào thư mục mô hình (`~/.bokin-karaoke/models` hoặc
  `BOKIN_MODELS`), ghi mã băm từng tệp, người đã đọc giấy phép và ngày; mỗi lần chạy kiểm lại mã băm.

  ```bash
  .venv/bin/python -m bokin_karaoke mo-hinh them dragonswing-vi "<thư mục tệp đã tải>" --nguoi-kiem "Tên" --phien-ban <commit>
  ```

  `mo-hinh` liệt kê mô hình đã đăng ký và kiểm mã băm. Chạy: `can-tu-dong ... --cach dragonswing-vi --pham-vi thieu`.
  `thieu` gửi tiếng thiếu mốc và tiếng "mốc tạm"; ranh giới "mốc tạm" với tiếng trước (của `--loi-suno`) gửi cả tiếng
  trước, nhưng tiếng trước chỉ được đổi đuôi (đầu giữ nguyên), và đuôi đó không quá đầu tiếng sau, kể cả khi sang câu
  mới. Mô hình đặt đầu tiếng trễ đều (CTC: ~50 ms trên giọng hát thật): app đo độ trễ trên các mốc giữ nguyên trong cùng
  cửa sổ (≥ 20 mốc, ≥ 20 ms) rồi trừ đi, để đề xuất cùng đồng hồ với phần còn lại của bài; gửi cả bài (`tat-ca`) thì
  không trừ. Nhận đề xuất thì nhãn "mốc tạm" của tiếng đó bỏ đi, thay bằng một mục "máy đề xuất ...: nghe kiểm".

### Đo căn trên bài của mình

1. `tham-do "Du an/Ten bai"`: chọn 4 đoạn 20 s (vào đầu, vào lại sau nhạc dạo, ngân hoặc lấy hơi, đoạn cuối).
2. Người nghe đặt mốc đúng cho mọi tiếng trong các đoạn đó trên màn biên tập và khóa (K một tiếng, Shift+K cả dòng).
   **Không** dùng mốc của mô hình đang thử làm chuẩn.
3. `chot-chuan "Du an/Ten bai" --nguoi "Tên" --tham-do`: chép các tiếng đã khóa thành tệp chuẩn chỉ đọc
   (`chuan/`, có mã băm); tiếng chưa khóa trong đoạn được đếm là "không rõ", không bị đoán.
4. `do-can "Du an/Ten bai" --cach M1,duoi,dragonswing-vi --bai "Tên bài"`: mỗi cách chạy từ mốc nhập (M1) và được chấm
   với tệp chuẩn; thêm dòng vào `do-can/benchmark.csv` (không xóa dòng cũ) và từng tiếng sai vào `benchmark-loi.csv`.
   Bấm tay (M0) là một dự án khác của cùng bài: `--du-doan M0="Du an/Ten bai bam tay"`; số phút thao tác đọc từ nhật ký
   sửa (`history/log.jsonl`).
5. `so-sanh "Du an/Ten bai" --cach M1,duoi,dragonswing-vi`: cùng đoạn, mỗi cách một video có giọng, tên ghi cách căn,
   để người nghe so.
6. `doi-soat "Du an/Ten bai" --ra "<thư mục mới, ngoài git>" --de-xuat "Du an/Ten bai/de-xuat/<tệp>.json"`: bảng ghi
   chú (`ghi-chu.csv`, đúng các mục `kiem` của bản đó) và bảng mốc (`moc.csv`: mỗi tiếng một đầu một đuôi, M1 thô, M1,
   máy thô, máy sau độ trễ, máy đưa ra, lai; cột chuẩn lấy từ `--chuan <tệp chuẩn>`), theo mẫu của bộ đối soát.
   `--ban N` đối soát một bản cũ trong lịch sử. Mã bài mặc định lấy từ mã băm nhạc đệm (không dùng tên bài, đường dẫn).

Ngưỡng máy đo (theo kế hoạch): phủ ≥ 98 %; đầu tiếng lệch trung vị ≤ 80 ms, p90 ≤ 180 ms; đuôi p90 ≤ 250 ms; không lỗi
cấu trúc (đảo thứ tự, nhảy chỗ > 3 s, đổi chữ). Nhóm nốt ngân ≥ 1500 ms báo riêng. Máy đo đạt **không** thay người
nghe.

## Dựng hàng loạt (K5)

```bash
.venv/bin/python -m bokin_karaoke lo them "Lo/thang-12" "Du an/Bai 1" "Du an/Bai 2" --hat-mau
```

```bash
.venv/bin/python -m bokin_karaoke lo chay "Lo/thang-12"
```

Hàng đợi lưu trên đĩa (`lo.db` trong thư mục lô), dựng từng việc một, mỗi việc một tiến trình riêng. Việc lỗi ghi lý do
và log, các việc khác vẫn chạy. Tắt giữa chừng thì chạy lại `lo chay`: việc dở dựng lại từ đầu, việc xong giữ nguyên.
Sửa bài lỗi rồi `lo chay-lai "Lo/thang-12"` (chỉ việc lỗi) và `lo chay` lần nữa. `lo xem` xem trạng thái, `lo huy` hủy.
Đóng gói, cài, nâng cấp, quay về bản cũ, nơi để log: `docs/ban-giao.md`.

Dựng thử một lô 10 bài tổng hợp có một việc sai có chủ ý, tắt giữa chừng, sửa và chạy lại đúng việc lỗi (thư mục ra phải
trống; ghi `bien-ban-lo.md`):

```bash
.venv/bin/python -m bokin_karaoke lo-thu /tmp/thu-lo
```

## Duyệt theo câu, phách, cổng giao, thời gian (K7)

Mọi việc trên màn biên tập đều có lệnh tương ứng; trang, lệnh và lô dùng chung một hàm quyết định, nên ra cùng kết quả.

- **Phách của nhạc đệm** (chấm báo vào): bản duyệt có tệp phách thì app dùng tệp đó. Không có thì máy dò:

  ```bash
  .venv/bin/python -m bokin_karaoke phach "Du an/Ten bai" --ghi
  ```

  Máy dò từ nhạc đệm (nhịp ưu tiên quanh 70 BPM, `--bpm-goi-y`), in nhịp, độ rõ và lý do nếu không tin được (nhịp
  không rõ, nhạc tự do, quá ít phách thì không ghi; `--van-ghi` để ghi cả khi đó). Chấm báo vào đặt theo phách máy
  dò luôn mang mục "chấm báo vào theo phách máy dò: nghe kiểm". Chỉ thiếu một hai chỗ thì gõ tay nhanh hơn (phím C
  trên thẻ Duyệt theo câu); chấm báo vào gõ tay của câu nào thì giữ nguyên cho câu đó. Phách từ tệp không bị lệnh dò
  đè (trừ khi `--thay`).
- **Hàng câu cần nghe** và ghi kết quả một câu bằng lệnh:

  ```bash
  .venv/bin/python -m bokin_karaoke hang-nghe "Du an/Ten bai"
  ```

  ```bash
  .venv/bin/python -m bokin_karaoke cau "Du an/Ten bai" L07 dung --nguoi "Tên người nghe"
  ```

  Kết quả: `dung`, `som` (chữ chạy sớm), `muon`, `chua-ro`. `--nhich 50` (hoặc `-50`) dời cả câu, `--giu-ban-cu` về
  mốc trước đề xuất của máy; ghi cả hai cùng kết quả thì là một lần sửa (Ctrl+Z hoàn tác một lần). Mỗi kết quả gắn với
  mốc lúc nghe: câu đổi sau đó thì phải nghe lại. Lời duyệt cả bài ghi mã của từng câu; sửa mốc, lời hay chấm báo
  vào của câu nào thì chỉ câu đó mở lại, nghe xong hết các câu mở lại thì bài lại "đã nghe duyệt". Câu chưa có kết
  quả riêng mà lời duyệt cả bài còn hiệu lực thì tính là đã nghe. Bản duyệt cũ (trước K7) không có mã từng câu: còn
  hiệu lực thì tính cho mọi câu; sửa thì nghe lại cả bài như trước.
- **Ba cổng** (thẻ Trạng thái, hộp Xuất, lệnh `cong`):

  ```bash
  .venv/bin/python -m bokin_karaoke cong "Du an/Ten bai" --nen-tang youtube --kenh "Tên kênh" --lanh-tho VN
  ```

  *Xuất xem thử*: không lỗi chặn bản nháp; quyền xem thử nội bộ (chưa có bảng quyền thì vẫn xem thử nội bộ được, kèm
  ghi chú). *Đủ điều kiện giao*: không lỗi chặn bản chính thức, đã nghe duyệt, không còn câu "sớm, muộn, chưa rõ",
  quyền làm video karaoke và hiện lời (nhạc và lời) và quyền dùng bản đệm. *Được phép phát hành*: thêm nơi phát hành
  (nền tảng, lãnh thổ), quyền đưa lên YouTube đúng kênh, lãnh thổ, còn hạn ở ngày phát hành, `content_id_reference` =
  `ineligible_karaoke` (bản karaoke không làm tham chiếu Content ID), ghi rõ có dùng AI; mô hình còn chờ kiểm giấy phép
  thương mại (dragonSwing: `commercial_review_pending`) đã góp mốc thì chặn tới khi bảng quyền có dòng duyệt cho mô
  hình đó (`asset_role` = `model:dragonswing-vi`). `--can giao` trả mã 1 khi chưa qua. `xuat --cong giao` và `lo them
  --cong giao` chỉ dựng khi qua cổng (lô xét lại lúc dựng: quyền hết hạn trong lúc chờ thì việc lỗi, có lý do). Bản xuất
  ghi các cổng, tên bảng quyền và mô hình đã góp mốc vào `render_manifest.json`.
- **Bảng quyền** `quyen.csv` (cột theo mẫu của bộ đối soát; mỗi dòng một tài sản hay một quyền do một bên cấp): đặt
  trong thư mục dự án, hoặc thư mục cha, ông (một bảng cho cả kho bài). Dòng thuộc bài theo `song_id` (lệnh `cong` in
  `ma_bai`), vai `asset_role` (`work`, `backing`, `mix`, ...). Chỉ dòng `status` = `approved`, trong `valid_from` ..
  `valid_until` (ngày theo `timezone` của dòng, trống là giờ Việt Nam) mới tính. App chỉ đọc bảng, không giữ giấy tờ.
- **Thời gian công đoạn**: app ghi mỗi lần lưu (thao tác gì) và các việc giữa hai lần lưu (phát, dừng, xem thử, rời
  trang, quay lại, việc chạy nền) vào `history/`. Lệnh sau chia thời gian người làm theo công đoạn (nhập, nghe, sửa,
  kiểm, chờ máy, nghỉ) theo mẫu `cong_doan.csv`:

  ```bash
  .venv/bin/python -m bokin_karaoke cong-doan "Du an/Bai 1" "Du an/Bai 2" --ra "Bao cao/cong-doan.csv" --nguoi NV01
  ```

## Đợt đo (K8)

Đo các cách làm mốc so với mốc người gõ bằng tai, trên 3 bài thử và ít nhất 5 bài giữ riêng (không bài nào ở cả hai
nhóm). Hướng dẫn từng bước cho người thử: `docs/dot-do.md`. Tóm tắt:

```bash
.venv/bin/python -m bokin_karaoke bo-thu mau "Dot do/danh-sach.csv"
```

```bash
.venv/bin/python -m bokin_karaoke bo-thu kiem "Dot do/danh-sach.csv" --ra "Dot do/kiem-1"
```

```bash
.venv/bin/python -m bokin_karaoke bo-thu xac-nhan "Dot do/danh-sach.csv" "Dot do/xac-nhan.csv"
```

```bash
.venv/bin/python -m bokin_karaoke bo-thu san-sang "Dot do/danh-sach.csv" --ra "Dot do/san-sang-1"
```

```bash
.venv/bin/python -m bokin_karaoke bo-thu nhap "Dot do/danh-sach.csv" "Dot do/lam"
```

Người gõ mốc chuẩn trong các dự án `<mã>-chuan` (màn biên tập, khóa tiếng chắc chắn); sau 3 bài thử:

```bash
.venv/bin/python -m bokin_karaoke bo-thu khoa "Dot do/lam" --nguoi "Tên" --cach M1,duoi
```

```bash
.venv/bin/python -m bokin_karaoke bo-thu do "Dot do/lam" --ra "Dot do/do-1" --cach M1,duoi,ban-sua
```

`san-sang` (chỉ đọc; trên danh sách trước khi nhập, trên thư mục làm việc trước khi đo) ghi từng mã lần hát: sẵn sàng
chưa, mục nào **máy kiểm** (tệp, nhóm 3 thử / ≥ 5 giữ riêng, dòng quyền xem thử nội bộ trong `quyen.csv`, người gõ mốc
chuẩn khác người sửa, kế hoạch thời gian `time_arm` M1 / moi; sau khi nhập: tệp không đổi, mốc chuẩn đã gõ, khóa, không
chép mốc máy, bài đối chứng không nhận đề xuất, cấu hình đã khóa), mục nào **người xác nhận** trong `xac-nhan.csv`, và
cách xử lý; mã thoát 0 khi đủ, 1 khi chưa. `kiem` báo thiếu tệp, tệp hỏng, cùng bài ở hai nhóm (cùng mã, cùng tệp hay cùng tiếng sau giải mã, lời trùng), số bài
mỗi nhóm, quyền (chưa có dòng quyền: chỉ xem thử nội bộ). `nhap` từ chối khi còn lỗi, không ghi gì cạnh tệp nguồn.
`do` ghi sai số có dấu, trung vị, P90, P95 tuyệt đối theo bài và trung bình đều theo bài (nhóm, giọng, nhóm khó),
"chưa đo" khi chưa có mốc gõ tay; phần người (nghe, câu còn phải nghe, cổng, thời gian) ở bảng riêng. Bài thử tổng hợp
cho lệnh này: `bokin_karaoke/testing/trial_set.py`.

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
`--noi`: giọng là tiếng đọc tiếng Việt (espeak-ng, cần cài) thay cho tiếng ngân, để đo mô hình nhận lời (K4).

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
Chromium: bấm T theo nhạc, kéo trên sóng, Alt+←, Ctrl+Z, khóa, mở lại, chọn mẫu, duyệt nghe, neo đoạn, thẻ duyệt
theo câu: nhích +20 ms, Đúng, chỉ câu đã sửa mở lại; cần Node và Playwright), `tests/test_k3.py` (bản duyệt: vai, lời, mốc, sửa tệp bị phát hiện, không ghi vào bản duyệt; neo đoạn;
hai trạng thái; xem thử có giọng; mẫu kênh; dòng dài không tràn; dựng thử C, D), `tests/test_k4.py` (căn tự động:
CTC, cửa sổ, đuôi theo giọng, chấm, tệp chuẩn chỉ đọc, bảng đo, đề xuất không đè tiếng khóa hay đã sửa và không chồng
nhau, mô hình chưa kiểm hoặc CC BY-NC bị từ chối, mô hình chạy tiến trình riêng, vượt RAM, thiếu thư viện, sai mã băm;
mô hình giả, không tải gì), `tests/test_k5.py` (lô: trạng thái, một cửa sổ chạy, lô của bản app mới hơn bị từ chối,
việc lỗi không chặn lô và chỉ việc lỗi chạy lại, tắt cửa sổ chạy lô hoặc cả tiến trình dựng rồi khôi phục, thư mục giờ là
bài khác; đóng gói: giấy phép, không trọng số, không khóa, không ghi đè), `tests/test_respelled.py` (mốc Suno của lời
đổi chữ về tiếng thật: cách viết đọc giống, chữ kéo dài, tiếng hát khác chữ, mảnh thừa, Suno thiếu chữ cái; bài tự viết
đổi chữ bằng máy; ranh giới sau chữ kéo dài ở đầu chữ Suno), `tests/test_k6.py` (bảng đối soát `doi-soat`: đúng số
mục kiểm, mỗi tiếng một đầu một đuôi, neo mỗi tiếng một lần, tệp đề xuất cũ không bịa mốc máy, không ghi đè),
`tests/test_k7.py` (phách của bài tổng hợp, không phách trong tiếng ồn; sửa một câu chỉ mở lại câu đó, đổi nền giữ
duyệt, đổi nhạc đệm mở lại cả bài, bản duyệt cũ; bốn kết quả nghe; nhích câu; giữ bản cũ; ba cổng với bảng quyền,
quyền hết hạn khi lô đang chờ; mô hình chờ kiểm giấy phép; lệnh, trang, lô cùng quyết định; thời gian từng công đoạn),
`tests/test_k8.py` (đợt đo trên 8 bài tổng hợp: thiếu tệp thì không nhập gì, cùng bài ở hai nhóm theo mã, tệp, tiếng
sau giải mã, lời; bài loại trừ; số bài mỗi nhóm; chưa có quyền chỉ xem thử; sửa một câu chỉ mở lại câu đó; sai số có
dấu, trung vị, P95 khớp tính tay, "chưa đo" khi chưa có mốc; khóa cấu hình; dự án chuẩn có mốc máy không dùng),
`tests/test_k9.py` (song ca tổng hợp ba câu: SRT đúng giờ, không chồng; MOV đặt lên nền sáng đúng như `karaoke.mp4`, cả bóng mờ,
chữ lệch 70 ms bị phát hiện, không có chỗ so thì không nhận, bài có logo giữ đúng màu chữ, dừng giữa chừng hoặc ổ đầy
không để lại gì; bài đơn ca ghi ra y như trước; màu từng vai đo
trên hình; đặt vai, hoàn tác giữ lời duyệt; trang thật trong Chromium),
`tests/test_separate.py` (giọng = bản có giọng trừ nhạc đệm, đúng từng mẫu; bản đã master, lệch mẫu,
nhạc bị nén, bản mã hóa lại thì từ chối). Gồm bộ mẫu Bến đò trăng (13 bài thử của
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
minh giấy phép thương mại (không dùng trọng số CC BY-NC). Bảng giấy phép, mã băm của các mô hình đã thử:
`docs/can-tu-dong.md`. espeak-ng (GPL) chỉ dùng trong bài thử để làm giọng đọc, không đóng gói.
