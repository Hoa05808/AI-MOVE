# Changelog

## v2.0.0 – MVP business workflow

- Thêm SQLite/SQLAlchemy database.
- Thêm project manager cho hai workflow.
- Thêm Source Manager và Rights Manager với quyền thương mại/dịch/chỉnh sửa/lồng tiếng/nền tảng/thời hạn.
- Thêm Rights Gate chặn Pipeline A khi hồ sơ không hợp lệ hoặc chưa xác minh.
- Tích hợp Whisper + Ollama/Qwen cho dịch Trung–Việt.
- Thêm tạo kịch bản mới qua Ollama.
- Thêm Piper TTS tùy chọn.
- Thêm render phụ đề bằng FFmpeg và slideshow từ ảnh/âm thanh.
- Thêm moderation report, duyệt cuối và audit log.
- Thêm quản lý kênh, lịch đăng thủ công và analytics nhập tay.
- Thêm tài liệu người dùng, kỹ thuật, database, API, kiểm thử, quyền sử dụng và kế hoạch kinh doanh.

## Known limitations

- Chưa có auto-publishing API.
- Chưa có OCR/scene detection nâng cao.
- Chưa có trình biên tập phụ đề timeline.
- Piper cần cài binary/model riêng.
- Moderation là rule-based MVP, không thay thế kiểm duyệt chuyên nghiệp.
- Chưa có đăng nhập và phân quyền nhiều người dùng.
