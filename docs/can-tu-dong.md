# K4: đo căn tự động

Đo 19/12/2026 trên máy phiên làm việc (Linux, 4 CPU, không GPU, 15 GB RAM). **Chỉ có bài thử tổng hợp**: kết quả dưới
đây là số máy đo, không phải bằng chứng căn giọng hát thật tốt hay xấu. Chưa đo trên giọng hát thật nào.

## Hai bài thử

Cả hai cùng lời tự viết, dài 5:12, 203 tiếng, có đáp án từng tiếng (mọi tiếng đã khóa: đáp án là tệp chuẩn), mốc nhập
(M1) kiểu Suno có lỗi cố ý: đuôi nốt ngân bị cắt sớm.

- **Bài đọc** (`bai-thu --noi`): giọng là tiếng đọc tiếng Việt của espeak-ng, đặt đúng chỗ đáp án. Dễ cho mô hình nhận
  lời: giống lời nói, không ngân, không nhạc lẫn vào giọng.
- **Bài ngân** (`bai-thu`): giọng là âm ngân tổng hợp có cao độ, không phải tiếng người. Đo phần không cần nghe ra
  lời: đuôi nốt ngân, độ bền khi mô hình không nghe ra chữ.

## Kết quả máy đo (cả bài)

Ngưỡng của kế hoạch: phủ ≥ 98 %; đầu tiếng lệch trung vị ≤ 80 ms, p90 ≤ 180 ms; đuôi p90 ≤ 250 ms; không lỗi cấu trúc.
"Riêng" là chỉ tiếng máy tự đưa ra (tiếng nó bỏ tính là thiếu); "+M1" là khi dùng thật: tiếng máy không đưa ra giữ mốc
nhập.

| Bài | Cách | Phủ % | Đầu p50 / p90 ms | Đuôi p90 ms | Ngân: đuôi p50 ms | Lỗi cấu trúc | Phải sửa /100 | Giây | RAM đỉnh MB | Máy đo |
|---|---|---|---|---|---|---|---|---|---|---|
| Đọc | M1 (mốc nhập) | 100 | 31 / 60 | 48 | không có | 0 | 0 | | | đạt |
| Đọc | duoi | 100 | 31 / 60 | 48 | không có | 0 | 0 | 0 | | đạt |
| Đọc | whisper-base riêng | 97,5 | 61 / 360 | 426 | không có | 2 | 34 | 24 | 1 227 | chưa đạt |
| Đọc | whisper-base+M1 | 100 | 61 / 349 | 416 | không có | 5 | 32 | | | chưa đạt |
| Đọc | whisper-small riêng | 99,0 | 49 / 237 | 581 | không có | 0 | 43 | 54 | 2 197 | chưa đạt |
| Đọc | dragonswing-vi riêng | 100 | 41 / 75 | 80 | không có | 0 | 1 | 27 | 1 565 | đạt |
| Ngân | M1 (mốc nhập) | 100 | 33 / 60 | 639 | 808 (28 nốt) | 0 | 14 | | | chưa đạt: đuôi |
| Ngân | duoi | 100 | 33 / 60 | 50 | 4 (28 nốt) | 0 | 1 | 0 | | đạt |
| Ngân | whisper-base riêng | 1,0 | 796 / 1 561 | 83 | | 0 | 100 | 30 | 1 241 | chưa đạt |
| Ngân | whisper-small riêng | 0,5 | 2 889 | 9 | | 0 | 100 | 95 | 2 182 | chưa đạt |
| Ngân | dragonswing-vi riêng | 92,1 | 277 / 2 702 | 2 051 | | 14 | 58 | 28 | 1 556 | chưa đạt |
| Ngân | dragonswing-vi+M1 | 100 | 56 / 2 299 | 1 884 | | 15 | 51 | | | chưa đạt |

Đủ các dòng (cả whisper-small+M1, whisper-base+M1 trên bài ngân, tiếng trong 150 ms, độ lệch có dấu) nằm trong
`benchmark.csv`; từng tiếng sai theo loại lỗi trong `benchmark-loi.csv`. Các tệp đó sinh ra khi chạy `do-can`, không
commit (bài thử chạy lại được: `bai-thu`, `bai-thu --noi`).

Đọc bảng:

- **Mốc nhập (M1) đã đúng đầu tiếng** trên cả hai bài (p90 60 ms) vì bài thử được làm như vậy. Lỗi của nó là đuôi nốt
  ngân: cắt sớm trung vị 808 ms. Bài thật của chủ có thể khác: phải đo bằng lượt thăm dò (bên dưới).
- **duoi** (đuôi theo năng lượng giọng, không mô hình) sửa đúng lỗi đó: 28 nốt ngân, đuôi lệch trung vị còn 4 ms, phải
  sửa từ 14 còn 1 tiếng trên 100. Không đụng đầu tiếng. Dưới 1 giây cả bài.
- **Whisper** (base, small) căn lời nói kém hơn mốc nhập (p90 237–360 ms, đuôi 416–581 ms), và trên âm ngân gần như
  không đưa ra gì (≤ 1 % tiếng). Whisper base còn đảo thứ tự 2 tiếng. Ghép đề xuất của nó với M1 làm tăng lỗi cấu trúc
  (2 thành 5): trộn hai nguồn mốc là rủi ro.
- **dragonswing-vi** (wav2vec2 CTC tiếng Việt) đạt ngưỡng trên lời đọc (p90 75 ms, đuôi p90 80 ms) nhưng trên âm ngân
  không phải tiếng người thì bịa chỗ: 14 lỗi cấu trúc, đầu p90 2,7 s. Mô hình này học trên lời nói; **chưa biết** nó làm
  gì với giọng hát bolero thật (ngân dài, luyến, rung, nhạc lẫn vào).

## Quyết định (theo máy đo, chờ đo bài thật)

| Cách | Quyết định | Lý do |
|---|---|---|
| M0 bấm tay | **giữ**, chưa đo | Cần người bấm: màn biên tập (T, giữ H) đã có; đo bằng `do-can --du-doan M0=<dự án bấm tay>`, phút thao tác từ nhật ký sửa. |
| M1 mốc nhập | **giữ**, mặc định | Đầu tiếng tốt trên bài thử; lỗi chính là đuôi ngân. |
| duoi | **giữ**, công cụ đề xuất | Sửa đúng lỗi đuôi ngân, nhanh, không mô hình. Vẫn chỉ đề xuất, người nghe rồi nhận. |
| M2 whisper-base | **bỏ** | Kém mốc nhập cả trên lời đọc, đảo thứ tự. |
| M2 whisper-small | **không bật**; giữ trong danh sách để thử lại trên bài thật | Kém mốc nhập; chậm (54–95 s), 2,2 GB. |
| M3 dragonswing-vi | **ứng viên** cho câu thiếu mốc hoặc vùng cảnh báo, không bao giờ cả bài; không bật mặc định | Tốt trên lời đọc, bịa chỗ trên âm không phải tiếng người. Phải thử trên giọng hát thật trước khi dùng. |

Không mô hình nào bật sẵn. Mọi kết quả máy chỉ là đề xuất; máy và mốc trước lệch quá 150 ms thì ghi lý do để nghe,
không bao giờ lấy trung bình hai kết quả. Tiếng đã khóa không bao giờ bị đổi.

## Khi thiếu RAM

Đỉnh RAM đo được (tiến trình mô hình): whisper-base 1,2 GB, dragonswing-vi 1,6 GB, whisper-small 2,2 GB, cả ba dưới mốc
5 GB của máy 7,8 GB. Mô hình chạy trong tiến trình riêng; app đọc RAM của tiến trình đó (và swap) và tắt nó khi vượt
`--ram-toi-da` (mặc định 5000 MB): dự án giữ nguyên mốc nhập, người dùng sửa tay tiếp. Mô hình được tắt trước khi dựng
video. Máy yếu: `--luong 1`, chỉ chạy `--pham-vi thieu` hoặc `canh-bao` (ít câu hơn), không dùng whisper-small;
không có mô hình vẫn dùng được `duoi` và màn biên tập.

## Mô hình đã thử: giấy phép và mã băm

Người đọc giấy phép: Claude, phiên K4, 19/12/2026, theo thẻ mô hình và kho mã. **Chủ cần kiểm lại** trước khi dùng
cho sản phẩm. App từ chối mô hình không có trong danh sách và trọng số CC BY-NC (`nguyenvulebinh/lyric-alignment`,
`nguyenvulebinh/wav2vec2-base-vi-vlsp2020`).

| Tên | Nguồn | Giấy phép | Tệp: sha256 |
|---|---|---|---|
| whisper-base | openai/whisper (base, đa ngôn ngữ), qua stable-ts (MIT) | MIT | `base.pt`: `ed3a0b6b1c0edf879ad9b11b1af5a0e6ab5db9205f891f668f8b0e6c6326e34e` |
| whisper-small | openai/whisper (small, đa ngôn ngữ), qua stable-ts (MIT) | MIT | `small.pt`: `9ecf779972d90ba49c06d968637d720dd632c55bbf19d441fb42bf17a411e794` |
| dragonswing-vi | huggingface.co/dragonSwing/wav2vec2-base-vietnamese, commit `2d658ec1a90820fee04e9d2edc3cf31ededa4886` | Apache-2.0 (thẻ mô hình) | `model.safetensors`: `b8e45e6f9c55f6e509f63e6d227fc1aa83f693eee9fdbbdbeb4760b62685551e`; `vocab.json`: `fafcf551cbf1637bfa545efa919d9f8f8a4dbdea917d245417da1448a5aef914`; `config.json`: `85ffdc597f44e3a7e867901db6c91b1977607a6ee4df1f1c00c9d0183a5b3a76` |

Thư viện của môi trường mô hình (`.venv-ai`, không đóng gói cùng app): torch (BSD-3), stable-ts (MIT), openai-whisper
(MIT), transformers (Apache-2.0), safetensors (Apache-2.0). Không dùng `torchaudio.functional.forced_align`: căn CTC
viết riêng bằng numpy (`aligners/ctc.py`).

## Bài thật đầu tiên: 28 ranh giới "mốc tạm" (21/12/2026)

Bài bolero của chủ, 4:51, Suno hát theo lời đã đổi chữ (`--loi-suno`), giọng tách đúng từng mẫu (`giong-tach.flac`),
mốc Suno dời -50 ms theo chủ. 265 tiếng; 28 ranh giới nằm giữa một chữ Suno dài 183–1 587 ms (chia theo số chữ cái).
`can-tu-dong --cach dragonswing-vi --pham-vi thieu` trên giọng tách (máy phiên làm việc, 4 CPU):

| Đo | Kết quả |
|---|---|
| Gửi / có đề xuất | 53 tiếng (28 tiếng sau ranh giới + 25 tiếng trước, chỉ đuôi) / 53 |
| Thời gian, RAM đỉnh | 15 s, 1,57 GB (12 cửa sổ) |
| Độ trễ chung của mô hình | +50 ms, đo trên 138 mốc giữ nguyên trong các cửa sổ; đã trừ |
| Mô hình so với 237 đầu tiếng Suno không tạm (cả bài, `tat-ca` trên bản sao) | lệch trung vị +54 ms; sau khi trừ 50 ms: p50 32 ms, p90 76 ms, lớn nhất 145 ms, 96 % trong 100 ms |
| Đề xuất ở cả bài và ở phạm vi `thieu` | khác nhau -30…+23 ms ở đầu tiếng, cùng một bước (đã sửa ở K6: số cũ -19…+14 so hai bước khác nhau) |
| Ranh giới dời so với chia theo chữ cái | trung vị 107 ms, p90 363 ms, lớn nhất 562 ms; 15 chỗ ≥ 100 ms, 5 chỗ ≥ 200 ms; cả 28 chỗ dời sớm hơn, không chỗ nào giữ (đã sửa ở K6) |
| Kiểm máy sau khi nhận (bản sao) | đạt, 0 lỗi; 82 mục kiểm (trước: 43, trong đó 28 "mốc tạm"); chia loại ở mục K6 |
| Kiểm không dùng mô hình: chỗ giọng lặng nhất trong chữ Suno | hát liền: 25/28 chỗ không có chỗ lặng ≥ 6 dB, không phân xử được |

Mốc Suno không phải mốc chuẩn: số trên chỉ nói mô hình theo sát Suno ở chỗ Suno đáng tin, trên giọng hát thật. Đề xuất
chưa nhận vào dự án chính: chờ người nghe so "hiện tại" với "đề xuất" từng câu.

Sửa trong lần này: thư mục dự án và thư mục mô hình tương đối (tiến trình mô hình chạy ở thư mục khác: trước đây lỗi
không tìm thấy tệp); tiếng trước ranh giới chỉ đổi đuôi (trước đây đổi cả đầu, chồng lên tiếng trước nữa và bị bỏ cả
chuỗi); đuôi không đo được của tiếng ngân sang câu sau lấy đầu tiếng sau.

## K6: đối soát bài thật đầu tiên (21/12/2026)

Đối soát trên bản sao (bản chủ đã duyệt không đổi: mã băm 51 tệp nguồn, dự án và bản xuất trước và sau giống nhau).
Chạy lại đề xuất của bản 1 có ghi vết từng bước (`trace` trong tệp đề xuất, mới ở K6): ra **đúng** 53 đề xuất đã lưu,
nên vết dưới đây là của chính lần chạy đã nhận.

**28 ranh giới, từng bước** (đầu tiếng sau ranh giới; sớm / bằng / muộn so với bước trước):

| Bước | Sớm | Bằng | Muộn | Trung vị |
|---|---|---|---|---|
| Mô hình (thô) − M1 | 25 | 0 | 3 | −57 ms |
| Mô hình (thô) − mốc Suno thô | 28 | 0 | 0 | −107 ms |
| Trừ độ trễ chung | 28 | 0 | 0 | đúng −50 ms |
| Đặt vào câu, giới hạn, đưa ra, nhận, bản cuối | 0 | 28 | 0 | 0 |

Nguyên nhân: cả 28 chữ Suno có dạng "<chữ kéo dài của tiếng trước> <tiếng sau>". Chia theo số chữ cái cho chữ kéo dài
17–33 % độ dài chữ Suno, nhưng mô hình nghe tiếng sau ở ngay đầu chữ Suno (trung vị 2 % vào trong; đa số −34…+39 ms
quanh đầu chữ). Ở 22/28 chỗ, chữ Suno trước kết thúc đúng chỗ chữ này bắt đầu (cách 0–13 ms): Suno coi chữ kéo dài
là một phần ngân của tiếng trước. Giới hạn, độ trễ, nhận đề xuất không làm lệch thêm.

Sửa ở `importers/respelled.py` (bước 4): phần đứng trước ranh giới trong chữ Suno chỉ là chữ kéo dài của tiếng trước
thì ranh giới là **đầu chữ Suno**, tiếng trước ngân tới đó; vẫn là "mốc tạm", vẫn nghe kiểm. Trên bài thật (chỉ 28 chỗ
này đổi, mọi tiếng khác giữ nguyên): so với bản đã nhận, đầu tiếng lệch trung vị −14,5 ms, 22/28 trong ±40 ms (cách
cũ: trung vị +107 ms, 3/28). Sáu chỗ lệch > 60 ms: ở một chỗ vào câu sau nhạc dạo, năng lượng giọng xác nhận bản đã
nhận (đầu chữ Suno sớm 120 ms); các chỗ khác bắt đầu bằng phụ âm xát hoặc tắc, năng lượng không phân xử được: chờ
người nghe. Đuôi tiếng trước ở ba chỗ có khoảng hở giữa hai chữ Suno (477, 482, 3 784 ms): giọng vẫn ngân trong khoảng
hở, nên lấy đầu chữ sau chứ không lấy cuối chữ Suno trước.

**Hai lần 50 ms**: độc lập, không cộng hai lần. (1) Mốc Suno thô muộn so với chỗ giọng bắt đầu sau chỗ nghỉ: 25 chỗ
vào rõ, trung vị +53 ms (khoảng tứ phân 35…105); sau khi dời −50 ms: +3 ms. (2) Mô hình có độ trễ riêng +50 ms đo
trên các mốc giữ nguyên. Lần trừ thứ hai đưa mô hình về đồng hồ của M1, không dời M1.

**138 neo, 134 tiếng**: 4 tiếng ở hai cửa sổ liền nhau được đếm hai lần. Từ K6 mỗi tiếng một giá trị (trung vị các
cửa sổ của nó): `lag` ghi `n` (số tiếng), `rows`, `anchors` (tiếng, cửa sổ, lệch). Trên bài này trung vị vẫn 49,5 ms.
237 đầu tiếng không tạm (cả bài): mô hình − M1 trung vị +54 ms; 103 tiếng không dùng làm neo: +56 ms, sau khi trừ 50
ms còn +6 ms, p90 76 ms.

**82 mục kiểm** (bản 5, đúng lần chụp của báo cáo 0.5.2): 28 "máy đề xuất", 25 "chỉ đuôi", 8 "máy và mốc trước lệch",
8 dòng dài (báo cáo 0.5.2 ghi sai là 6), 4 tiếng dài, 4 "đuôi giữ mốc cũ", 2 "đuôi cắt tại tiếng sau", 2 chưa có chấm
báo vào, 1 "đuôi là đầu tiếng sau". Gộp theo câu: 72 mục nghe nằm trong 22 câu; cả bài 27 đơn vị việc (nghe 22, xem
8, kỹ thuật 2; một câu có thể vừa nghe vừa xem).

Lệnh mới `doi-soat <dự án> --ra <thư mục mới> [--ban N] [--de-xuat <tệp>]`: `ghi-chu.csv`, `moc.csv` (mọi tiếng, đầu
và đuôi; M1 thô, M1, máy thô, máy sau độ trễ, máy đưa ra, lai), `doi-soat.json`, theo mẫu trao đổi của bộ đối soát
kèm bài đánh giá; tệp đề xuất cũ không có vết thì cột máy thô ghi trống, tóm tắt ghi "không khôi phục được". Thư mục
ra chứa dữ liệu bài thật: để ngoài git.

## K7: phách, duyệt theo câu (21/12/2026)

**Phách** (`media/beats.py`, lệnh `phach`): độ mạnh khởi âm theo phổ (16 kHz, bước 10 ms), nhịp theo tự tương quan có
ưu tiên quanh 70 BPM, đặt phách bằng quy hoạch động (Ellis 2007), dời mỗi phách tới đỉnh gần nhất ±2 khung, cộng 16
ms. Máy đo (không phải bằng chứng đúng nhạc):

| Tệp | Nhịp | Lặp sau một phách | Trên phách / giữa phách | Đều | Kết luận |
|---|---|---|---|---|---|
| Bài thử tổng hợp (đáp án 66 BPM) | 66 | 0,79 | | dưới 0,02 | dùng được; phách lệch đáp án trung vị ≤ 15 ms |
| Nhạc đệm bài thật đầu tiên | 75,85 | 0,567 | 1,96 | 0,015 | dùng được, 357 phách, 2,0 s |
| Tiếng ồn trắng, im lặng | | 0,02–0,06 | (tiếng ồn 5,8) | | không dùng |

Tiếng ồn trắng có "trên phách / giữa phách" cao vì quy hoạch động đặt phách lên đỉnh ngẫu nhiên: thước "lặp lại sau
một phách" (tự tương quan ở đúng chu kỳ phách, ngưỡng 0,2) là thước chặn nó. Chấm báo vào đặt theo phách máy dò luôn
có mục nghe kiểm. **Chưa có**: phách người gõ trên bài thật để đo trung vị ≤ 50 ms, p90 ≤ 100 ms; hai đoạn chấm báo
vào trên bài thật chờ chủ nghe.

**Duyệt theo câu**: lời duyệt bài ghi mã từng câu (tiếng, lời, mốc, chấm báo vào; phách trước câu khi chấm tự động; mã
băm nhạc đệm). Sửa sau khi duyệt chỉ mở lại câu đổi mã. Trên bài thật đầu tiên, lần sửa một chữ của lời đã bắt
nghe lại cả bài; nay chỉ một câu. Bốn kết quả nghe (Đúng / sớm / muộn / Chưa rõ) gắn với mốc lúc nghe; câu sớm, muộn,
chưa rõ chặn cổng "Đủ điều kiện giao".

## K8: đợt đo 3 + 5 bài (23/12/2026, phần làm được trước khi có bài)

Lệnh `bo-thu` (`bokin_karaoke/trials/`): danh sách bài `danh-sach.csv` (một dòng một lần hát), kiểm, nhập, khóa cấu
hình, đo. Hướng dẫn người thử: `docs/dot-do.md`.

- **Hai nhóm không chung bài**: 3 bài thử (`pilot`) để chọn cách và khóa cấu hình, ít nhất 5 bài giữ riêng
  (`holdout`) đo một lần bằng cấu hình đã khóa. Cùng bài khi: cùng `song_id`; cùng tệp (mã băm) hoặc cùng tiếng sau
  giải mã (WAV và FLAC của một lần thu); lời chung từ 60% cụm ba tiếng (tính trên lời ngắn hơn, nên một đoạn của bài
  vẫn bị bắt). Cùng tên bài chỉ cảnh báo. Mọi bản phối, lần hát của một bài ở cùng một nhóm. `--loai-tru <dự án>`:
  bài đã qua mốc máy hoặc đã duyệt (như bài thật đầu tiên) không được vào đợt.
- **Mốc chuẩn độc lập**: mỗi lần hát có dự án `<mã>-chuan` không mốc; người gõ từng tiếng bằng tai (M0), khóa tiếng
  chắc chắn. Khóa = `clear` (chấm), gõ mà không khóa = `uncertain` (đếm, không chấm), chưa gõ = `unlabelled`. Dự án
  chuẩn đã nhập mốc Suno hay nhận đề xuất máy thì không dùng.
- **Số đo**: sai số = mốc của cách đo trừ mốc gõ tay (âm: chữ sáng trước giọng); đầu và đuôi riêng; lệch có dấu
  (trung vị), trung vị, P90, P95 tuyệt đối (hạng làm tròn lên, như `audit.py`), lớn nhất, trong 50/100/150 ms (mẫu số
  gồm cả mốc máy không cho). Theo bài, trung bình đều theo bài theo nhóm, giọng, nhóm khó; theo loại mốc (đầu câu, trong
  chữ Suno gộp, thường, cuối câu); so cặp trên cùng mốc. Bài không có mốc rõ ghi "chưa đo", không bao giờ 0. `moc/*.csv`
  theo mẫu `moc.csv` của bộ đối soát (`audit.py moc` đọc được).
- **Khóa cấu hình** (`bo-thu khoa`): mã băm các tệp của chuỗi làm mốc (nhập, đổi chữ, đồng hồ, tách giọng, đuôi, cửa
  sổ, CTC, ngưỡng đo). Chưa khóa, hoặc mã nguồn đổi sau khi khóa, thì nhóm giữ riêng "chưa đo". Mỗi lần đo ghi vào
  `do.log.jsonl` (thấy được nhóm giữ riêng đã đo mấy lần).

Máy đo trên 8 bài **tổng hợp** (người gõ giả: đáp án ± 15 ms; không phải bằng chứng căn giọng): M1 đầu tiếng lệch có
dấu +37 đến +48 ms (mốc kiểu Suno của bài thử muộn ~35 ms), đuôi M1 P95 ~900 ms (chữ ngân bị Suno cắt), M1 + đuôi theo
giọng P95 ~60 ms. Nhập 8 bài (16 dự án) 42 s, đo 1 s trên máy phiên làm việc.

**Chưa làm được, cần**: 8 bài thật (3 + 5, có nam, nữ), nhạc đệm không giọng và bản có giọng cùng gốc; người gõ mốc
chuẩn (khác người sửa); bảng quyền `quyen.csv`; thời gian của người trên máy Windows MAY1. Tiêu chí K8 (giảm ≥ 30% thời
gian người so với M1, không tăng lỗi nghiêm trọng) chỉ xét khi có các thứ đó.

## Việc còn lại (cần bài thật và người nghe)

1. Trên bài thật đầu tiên của chủ (khi có nhạc đệm không giọng): `tham-do`, người nghe đặt và khóa mốc
   đúng trong 4 đoạn, `chot-chuan --tham-do`, rồi
   `do-can --cach M1,duoi,dragonswing-vi,whisper-small`. Bản giọng tách (vocal stem) cho kết quả tốt hơn bản có nhạc.
2. Bấm tay (M0) cùng bài để có phút thao tác và độ lệch của người.
3. Người nghe so các đoạn `so-sanh` (mỗi cách một video có giọng, tên ghi cách căn).
4. Đổi quyết định trên chỉ khi số đo bài thật và tai người cùng xác nhận.
