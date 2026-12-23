# Đợt đo K8: hướng dẫn và mẫu bàn giao cho người thử

Đợt đo so mốc của máy (M1: mốc Suno nhập vào; M1 + đuôi theo giọng) với mốc **người gõ bằng tai**, trên 3 bài thử và ít
nhất 5 bài giữ riêng. Máy chỉ đo khoảng lệch. Chữ chạy có theo được giọng hát hay không là việc của người nghe: không ai
được ghi kết quả nghe thay người khác.

## 1. Nguyên tắc

- **Hai nhóm, không chung bài.** `pilot` (bài thử, đúng 3 bài): dùng để thử và chọn cách. `holdout` (bài giữ riêng, ít
  nhất 5 bài, nên có cả giọng nam và giọng nữ): chỉ đo **một lần**, sau khi đã khóa cấu hình. Mọi bản phối, mọi lần hát
  của cùng một ca khúc ở cùng một nhóm.
- **Không dùng bài đã qua máy hoặc đã duyệt** (bài đã nhận mốc Suno, đề xuất máy rồi sửa) làm mốc chuẩn. Có bài như vậy
  thì đưa vào `--loai-tru` để app chặn.
- **Mốc chuẩn gõ từ đầu**, trong dự án `<mã>-chuan` (không có mốc nào của máy). Người gõ mốc chuẩn **khác** người sửa
  mốc máy của cùng bài.
- **Mã ẩn danh**: `recording_id` (lần hát, ví dụ R01), `song_id` (ca khúc, ví dụ S01; cùng ca khúc thì cùng mã), không
  dùng tên bài hay đường dẫn làm mã. Không ghi địa chỉ mạng, mã truy cập, mật khẩu vào danh sách.
- Tệp nguồn chỉ được đọc. Không gửi tệp âm thanh, lời bài khi báo cáo: chỉ gửi thư mục kết quả `do-*`.

## 2. Chuẩn bị tệp cho mỗi lần hát

| Cột | Bắt buộc | Nội dung |
|---|---|---|
| `recording_id` | có | mã lần hát, duy nhất trong danh sách |
| `song_id` | có | mã ca khúc (dùng cả trong `quyen.csv`) |
| `split` | có | `pilot` hoặc `holdout` |
| `arrangement_id` | | mã bản phối, khi một bài có nhiều bản phối |
| `title` | | tên bài (chỉ để người đọc, app so tên để cảnh báo) |
| `voice` | có | `nam`, `nu`, `song-ca`, `khac` |
| `style` | | cách hát, cách nhau bằng `;` (ví dụ `ngân dài; luyến`) |
| `difficulty` | | nhóm khó, cách nhau bằng `;` (ví dụ `vào nhanh; nhạc dạo dài`): báo riêng từng nhóm |
| `backing` | có | nhạc đệm không giọng (WAV) |
| `mix` | nên có | bản có giọng, cùng gốc thời gian với nhạc đệm (để nghe, tách giọng, đo đuôi) |
| `vocal` | | giọng riêng, nếu có |
| `lyrics` | có | lời duyệt (lời hiện trên video), UTF-8 |
| `suno_words` | nên có | tệp mốc từng chữ của Suno (.json). Không có thì không đo được M1 |
| `sung_lyrics` | | lời đã đổi chữ đưa vào Suno (Lời Đồng Âm), khi Suno hát theo lời đó |
| `gold` | | mốc chuẩn đã có sẵn (tệp `chot-chuan`); để trống thì gõ trong `<mã>-chuan` |
| `gold_by`, `operator` | có | người gõ mốc chuẩn, người sửa mốc máy (mã người, ví dụ NV01); hai người khác nhau |
| `time_arm` | có (holdout) | cách làm khi đo thời gian: `M1` (đối chứng: sửa từ mốc Suno bằng tai, **không** nhận đề xuất máy) hoặc `moi` (cách mới: nhận đề xuất theo cấu hình đã khóa, rồi duyệt theo câu). Nhóm thử: không bắt buộc, không tính vào so sánh thời gian |
| `order` | nên có | thứ tự giao bài của từng người sửa (1, 2, 3...), xen kẽ hai cách |
| `note` | | ghi chú |

Đường dẫn ghi tương đối so với thư mục chứa `danh-sach.csv` (ví dụ `nguon/R01/dem.wav`) hoặc đầy đủ. Excel lưu "CSV
UTF-8" với dấu `;` cũng đọc được. Đặt `quyen.csv` (mẫu của bộ đối soát) cạnh danh sách nếu đã có hồ sơ quyền; chưa có thì
các bài chỉ được **xem thử nội bộ** (cổng "Đủ điều kiện giao" đóng). Lệnh `kiem` vẫn chạy khi chưa có bảng quyền, nhưng
lệnh `san-sang` (mục 3) đòi mỗi bài một dòng `internal_preview = yes`, `status = approved` còn hạn: đợt đo dùng bài của
công ty trên máy đo, nên phải có hồ sơ cho phép dùng thử nội bộ trước khi bắt đầu.

## 3. Các bước

Lệnh viết cho Windows (`.venv\Scripts\python`); trên Linux dùng `.venv/bin/python` và đường dẫn kiểu Linux.

1. Tạo mẫu danh sách, điền mỗi lần hát một dòng:

   ```bash
   .venv\Scripts\python -m bokin_karaoke bo-thu mau "D:\Dot do\danh-sach.csv"
   ```

2. Kiểm (đọc tệp, không ghi gì cạnh tệp). Lỗi phải sửa hết; cảnh báo đọc kỹ:

   ```bash
   .venv\Scripts\python -m bokin_karaoke bo-thu kiem "D:\Dot do\danh-sach.csv" --ra "D:\Dot do\kiem-1" --loai-tru "D:\Karaoke\<bài đã duyệt>"
   ```

   Mở `kiem-1\kiem.md`. Lỗi thường gặp: thiếu tệp; cùng bài ở hai nhóm (cùng `song_id`, cùng tệp, cùng tiếng sau giải
   mã, lời trùng); nhóm thử không đủ 3 bài hoặc nhóm giữ riêng dưới 5 bài; bảng quyền không cho xem thử nội bộ.
   **Kiểm sẵn sàng** (chỉ đọc, như `kiem`): trả lời "đủ điều kiện bắt đầu thử trên máy này" hay còn thiếu gì, theo từng
   mã lần hát, tách phần **máy kiểm** và phần **người phải xác nhận**, mỗi mục có cách xử lý:

   ```bash
   .venv\Scripts\python -m bokin_karaoke bo-thu xac-nhan "D:\Dot do\danh-sach.csv" "D:\Dot do\xac-nhan.csv"
   .venv\Scripts\python -m bokin_karaoke bo-thu san-sang "D:\Dot do\danh-sach.csv" --ra "D:\Dot do\san-sang-1"
   ```

   Máy kiểm: tệp có và đọc được; mỗi bài một nhóm; đúng 3 bài thử, ít nhất 5 bài giữ riêng; mỗi bài có dòng quyền xem thử
   nội bộ; có người gõ mốc chuẩn khác người sửa; mỗi bài giữ riêng có `time_arm`, có cả `M1` và `moi`, mỗi người sửa làm cả
   hai cách; FFmpeg đủ libass, libx264, aac; ổ đĩa còn chỗ. Người xác nhận (máy không biết được), mỗi mục một dòng trong
   `xac-nhan.csv`, ghi `co` hoặc `khong`, tên, ngày: lời duyệt đúng lời hát, nhạc đệm và bản có giọng cùng bản phối,
   người gõ chuẩn chưa xem mốc máy (mỗi lần hát); quyền đã đối chiếu giấy tờ, đúng máy đo, một loại tai nghe đã Đo trễ,
   người sửa biết phân công, bài thật chỉ ở máy đo (cả đợt). Cột `ma_bam` gắn xác nhận với tệp và phân công lúc xác nhận:
   đổi tệp hay phân công thì xác nhận đó phải ghi lại. Lệnh trả mã 0 khi đủ, 1 khi chưa, 2 khi đầu vào hỏng.
3. Nhập vào một thư mục làm việc **mới** (mỗi lần hát hai dự án: `<mã>-may` có mốc Suno, `<mã>-chuan` không mốc):

   ```bash
   .venv\Scripts\python -m bokin_karaoke bo-thu nhap "D:\Dot do\danh-sach.csv" "D:\Dot do\lam"
   ```

4. Mở màn biên tập trên thư mục làm việc:

   ```bash
   .venv\Scripts\python -m bokin_karaoke mo --goc "D:\Dot do\lam"
   ```

5. **Người gõ mốc chuẩn** (dự án `<mã>-chuan`): nghe bản có giọng (phím 2 hoặc 3), tốc độ 0,75× nếu cần, bấm **T** ở
   đầu từng tiếng (giữ **H** để có cả đuôi), sửa bằng [ ] và Alt+← →. Tiếng **chắc chắn** thì khóa (**K**, Shift+K cả
   dòng). Tiếng còn phân vân thì **không khóa**: app đếm là "chưa chắc", không chấm. Tiếng không nghe rõ thì để trống. Không
   nhập mốc, không nhận đề xuất máy trong dự án này (app sẽ bỏ cả bài khỏi phép đo).
6. **Người sửa mốc máy** (dự án `<mã>-may`): làm như ngày thường (thẻ Duyệt theo câu: G nghe, D Đúng, S sớm, M muộn,
   R chưa rõ; nhích ±20, ±50 ms). App tự ghi thời gian từng công đoạn. Không mở dự án `-chuan` của cùng bài.
   Trước mỗi lần đo, kiểm lại trên thư mục làm việc (chỉ đọc):

   ```bash
   .venv\Scripts\python -m bokin_karaoke bo-thu san-sang "D:\Dot do\lam" --ra "D:\Dot do\san-sang-2"
   ```

   Thêm các mục: tệp của dự án không đổi từ lúc nhập (mã băm); mốc chuẩn đã gõ và khóa, không có mốc máy, không trùng mốc
   Suno (gõ bằng tai thì hiếm khi trùng tới 1 ms); bài đối chứng `M1` chưa nhận đề xuất máy; cấu hình đã khóa trước khi đo
   nhóm giữ riêng. Bài chưa sẵn sàng thì `bo-thu do` vẫn chạy, bài đó ghi "chưa đo".
7. Đo 3 bài thử (đo bao nhiêu lần cũng được):

   ```bash
   .venv\Scripts\python -m bokin_karaoke bo-thu do "D:\Dot do\lam" --ra "D:\Dot do\do-thu-1" --cach M1,duoi,ban-sua
   ```

8. Chọn cách rồi **khóa cấu hình** (một lần; muốn đổi thì làm đợt mới):

   ```bash
   .venv\Scripts\python -m bokin_karaoke bo-thu khoa "D:\Dot do\lam" --nguoi "Tên" --cach M1,duoi
   ```

9. Gõ mốc chuẩn và sửa các bài giữ riêng như bước 5, 6, rồi đo **một lần**:

   ```bash
   .venv\Scripts\python -m bokin_karaoke bo-thu do "D:\Dot do\lam" --ra "D:\Dot do\do-giu-rieng" --cach M1,duoi,ban-sua
   ```

   Chưa khóa, hoặc app đã được sửa sau khi khóa, thì nhóm giữ riêng ghi "chưa đo". Mỗi lần đo được ghi vào
   `lam\do.log.jsonl`.

## 4. Đọc kết quả (thư mục `do-*`)

- `bao-cao.md`: phần **máy đo** (sai số) tách khỏi phần **cần người** (người nghe, câu còn phải nghe, ba cổng).
- `sai-so.csv`: từng bài, từng cách, đầu và đuôi tiếng, từng loại mốc. Sai số = mốc máy trừ mốc gõ tay (ms): **âm là chữ
  sáng trước giọng**. Lệch có dấu (trung vị), trung vị, P90, P95 tuyệt đối, lớn nhất, % trong 50/100/150 ms (mẫu số gồm
  cả mốc máy không cho). Bài chưa có mốc khóa ghi **"chưa đo"**, không bao giờ ghi 0.
- `tong-hop.csv`: trung bình đều theo bài (mỗi bài một phiếu) theo nhóm, giọng, nhóm khó, loại mốc; cột "gộp" gộp mọi mốc.
- `cap.csv`: hai cách trên cùng mốc: bao nhiêu mốc tốt hơn, kém hơn, bằng.
- `moc\<mã>.csv`: từng mốc, theo mẫu `moc.csv` của bộ đối soát. `nguoi.csv`, `cong_doan.csv`: phần của người.
  `nguoi.csv` có `cach_giao` (cột `time_arm` của danh sách) và `cach_thuc_te` (app đọc từ dự án: `M1` khi chưa nhận đề
  xuất máy nào); `cong_doan.csv` có thời gian từng công đoạn, cột `method` là cách thực tế.

## 4b. Thời gian đối chứng (để xét mục tiêu giảm 30% sau này)

- So **người-phút cho mỗi phút bài** giữa hai cách trên **nhóm giữ riêng**: `M1` (đối chứng) và `moi` (cách mới). Mỗi bài
  một phiếu (trung bình đều theo bài), không gộp theo tổng phút.
- Mỗi người sửa làm cả hai cách, xen kẽ thứ tự (`order`), để tay nghề và độ quen bài không dồn vào một cách. Mỗi bài chỉ
  một người sửa, một lần.
- Nguồn số: `cong_doan.csv` (app tự ghi: chuẩn bị, nghe, chỉnh, kiểm, chờ máy) và một bảng bấm giờ tay `thoi-gian-tay.csv`
  (`recording_id, nguoi, cach, viec, bat_dau, ket_thuc, nghi_phut, ghi_chu`) cho việc ngoài app (tìm tệp, nghe lại ngoài
  app, nghỉ). Thời gian gõ mốc chuẩn **không** tính vào thời gian của cách nào.
- Bài có `cach_giao` khác `cach_thuc_te` (ví dụ bài `M1` lỡ nhận đề xuất) không tính vào so sánh, ghi vào báo cáo.
- 5 bài giữ riêng là mẫu nhỏ: số đo chỉ cho biết hướng, chưa đủ để kết luận đạt 30%.

## 5. Mẫu bàn giao (người thử điền, gửi kèm thư mục `do-*`)

| Mục | Điền |
|---|---|
| Máy, Windows, bản app (`bo-thu do` ghi ở đầu `bao-cao.md`) | |
| Thư mục danh sách, ngày nhập | |
| Người gõ mốc chuẩn (mã), người sửa mốc máy (mã) | |
| Ngày khóa cấu hình, người khóa, các cách đã khóa | |

Mỗi lần hát một dòng:

| Mã lần hát | Nhóm | Cách (time_arm) | Người gõ chuẩn | Phút gõ chuẩn | Người sửa | Thứ tự | Phút sửa (bấm giờ tay) | Tiếng phân vân (không khóa) | Chỗ khó (giây, vì sao) | Nghe duyệt xong? | Lỗi app gặp |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R01 | pilot | | | | | | | | | | |

Ghi chú nghe (chỉ người đã nghe ghi): câu nào chữ chạy sớm/muộn rõ, ở giây nào, nghe bằng loa hay tai nghe.

## 6. Thử trước bằng bài giả

Không cần bài thật để tập các bước: `bokin_karaoke/testing/trial_set.py` tạo 8 bài tổng hợp (lời tự viết) kèm danh
sách (hai người sửa NV-A, NV-B, người gõ chuẩn NV-C, kế hoạch `time_arm`); `write_rights` tạo `quyen.csv` giả,
`answer_all` điền giả `xac-nhan.csv`. Bài thử `tests/test_k8.py` chạy hết các bước trên đó, cả các ca thiếu. Số đo trên bài giả chỉ nói lệnh chạy đúng, không nói gì
về độ khớp trên bài thật.
