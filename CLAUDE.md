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
  ổn định, ghi nguyên tử), `layout.py` (hai hàng, đọc trước, dọn, thu nhỏ dòng dài, chấm báo vào từ phách; mẫu kênh:
  `base` + `colors`/`brand`/`interlude`, `check_channel`, tìm ở `template_dirs` = `mau/` của dự án, thư mục cha, ông),
  `ass.py` (`\k`/`\kf`, làm tròn tuyệt đối; giống từng byte bộ mẫu khi `countin.glyph`), `validate.py` (`status`: kỹ thuật
  tách khỏi người nghe; `listening_status`: lời duyệt gắn `timing_revision` và mã băm nhạc đệm, sửa mốc thì "cần nghe
  lại"), `clock.py` (lệch, neo, chèn/cắt), `seqalign.py`, `edit.py` (thao tác sửa; khóa; `anchor_section` dời tiếng và
  phần còn lại của đoạn hoặc tới hết bài; `listen`; `apply_proposal` chỉ nhận khi mốc chưa đổi), `store.py`
  (lịch sử, hoàn tác, xung đột theo revision), `score.py` (như `score_timing.py` của bộ mẫu).
- `bokin_karaoke/importers/`: `timing.py` (Suno words, LRC, dự án; `fill_gaps` chia đều tiếng gộp/thiếu, đánh dấu
  "mốc tạm"; `suno_rows` đọc tệp Suno), `respelled.py` (`--loi-suno`: mốc Suno theo lời đã đổi chữ Lời Đồng Âm ghép về
  tiếng của lời duyệt: `canon` các cách viết đọc giống, chữ kéo dài là chữ cuối lặp không dấu, `group` quy hoạch động có
  "khác chữ"/"thừa"; chữ cái Suno khớp bằng difflib; ranh giới giữa một chữ Suno > 150 ms là "mốc tạm"; phần trước ranh
  giới chỉ là chữ kéo dài của tiếng trước (`_held_into`) thì ranh giới là đầu chữ Suno, tiếng trước ngân tới đó (K6, bài
  thật 28/28); `looks_respelled` cảnh báo lời đổi chữ đưa nhầm vào `--loi`), `assets.py` (mã băm, vai, `check_sync`), `bokin_release.py` (bản duyệt
  BOKIN, chỉ đọc: đề xuất vai cả lời và mốc thực; `inside_release`), `create.py` (không tạo dự án trong bản duyệt; máy
  chủ lưu vào `karaoke/`).
- `bokin_karaoke/media/`: `probe.py` (ffprobe, giải mã), `sync.py` (tương quan chéo trên các cửa sổ 8 s có tiếng),
  `separate.py` (giọng = bản có giọng trừ nhạc đệm, FLAC 24-bit, chỉ khi chỗ chỉ có nhạc trừ ra im hẳn và nhạc không còn
  trong hiệu số; `tao` tự làm khi có `--co-giong` mà chưa có giọng, ghi `giong-tach.flac`; `--khong-tach-giong`).
- `bokin_karaoke/render/`: `video.py` (FFmpeg, đo chữ đã vẽ trên nền magenta, kiểm MP4), `package.py` (xuất trong thư
  mục tạm rồi đổi tên, không ghi đè; kiểm khớp hát mẫu trước khi dựng; xem thử, `warning_spots`, `preview_audio`: có
  giọng chỉ khi chuỗi kiểm khớp tới nhạc đệm đạt), `still.py` (ảnh xem mẫu).
- `bokin_karaoke/api/server.py`: máy chủ màn biên tập (FastAPI, chỉ 127.0.0.1; mã phiên trong `/#t=`, header
  `X-Bokin-Token`, GET media được `?t=`; kiểm Host, Origin; POST phải JSON; CSP chặt; chỉ trong thư mục `--goc`, khóa
  dự án dạng `"<số thứ tự gốc>/<đường dẫn tương đối>"`; một việc dựng một lúc). `bokin_karaoke/web/`: trang (chữ của
  người dùng chỉ vào DOM bằng `textContent`, không `innerHTML`; sửa gửi tuần tự theo revision, 409 thì tải lại).
- `bokin_karaoke/aligners/` (K4, chỉ đề xuất, không bao giờ tự nhận): `windows.py` (cửa sổ câu ≤ 25 s có ngữ cảnh,
  cộng gốc đúng một lần, câu không biết chỗ thì "thiếu" kèm lý do), `ctc.py` (Viterbi CTC numpy, không dùng
  `torchaudio.functional.forced_align`), `refine.py` (đuôi theo năng lượng giọng), `registry.py` (mô hình đã kiểm giấy phép:
  `KNOWN`, cấm `FORBIDDEN` CC BY-NC, chép vào thư mục mô hình với mã băm, `checked_by` bắt buộc), `worker.py` (chạy trong
  `.venv-ai`, tiến trình riêng), `run.py` (`propose`: `duoi` trong tiến trình, mô hình qua worker, giới hạn RAM theo
  `/proc`, tiếng < 40 ms bỏ, lệch > 150 ms ghi lý do, `_keep_order`: không chồng tiếng trong dòng; `_remove_lag`: độ
  trễ chung của mô hình đo trên mốc giữ nguyên trong cửa sổ, mỗi tiếng một giá trị (tiếng ở hai cửa sổ lấy trung vị;
  `n`, `rows`, `anchors`), trừ khi ≥ 20 tiếng và ≥ 20 ms; `trace`: từng tiếng gửi đi, thô / sau độ trễ / đặt vào câu /
  đưa ra; `windows.end_only`,
  `_shared_ends`: tiếng trước ranh giới "mốc tạm" (`timing.BOUNDARY_REASON`) chỉ đổi đuôi, đuôi không quá đầu tiếng sau
  kể cả sang câu; ghi `de-xuat/`; nhận đề xuất bỏ nhãn "mốc tạm" của tiếng),
  `bench.py` (`probe_segments`, `freeze_gold` chỉ tiếng đã khóa, chỉ đọc, mã băm; `measure`, `benchmark.csv` chỉ thêm
  dòng). Kết quả và quyết định: `docs/can-tu-dong.md`. `.venv-ai/`, `models/` không vào git.
- `core/reconcile.py` (K6, lệnh `doi-soat`): `ghi-chu.csv` (mục `kiem` của một bản, loại và việc: nghe/đọc/xem/kỹ
  thuật, không rõ thì `unknown`), `moc.csv` (mọi tiếng, đầu và đuôi, các bước M1 thô → lai, nhóm merged/entry/held/
  ordinary/missing, neo), theo mẫu của bộ đối soát kèm bài đánh giá ChatGPT; ra thư mục mới, dữ liệu bài thật ngoài git.
  `.github/workflows/windows.yml`: máy Windows của GitHub (không phải máy của chủ), bài tổng hợp, thư mục tên tiếng Việt
  (0.6.0, 21/12/2026: 118 đạt, 1 bỏ qua, `lo-thu`, `dung-thu` đạt). Trên Windows python.exe của venv là chương trình mồi
  chạy trình thông dịch thật làm tiến trình con: giới hạn RAM (`run._win_kb`) cộng cả cây tiến trình; `tests/fixtures`
  giữ nguyên byte (`.gitattributes`); CSV ghi bằng byte.
- `store.py` còn ghi `history/import.json.gz` (mốc nhập, M1, không bao giờ dọn), `history/log.jsonl` (giờ, bản, thao
  tác, `ops`) và `history/activity.jsonl` (`activity()`: phát, dừng, xem thử, rời/quay lại trang, việc nền; máy chủ nhận
  `POST /api/activity` chỉ các sự kiện trong `ACTIVITY`). `media/sync.py`: tương quan thấp (≥ 0,15) mà ≥ 4 cửa sổ cùng
  lệch trong 10 ms thì nhận.
- K7: `media/beats.py` (phách của nhạc đệm: onset phổ, tự tương quan ưu tiên 70 BPM, DP Ellis, `verdict`: ≥ 8 phách,
  `repeat` ≥ `REPEAT_MIN` (tiếng ồn có phách giả trên đỉnh: chặn ở đây), on_beat, đều; lệnh `phach`; `beats_source`
  `kind: auto` thì chấm báo vào tự đặt có mục "chấm báo vào theo phách máy dò: nghe kiểm"). `core/review.py` (duyệt
  theo câu: `line_hash` = tiếng, lời, mốc, chấm báo vào của câu, phách 8 s trước câu khi chấm tự động, mã băm nhạc đệm;
  `listen` ghi `line_hashes`; sửa thì chỉ câu đổi mã mở lại, câu nghe lại "Đúng" sau lời duyệt bài thì đóng; bản duyệt
  không có `line_hashes` thì cả bài như cũ; `song_cover`: lời duyệt cả bài còn hiệu lực tính cho câu không có kết quả
  riêng, kết quả riêng trên câu như hiện tại luôn thắng; `queue`, `summary`). `edit.py`: `review_line` (kết quả gắn `hash`; "Đúng"
  cần mọi tiếng có đầu), `nudge_line` (cả câu, tiếng trước chạm thì cắt đuôi, không dời tiếng khóa; tiếng chưa có
  đuôi giữ không đuôi), `restore_line` (`before_ai` ghi khi nhận đề xuất), `proposals_applied` (mô hình đã góp mốc).
  `core/rights.py` (`quyen.csv` theo mẫu, ở thư mục dự án/cha/ông, chỉ đọc; ngày theo múi giờ của dòng), `core/gates.py`
  (`evaluate`: ba cổng `xem_thu`, `giao`, `phat_hanh`, một hàm cho lệnh `cong`, trang, `xuat --cong`, `lo --cong`;
  mô hình `commercial_review_pending` của `registry` chặn phát hành tới khi bảng có dòng `model:<tên>`; `models_used`:
  `proposals_applied`, dự án nhận đề xuất trước K7 thì đọc tên trong lý do "máy đề xuất (M3 <tên>; ...)" của tiếng),
  `core/timelog.py` (`cong-doan`: thời gian theo công đoạn từ log và activity, cột theo mẫu `cong_doan.csv`). Trang:
  thẻ `#reviewCard` (phím G J D S M R . , C), `#gates`, `#expGate`. Bài thử `tests/test_k7.py`.
- K8 (0.6.1, lệnh `bo-thu mau|kiem|nhap|khoa|do`; 0.6.2 thêm `san-sang|xac-nhan`; hướng dẫn người thử
  `docs/dot-do.md`): `trials/setlist.py` (danh sách `danh-sach.csv` một dòng một lần hát, `COLUMNS` có `time_arm`; `check` chỉ đọc: thiếu tệp, URL/mã truy cập là lỗi và không chép giá
  trị; cùng bài ở hai nhóm theo `song_id`, mã băm tệp, mã băm tiếng sau giải mã 8 kHz (`_audio`, nhớ theo cỡ và giờ tệp),
  lời chung ≥ `SAME_LYRICS` cụm ba tiếng; tên chỉ cảnh báo; `--loai-tru` bài đã duyệt; pilot đúng 3, holdout ≥ 5; quyền
  qua `rights.need`; `make_projects`: `<mã>-may` (M1, `song` = song_id, recording_id) và `<mã>-chuan` (không mốc, dùng
  lại kiểm đồng bộ của `-may` qua `create_project(known_sync=)`) trong thư mục mới, làm trong `.tmp-*` rồi đổi tên;
  `bo-thu.json` chỉ đọc; `lock_config`: mã băm các tệp `PIPELINE` và `LIMITS`, `cau-hinh-khoa.json`), `trials/accuracy.py`
  (mốc chuẩn: khóa = clear, gõ không khóa = uncertain, chưa gõ = unlabelled; dự án chuẩn có mốc Suno, đề xuất máy thì
  bỏ; M1 từ `import.json.gz`, `duoi` qua `run.propose`, `ban-sua` = bản người sửa; tầng mốc từ `reconcile.marks`;
  `stats`: lệch có dấu, trung vị, P90, P95 (hạng làm tròn lên), mốc thiếu ở mẫu số, không mốc rõ = "chưa đo"; trung bình
  đều theo bài; holdout chỉ khi `config_state` cùng mã băm và chỉ cách đã khóa; ra `sai-so.csv`, `tong-hop.csv`,
  `cap.csv`, `nguoi.csv`, `cong_doan.csv`, `moc/<mã>.csv` (`audit.py moc` đọc được), `bao-cao.md`; `do.log.jsonl`).
  `trials/readiness.py` (0.6.2, `ready`: danh sách hay thư mục làm việc, chỉ đọc; mục `{ma, nhom, muc, ai: may|nguoi,
  trang_thai: dat|loi|cho|khong|canh_bao, noi_dung, cach_xu_ly}`; mã ghi chú của `setlist.check` (`notes`, `code`) sang
  `FIX`; `STOPS`: pilot ≠ 3 chặn ở đây dù `kiem` chỉ cảnh báo; quyền = `rights.need(..., "internal_preview")` bắt buộc;
  `moc_chuan`: `gold_by` có và khác `operator`; `time_arm` (`setlist.ARMS` M1/moi) bắt buộc cho holdout, cả hai cách,
  mỗi người cả hai; `xac-nhan.csv` chỉ đọc, `ma_bam` = `row_key`/`set_keys` (đổi tệp, phân công thì xác nhận cũ thành
  chờ); thư mục làm việc: `assets.verify`, mốc chuẩn khóa, `_machine_made`, trùng M1 tới `COPIED_MS`, `method_of` theo
  `time_arm`, `config_state`; `write` ra thư mục mới `san-sang.md|csv|json`). `accuracy` `nguoi.csv` có `nguoi_sua`,
  `cach_giao`, `cach_thuc_te`.
  `testing/trial_set.py`: 8 bài tổng hợp (câu của hai bài thử, 4 câu mỗi bài, `synth.make(lyrics=, intro_bars=,
  lean=)`; NV-A, NV-B sửa, NV-C gõ chuẩn, `time_arm` M1 ×2 / moi ×3), `tap` thay người gõ (đáp án ± jitter),
  `write_rights`, `answer_all` (quyền và xác nhận giả). Bài thử `tests/test_k8.py` (~70 s; sẵn sàng: so ảnh chụp cây tệp
  trước/sau, không đổi gì).
- K9 (0.7.0): `render/overlay.py` (`chu_trong_suot.mov`, `xuat --mov-trong-suot`, ProRes 4444, alpha straight): vẽ chữ
  hai lần trên nền đen và trắng rồi so (alpha = 255 - (trắng - đen), màu = đen / alpha). Không dùng `ass=alpha=1` (bình
  phương alpha chỗ nửa trong), không vẽ `ass` trên RGB (FFmpeg 9 ra màu tối, trắng 235), không dùng lọc `unpremultiply`
  hai đầu vào (FFmpeg 9 không làm gì; dùng bảng `lut2`); đã so hai bản FFmpeg 6.1 và 9.0. `verify_overlay`: một luồng, số
  khung, giải mã, so điểm ảnh đặc với `karaoke.mp4` ở -2..+2 khung (cộng năm chỗ lại; không có chỗ so là lỗi). Phép so
  này lộ ra lỗi cũ: bài có logo trên FFmpeg 9, chữ `karaoke.mp4` bị tối vì `overlay` để lại hình RGB; nay về `yuv420p` trước
  `ass` (ảnh xem mẫu cũng vẽ trên YUV). `package.write_srt` (`lyrics.srt`, CRLF, luôn có). Song
  ca: `text.ROLES`, `role_of`, dấu vai trong lời (`ParsedLine.role`); `layout.role_colours` (mẫu `duet`, kênh `colors.male|
  female|both`; bè theo cùng hát; None = màu thường); `ass.py` ghi `\1c\2c` chỉ ở dòng có vai: dòng đơn ca giống từng
  byte như trước; `edit.op_set_role` không phải thao tác mốc: `timing_revision`, `line_hash` (luôn ghi `role: solo`), lời
  duyệt giữ nguyên, cả khi hoàn tác. Lệnh `vai`. Hai câu khác lời cùng lúc chưa làm được. Bài thử `tests/test_k9.py`
  (~2 phút), trang `tests/e2e_duet.js`.
  0.7.1: `media/stop.py` (`stop_process`, `remove`): FFmpeg trên PATH của Windows có thể là chương trình mồi (Chocolatey);
  dừng thì `taskkill /T` cả cây rồi xóa thư mục tạm, thử lại tới 10 giây. Mọi chỗ tắt FFmpeg phải qua đây.
- `bokin_karaoke/jobs/batch.py` (K5): lô là thư mục (`lo.db` SQLite có `meta.schema`, `lo.log`, `log/viec-N-lan-M.log`,
  `khoa/`); một cửa sổ chạy mỗi lô (khóa `lo.lock`), mỗi việc một tiến trình (`python -m bokin_karaoke.jobs.batch _viec
  <lô> <số> <lần>`) giữ khóa riêng của việc: khôi phục đợi việc còn sống, xếp lại việc đã chết và xóa `.tmp-*-lo<số>`;
  việc nhớ `project_id` (thư mục giờ là bài khác thì lỗi). `chay-lai` chỉ việc lỗi/hủy. `testing/batch_trial.py`: lệnh
  `lo-thu`. `pack.py`: `dong-goi` (giấy phép các thư viện `RUNTIME` kéo theo, chỉ nhận `ALLOWED`; tệp theo `git
  ls-files` trừ `LEFT_OUT`; từ chối trọng số, tệp > 50 MB, khóa, phông thiếu giấy phép; `GIAY-PHEP.md`, `goi.json`,
  `requirements-khoa.txt` đúng phiên bản đã kiểm).
  Bàn giao, nâng cấp: `docs/ban-giao.md`.
- `bokin_karaoke/testing/synth.py`: bài thử tổng hợp có đáp án (lời tự viết; `variant` 2 là bài thứ hai;
  `make_release` dựng bản duyệt giả; `spoken=True` giọng đọc espeak-ng cho K4). `trial.py`: lệnh `dung-thu` (K3, bài A–D, `bien-ban.md`).
- `templates/`: `moon-v1` (như bộ mẫu), `tv-blue-v1`.
- `tests/fixtures/starter/`: bộ mẫu của chủ (bản sao, kiểm thử độc lập; không sửa).

## Kiểm tra
- `.venv/bin/python -m pytest -q` (cần FFmpeg có libass, libx264, aac; bài trang cần Node + Playwright,
  `NODE_PATH=$(npm root -g)` nếu Playwright cài toàn cục).
- Chấm màu bộ mẫu: `python tests/fixtures/starter/check_video.py <karaoke.mp4>` (chỉ cho đúng Bến đò trăng, mẫu moon-v1).
- Máy phiên làm việc: Linux 4 CPU, không GPU. Mô hình K4 (whisper base/small, dragonSwing) tải được qua mạng của môi
  trường (openaipublic.azureedge.net, huggingface.co, us.aws.cdn.hf.co); `.venv-ai` cài torch từ PyPI (download.pytorch.org
  bị chặn). Không commit tệp mô hình.

## Nhánh
- Phát triển trên nhánh được giao cho phiên; chưa có `main`.
