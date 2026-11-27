# Movie Translator Business System v2.0

Ứng dụng desktop-local chạy trên Windows 11, quản lý hai quy trình nội dung:

- **Pipeline A – Licensed Dubbing:** nhận hồ sơ quyền, xác minh thủ công, tải video đã được phép sử dụng, nhận dạng tiếng Trung bằng Faster-Whisper, dịch bằng Ollama/Qwen, xuất SRT/TXT/JSON, tạo giọng Piper nếu cấu hình và render phụ đề bằng FFmpeg.
- **Pipeline B – Original Creation:** lưu ý tưởng nghiên cứu, dùng Ollama tạo kịch bản mới, tải ảnh/âm thanh do người dùng sở hữu hoặc có quyền sử dụng, tạo giọng đọc Piper và dựng slideshow bằng FFmpeg.
- **Business:** dự án, quyền sử dụng, kiểm duyệt, duyệt cuối, kênh, lịch xuất bản thủ công và nhập số liệu analytics.

### Studio series lấy cảm hứng ở mức khái quát

Trong dự án `original_creation`, mục **Dự án** có thể nhận tối đa 20 tập phim tham khảo, trích xuất tiếng bằng FFmpeg/Whisper, phân tích nhịp kể và mô-típ bằng Ollama, rồi tạo hồ sơ series mới và kịch bản từng tập. Video tham khảo chỉ dùng ở bước phân tích; việc dựng bản mới dùng riêng ảnh/âm thanh bạn tải lên ở Pipeline B. Nên đọc và biên tập hồ sơ/kịch bản trước khi tạo bản dựng.

Nút **Chạy 5 agent lần lượt** tự điều phối phân tích → sáng tác kịch bản mới → chia cảnh → Piper lồng tiếng và FFmpeg dựng bản nháp có phụ đề → kiểm duyệt. Khi xong, xem video ngay trong giao diện hoặc tải bản nháp xuống; báo cáo và các nút duyệt cuối vẫn nằm ở chi tiết dự án. Trước khi chạy cần tải ảnh bối cảnh bạn có quyền sử dụng vào tài sản dự án và cấu hình Piper.

Đây là dây chuyền hỗ trợ sáng tác và tạo kịch bản. Bản hiện tại chưa tự sinh footage video AI, chưa có giọng riêng cho từng nhân vật và bản dựng Pipeline B vẫn là slideshow từ ảnh/âm thanh đã tải lên. Phân tích nhiều tập có thể mất nhiều thời gian, nhất là khi Whisper chạy trên CPU.

## Cài nhanh

1. Windows 11 64-bit, Python 3.11 x64.
2. Cài FFmpeg và thêm thư mục `bin` vào PATH (cần cả `ffmpeg` và `ffprobe`).
3. Cài Ollama, mở Ollama rồi chạy `ollama pull qwen2.5:3b`.
4. Giải nén project, chạy `install.bat`.
5. Chạy `run_web.bat`, mở `http://127.0.0.1:8765`.
6. Xem `docs/USER_GUIDE_VI.md` để thiết lập AI, Piper TTS và các quy trình.

## Lưu ý phạm vi bản bàn giao

Đây là **MVP v2 chạy được với các chức năng lõi**, không phải một sản phẩm thương mại đã được kiểm thử trên máy Windows của người dùng. Các chức năng phụ thuộc môi trường (Whisper, Ollama, Piper, FFmpeg) cần cài đúng theo hướng dẫn. TTS Piper là tùy chọn; cần tự cài binary và model giọng Việt tương thích. Bản này chưa có tích hợp tự động đăng Facebook/TikTok/YouTube, chưa có mô hình text-to-video, chưa có OCR hoàn chỉnh hoặc hệ thống xác thực đa người dùng. Đăng bài hiện được quản lý thủ công và lưu lịch sử trong database.

## Bảo mật

- Backend mặc định chỉ bind `127.0.0.1`; không mở port ra Internet/LAN.
- Không lưu API key trong source code. Nếu dùng API ngoài, đặt secret trong `.env` và không chia sẻ file này.
- Database và file dự án nằm trong `data/`; sao lưu định kỳ.
- Người dùng chịu trách nhiệm xác minh giấy phép và quyền đối với mọi video, hình ảnh, nhạc, font, giọng nói và tài sản.

## Tài liệu

- `docs/USER_GUIDE_VI.md` – hướng dẫn người dùng
- `docs/TECHNICAL_DESIGN_VI.md` – kiến trúc và luồng xử lý
- `docs/DATABASE_SCHEMA_VI.md` – database và quan hệ
- `docs/API_REFERENCE_VI.md` – API
- `docs/TEST_PLAN_VI.md` – kiểm thử
- `docs/BUSINESS_PLAN_VI.md` – kế hoạch vận hành/kinh doanh
- `docs/RIGHTS_CHECKLIST_VI.md` – checklist quyền sử dụng
