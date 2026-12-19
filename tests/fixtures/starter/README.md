# BOKIN Karaoke Studio · Bộ khởi động

**Dành cho chủ dự án.** Mở video trong thư mục reference trước. Đoạn 32 giây có hai lượt vào, dừng giữa câu, nhạc dạo và một tiếng ngân cuối 3,3 giây. Lời và nhạc tổng hợp được làm riêng để thử. Bản này không có giọng người. Hãy xem độ dễ đọc và cách chuyển màu. Muốn đánh giá căn tự động cần bài thật có giọng và mốc chuẩn độc lập.

## Giao cho Claude Code

Giải nén toàn bộ vào một thư mục riêng, mở thư mục đó trong một phiên Claude Code mới, dán đoạn sau.

> Đọc README.md và BOKIN_Karaoke_Giao_viec_Claude.md. Hãy bắt đầu triển khai BOKIN Karaoke Studio ngay theo mục 1 và 7. Chạy bộ kiểm thử, dựng lại mẫu và đối chiếu kết quả. Giữ bộ mẫu này làm kiểm thử độc lập. Tạo ứng dụng riêng, không thay đổi repo và môi trường phối nhạc BOKIN. Ưu tiên làm xong K0–K3, trước hết xuất được video có chữ chạy từng tiếng, sau đó làm giao diện cho nhân viên tự căn, sửa và xuất lại. Thiếu nhạc thật thì tiếp tục với mẫu và báo rõ điều gì chưa kiểm chứng. Chỉ dùng mô hình đã xác minh quyền sử dụng. Gửi lệnh chạy, đường dẫn video và kết quả thật sau mỗi mốc.

## Chạy phần tham chiếu

Dùng Python 3.11 trở lên và FFmpeg có bộ lọc ass với libass, bộ mã hóa libx264 và AAC, có ffprobe trên PATH. Gói không chứa FFmpeg hay mô hình. Mã thử chỉ dùng thư viện chuẩn Python. Trên Linux có thể thay python bằng python3. Chạy từ thư mục có README này.

    python -m unittest discover -s tests -v
    python karaoke_demo.py --ass-only
    python karaoke_demo.py
    python check_video.py
    python score_timing.py example/demo.json example/shift_200ms.json

Mỗi lần dựng tạo thư mục mới trong runs. Lệnh check_video.py tự lấy bản MP4 mới nhất hoặc nhận đường dẫn tệp. Chỉ dùng phép thử màu này với đúng mẫu gốc, màu và kích thước hiện tại. Tệp reference/check_video.json lưu kết quả của bản đối chiếu. Mã băm video do các máy khác nhau dựng có thể khác.

Lệnh cuối dùng một ví dụ cố tình dịch trễ 200 ms. Kết quả đúng là đủ 24/24 tiếng và trung vị sai số đầu tiếng bằng +200 ms. Đây là phép kiểm công cụ đo. Khi dùng dữ liệu thật, giữ cùng project_id, duration_ms, timebase và ID từng lần hát giữa bản người nghe đánh dấu và dự đoán. Xác minh hash âm thanh trước khi đo. Không đánh giá tự động bằng cách so file với chính nó.

## Các tệp chính

| Tệp hoặc thư mục | Dùng để làm gì |
|---|---|
| BOKIN_Karaoke_Giao_viec_Claude.md | Các dự án nguồn mở, giấy phép, luồng sản xuất, dữ liệu, sáu mốc và 14 ca kiểm thử dự kiến cho ứng dụng. |
| example/demo.json và loi.txt | Dữ liệu mẫu với 4 dòng và 24 tiếng. Tệp nguồn cho phần chạy màu là JSON. |
| example/shift_200ms.json và benchmark_template.csv | Kiểm bộ chấm điểm và bảng trống để ghi số đo thực. |
| media/dem.wav và nen.mp4 | Nhạc đệm thử tổng hợp 32 giây và cảnh nền minh họa động 8 giây lặp 4 lần. |
| fonts và NOTICE_Noto.txt | Font Noto kèm thông báo giấy phép. |
| karaoke_demo.py | Kiểm tra dữ liệu mẫu đã đủ mốc, xuất ASS và MP4, kiểm tra luồng hình tiếng, giải mã toàn bộ file. |
| check_video.py | Lấy mẫu 22 khung hình và kiểm tra chuyển màu ở từng hàng. |
| score_timing.py | So sánh mốc theo ID trên dữ liệu đơn ca, báo mốc thiếu, chữ khác, đảo thứ tự, chồng mốc và độ lệch. |
| tests | 13 ca kiểm thử tự động của phần tham chiếu. |
| reference | Video dựng sẵn, ASS, bản chụp dữ liệu, kết quả kiểm tra, kết quả chấm ví dụ lệch 200 ms. |
| SHA256SUMS.txt | Mã kiểm tra các tệp trong gói. |

## Phạm vi đã thử

Mẫu minh họa đơn ca theo bố cục cố định với đúng tệp đệm PCM stereo 48 kHz, nền 16:9, thời gian đặt tay và phông đã kèm. Thử trên Linux. Trình dựng mẫu chưa tự ngắt dòng dài, chưa nhập kho bài thật, chưa có UI, bộ căn giọng, tự chọn nền hoặc hệ thống xuất hàng loạt. Những chức năng này thuộc kế hoạch triển khai. Dùng bản sao dự án để thử dữ liệu khác. Không sửa trực tiếp tệp tham chiếu nếu còn cần đối chiếu.
