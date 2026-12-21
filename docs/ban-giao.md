# Bàn giao, cài đặt, nâng cấp (K5)

Viết cho người vận hành trên máy Windows của BOKIN. Lệnh viết cho Windows (`.venv\Scripts\python`); trên Linux, WSL
dùng `.venv/bin/python`.

## 1. Gói app

Đóng gói trên máy có bản lấy bằng git (kiểm giấy phép trước, không ghi đè gói cũ):

```bash
.venv/bin/python -m bokin_karaoke dong-goi "<thư mục chứa gói>"
```

Ra `bokin-karaoke-<phiên bản>-<giờ>.zip`, trong đó có:

- `GIAY-PHEP.md` và `requirements-khoa.txt`: giấy phép và phiên bản đúng của từng thư viện Python mà
  `requirements.txt` kéo theo (chỉ nhận MIT, BSD, Apache-2.0, PSF,
  ISC, Zlib, CC0, HPND, MPL-2.0; thư viện khác hoặc không rõ giấy phép thì **dừng, không đóng gói**), và phần ngoài gói
  (FFmpeg, phông Noto, mô hình căn).
- `goi.json`: phiên bản, commit, mã băm từng tệp.
- Không có: môi trường Python, mô hình, dự án, nhạc của bài thật, ghi chú phiên làm việc. Gói bị từ chối nếu có tệp
  trọng số mô hình, tệp lớn hơn 50 MB, chuỗi giống khóa bí mật, hoặc phông không có giấy phép đi kèm.

## 2. Cài trên máy mới

1. Cài Python 3.11 hoặc 3.12 và FFmpeg có libass (đặt ở PATH, hoặc chỉ bằng `BOKIN_FFMPEG`, `BOKIN_FFPROBE`).
2. Giải nén gói vào một thư mục **riêng cho phiên bản này**, ví dụ `D:\BOKIN\karaoke-0.5.2\`. Không giải nén vào thư
   mục của dự án phối nhạc, không dùng môi trường Python của nó.
3. Trong thư mục đó:

   ```bash
   py -3.12 -m venv .venv
   ```

   ```bash
   .venv\Scripts\python -m pip install -r requirements-khoa.txt
   ```

   `requirements-khoa.txt` (chỉ có trong gói) ghi đúng phiên bản các thư viện đã được kiểm giấy phép lúc đóng gói;
   `requirements.txt` cho phép bản mới hơn, giấy phép của bản mới chưa được kiểm.

   ```bash
   .venv\Scripts\python -m bokin_karaoke kiem-may
   ```

4. Tự kiểm (bài thử tổng hợp, vài phút):

   ```bash
   .venv\Scripts\python -m bokin_karaoke lo-thu "D:\BOKIN\thu-lo"
   ```

   Thư mục ra phải trống. Đạt khi `bien-ban-lo.md` ghi "đạt".

## 3. Nâng cấp

App và dữ liệu nằm riêng: dự án là các thư mục của người dùng (`project.json`, `history/`, `xuat/`), lô là thư mục lô
(`lo.db`), mô hình ở `%USERPROFILE%\.bokin-karaoke\models` (hoặc `BOKIN_MODELS`). Nâng cấp không đụng tới chúng.

1. Đóng màn biên tập; đợi lô đang chạy xong (`lo xem <lô>`: "runner": "không chạy").
2. Sao lưu các thư mục dự án đang làm (chép nguyên thư mục).
3. Giải nén bản mới vào thư mục **mới** cạnh bản cũ (`karaoke-0.6.0\`), cài như mục 2, bước 3 và 4.
4. Mở dự án bằng bản mới. Dự án schema cũ (1) được đọc và đổi sang schema 2 khi lưu; lô do bản mới hơn tạo thì bản cũ
   từ chối, nói rõ cần cập nhật app, không đọc sai.
5. Có mô hình căn: chạy `mo-hinh` (kiểm lại mã băm từng tệp). `.venv-ai` không cần cài lại nếu thư viện không đổi.

**Quay về bản cũ**: đóng bản mới, mở lại thư mục bản cũ (vẫn nguyên). Dự án đã sửa bằng bản mới vẫn mở được ở bản cũ
nếu schema không đổi; nếu bản cũ từ chối, dùng bản sao lưu ở bước 2.

## 4. Dựng hàng loạt

```bash
.venv\Scripts\python -m bokin_karaoke lo them "D:\BOKIN\lo-thang-12" "D:\Karaoke\bai-1" "D:\Karaoke\bai-2" --hat-mau
```

```bash
.venv\Scripts\python -m bokin_karaoke lo chay "D:\BOKIN\lo-thang-12"
```

- Hàng đợi lưu trên đĩa (`lo.db`); dựng **từng việc một**, mỗi việc một tiến trình riêng. Việc lỗi ghi lý do và
  log, các việc sau vẫn chạy. `lo them` báo trước việc nào sẽ lỗi (lỗi chặn, nhạc đệm đổi mã băm) nhưng vẫn xếp vào
  hàng, để một bài hỏng không chặn cả lô.
- Mỗi việc nhớ cả thư mục lẫn mã dự án: thư mục giờ chứa bài khác thì việc lỗi, không dựng nhầm bài.
- Tắt máy, đóng cửa sổ giữa chừng: chạy lại `lo chay`. Việc đang dựng dở được dựng lại từ đầu, thư mục tạm của nó bị
  xóa; việc đã xong không dựng lại; nếu tiến trình dựng còn sống thì đợi nó xong. Ctrl+C: việc đang dựng về hàng chờ.
- Một lô chỉ một cửa sổ chạy (cửa sổ thứ hai bị từ chối).
- Sửa bài lỗi (xem `lo xem`: lỗi, đường dẫn log), rồi chạy lại **đúng** việc lỗi:

  ```bash
  .venv\Scripts\python -m bokin_karaoke lo chay-lai "D:\BOKIN\lo-thang-12"
  ```

  rồi `lo chay` lần nữa. `chay-lai <lô> 3 5` chỉ việc số 3 và 5; việc đã xong không chạy lại bằng lệnh này (muốn dựng
  lại thì `lo them` lần nữa: bản xuất mới nằm cạnh bản cũ, không ghi đè).
- Hủy: `lo huy <lô> <số việc>` (việc chờ thì bỏ; việc đang dựng hình thì dừng trong khoảng 1 giây, đang ở bước kiểm
  thì dừng khi tới bước dựng hình).

## 5. Log ở đâu

| Việc | Nơi |
|---|---|
| Lô | `<lô>\lo.log` (mỗi sự kiện một dòng JSON), `<lô>\log\viec-<số>-lan-<lần>.log`, bảng `events` trong `lo.db` |
| Một lần xuất | `xuat\<bản xuất>\render_manifest.json` (mã băm nguồn, lệnh FFmpeg, phiên bản, thời gian), `log\`, `qc.json` |
| Xuất lỗi | `qc-loi-gan-nhat.json` trong thư mục dự án |
| Sửa mốc | `history\log.jsonl` (giờ, bản, thao tác), `history\` (các bản, hoàn tác) |
| Căn tự động | `de-xuat\*.json` (đề xuất, lý do), `do-can\benchmark.csv`, `chuan\` |
| Màn biên tập | cửa sổ dòng lệnh đang chạy `mo` |

## 6. Còn chờ (không làm được trên máy phiên làm việc)

- **Người nghe**: chưa bài nào được nghe duyệt. Mọi kết quả máy đo trong `README.md`, `docs/can-tu-dong.md` là trên bài
  thử tổng hợp.
- **Bài thật đầu tiên**: đã dựng (nhạc đệm, bản có giọng, lời đổi chữ đưa cho Suno, mốc từng chữ của Suno), chờ người
  nghe và chờ chủ xác nhận lời hiện. Cách làm cho bài sau cùng kiểu: `tao ... --dem <nhạc đệm> --co-giong <bản có giọng>
  --loi <lời hiện> --loi-suno <lời đổi chữ> --moc <mốc Suno> --lech-ms <lệch đo được>`; giọng tự tách khi hai tệp khớp
  từng mẫu.
- **Đo căn trên giọng hát thật** (K4): lượt thăm dò, chốt chuẩn, `do-can`; bấm tay (M0) để có phút thao tác.
- **Giấy phép mô hình**: chủ kiểm lại bảng trong `docs/can-tu-dong.md` trước khi dùng mô hình cho sản phẩm.
- **Windows**: app viết để chạy trên Windows (đường dẫn, khóa tệp `msvcrt`), nhưng bài thử chỉ mới chạy trên Linux.
  Lần đầu trên máy Windows: chạy `kiem-may`, `lo-thu`, và (nếu cài Node + Playwright) `pytest`.
