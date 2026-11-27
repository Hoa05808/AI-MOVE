# THIẾT KẾ KỸ THUẬT v2.0

## 1. Mục tiêu

Xây dựng một ứng dụng Windows local/hybrid cho quản lý sản xuất video với hai workflow: `licensed_dubbing` và `original_creation`. Các module chia lớp nhưng đóng gói trong một FastAPI app để dễ triển khai trên một máy.

## 2. Kiến trúc

- Presentation: HTML/CSS/JavaScript trong `app/static/index.html`.
- API: FastAPI trong `app/main.py`, tài liệu OpenAPI tại `/api/docs`.
- Domain: SQLAlchemy models trong `app/database.py`.
- Core: cấu hình, quyền, Ollama client, thread worker queue.
- Modules: media/FFmpeg, AI media/Whisper/Qwen, moderation.
- Storage: SQLite + file system trong `data/`.

## 3. Hai workflow

### A. Licensed dubbing

`Project → Source → License submitted → Human verification → Rights Gate → Upload source → Extract audio → Whisper → Qwen translation → SRT/TXT/JSON → Optional Piper TTS → Moderation → Human approval → FFmpeg subtitle render → Publication plan`.

Rights Gate kiểm tra giấy phép ở trạng thái approved, quyền thương mại/dịch/chỉnh sửa/lồng tiếng, file bằng chứng đính kèm, lãnh thổ, thời hạn và nền tảng được phép. Bản MVP kiểm tra nền tảng cụ thể ở bước tạo publication.

### B. Original creation

`Project → Research URL/notes → Qwen script generation → Human edit → Upload cleared images/audio → Moderation → Human approval + asset-rights confirmation → FFmpeg slideshow render → Publication plan`.

Nguồn tham khảo chỉ được dùng để nghiên cứu chủ đề/xu hướng. Không tái sử dụng footage, dialogue, soundtrack, subtitle hoặc hình ảnh không có quyền.

#### Dây chuyền sản xuất tuần tự

`Video tham khảo → Agent 1 (Whisper và rút mô-típ) → Agent 2 (series bible/kịch bản mới) → Agent 3 (storyboard/lời dẫn) → Agent 4 (Piper, SRT, slideshow từ ảnh người dùng) → Agent 5 (moderation) → người dùng xem/tải bản nháp và duyệt cuối`.

Các agent chạy tuần tự trong worker đơn, trạng thái từng bước được lưu trong `data/projects/<code>/production/pipeline_status.json`. Video nguồn chỉ dùng cho phân tích âm thanh, không được đưa vào renderer Pipeline B. Renderer hiện là slideshow ảnh và một giọng Piper đã cấu hình; chưa tích hợp sinh ảnh/video AI hoặc nhiều giọng nhân vật.

## 4. Job processing

Các tác vụ dài dùng `ThreadPoolExecutor(max_workers=1)`. Job được lưu trong database với status `queued/running/completed/failed`. Khi app khởi động, job còn queued/running được đánh dấu failed để người dùng chạy lại. Bản hiện tại không có retry tự động và không đảm bảo resume từ checkpoint.

## 5. AI components

- Whisper: Faster-Whisper, ngôn ngữ `zh`, mặc định small/cpu/int8.
- Translation/script: Ollama API, model mặc định qwen2.5:3b.
- TTS: Piper CLI tùy chọn, model do người dùng cài.
- Moderation: rule checks đơn giản; cảnh báo từ khóa và trạng thái giấy phép. Không phải mô hình phân loại hình ảnh/video chuyên dụng.

## 6. Quy tắc quyền và phê duyệt

- Chỉ người quản trị được quyền thực tế mới được xác minh hồ sơ giấy phép.
- `licensed_dubbing` không thể chạy dịch nếu Rights Gate chưa đạt.
- Project phải có báo cáo moderation mới được approve.
- REJECT không thể approve.
- Publication chỉ được tạo từ project đã approve; Pipeline A phải có quyền trên nền tảng đích.
- `original_creation` vẫn cần người kiểm tra quyền của từng tài sản trước khi render.

Lưu ý: phiên bản MVP chưa có đăng nhập, nên chỉ chạy local và không chia sẻ máy với người không tin cậy. Nút xác minh giấy phép là thao tác của chủ máy; không thay thế xác minh pháp lý độc lập.

## 7. Cấu trúc module

- `app/main.py`: API và orchestration.
- `app/database.py`: ORM, SQLite bootstrap.
- `app/core/security.py`: Rights Gate.
- `app/core/ollama.py`: giao tiếp Ollama.
- `app/core/queue.py`: worker pool.
- `app/modules/ai_media.py`: Whisper, Qwen, SRT, script.
- `app/modules/media.py`: FFmpeg extract/render.
- `app/modules/moderation.py`: rules engine.
- `app/static/index.html`: dashboard.

## 8. Giới hạn v2.0 MVP

1. Chưa có editor phụ đề theo từng câu trong trình duyệt; sửa SRT bằng phần mềm văn bản/video bên ngoài.
2. TTS tạo một track giọng đọc, chưa đồng bộ time-stretch từng câu với nhân vật hoặc lip-sync.
3. Pipeline B render slideshow từ ảnh, chưa tạo video chuyển động bằng diffusion/text-to-video.
4. OCR và phân tích cảnh video chưa được tích hợp.
5. Chưa tự động đăng mạng xã hội; chỉ lập kế hoạch và nhập analytics thủ công.
6. Chưa có xác thực đa người dùng, phân quyền RBAC, encryption-at-rest hoặc cloud sync.
7. Moderation chưa đủ để tự động kết luận tính hợp pháp, mức độ an toàn hay eligibility kiếm tiền.

## 9. Mở rộng phiên bản tiếp theo

- V2.1: Subtitle editor, segment TTS, timeline sync, waveform.
- V2.2: OCR/scene analysis, moderation classifier và review queue nâng cao.
- V2.3: OAuth/API chính thức cho nền tảng có hỗ trợ, publish status, token vault.
- V3: PostgreSQL, Redis/Celery, multi-user authentication, role permissions, backup/restore UI.

## 10. Hiệu năng

Với RAM 16GB, chỉ chạy một job Whisper và một model Ollama nhỏ. Nếu RAM thiếu, chuyển Whisper `base`, đóng các ứng dụng nặng và xử lý video theo lô nhỏ. Dữ liệu video nên đặt trên SSD. Giữ ít nhất 20GB dung lượng trống cho model và render.
