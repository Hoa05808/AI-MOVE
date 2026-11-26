# API REFERENCE – v2.0

Base URL: `http://127.0.0.1:8765`. Swagger UI: `/api/docs`. JSON request body trừ các endpoint upload.

| Method | Endpoint | Mục đích |
|---|---|---|
| GET | `/api/health` | Trạng thái DB/FFmpeg/Ollama/Piper |
| GET | `/api/dashboard` | Số liệu dashboard |
| GET | `/api/projects` | Danh sách dự án |
| POST | `/api/projects` | Tạo dự án |
| GET | `/api/projects/{id}` | Chi tiết dự án |
| POST | `/api/projects/{id}/source` | Lưu URL/nguồn tham khảo |
| POST | `/api/projects/{id}/license` | Gửi hồ sơ quyền (multipart) |
| GET | `/api/licenses/{id}/document` | Tải giấy tờ đã đính kèm |
| POST | `/api/licenses/{id}/verify` | Người quản trị xác minh giấy phép |
| POST | `/api/projects/{id}/upload-source` | Upload video (multipart) |
| POST | `/api/projects/{id}/transcribe-translate` | Whisper + Qwen cho Pipeline A |
| POST | `/api/projects/{id}/generate-script` | Sinh kịch bản Pipeline B |
| POST | `/api/projects/{id}/scripts` | Lưu kịch bản chỉnh sửa |
| GET | `/api/projects/{id}/subtitle` | Lấy SRT để sửa |
| PUT | `/api/projects/{id}/subtitle` | Lưu SRT đã sửa |
| POST | `/api/projects/{id}/tts` | Tạo track Piper TTS |
| GET | `/api/projects/{id}/files/voice` | Tải voice WAV |
| POST | `/api/projects/{id}/asset-rights` | Ghi nhận xác nhận quyền tài sản Pipeline B |
| POST | `/api/projects/{id}/moderate` | Chạy moderation |
| POST | `/api/projects/{id}/approve` | Duyệt cuối |
| POST | `/api/projects/{id}/reject` | Từ chối |
| POST | `/api/projects/{id}/render-licensed` | Render phụ đề Pipeline A |
| POST | `/api/projects/{id}/assets` | Upload ảnh/âm thanh Pipeline B |
| POST | `/api/projects/{id}/render-original` | Render slideshow Pipeline B |
| GET | `/api/jobs` | Danh sách job |
| GET | `/api/jobs/{id}` | Trạng thái job |
| GET | `/api/jobs/{id}/download` | Tải kết quả job |
| GET | `/api/channels` | Danh sách kênh |
| POST | `/api/publications` | Tạo lịch đăng thủ công |
| GET | `/api/publications` | Lịch sử publication |
| POST | `/api/analytics` | Nhập số liệu ngày |
| GET | `/api/analytics/summary` | Tổng hợp analytics |

## Ví dụ tạo dự án

```json
{
  "title": "Video thử nghiệm 01",
  "workflow_type": "original_creation",
  "description": "Chủ đề câu chuyện độc lập"
}
```

`workflow_type` nhận `licensed_dubbing` hoặc `original_creation`.

## Ví dụ tạo kịch bản

```json
{
  "topic": "Một câu chuyện về lòng tin trong gia đình",
  "style": "kể chuyện cảm xúc, có nút thắt",
  "duration_minutes": 3,
  "extra": "Đối tượng khán giả trưởng thành"
}
```

## Ví dụ moderation

```json
{
  "platform": "facebook"
}
```

## Ví dụ duyệt cuối

```json
{
  "approved": true,
  "notes": "Đã kiểm tra giấy phép và bản render"
}
```

## Ví dụ tạo publication

```json
{
  "project_id": 1,
  "channel_id": 1,
  "notes": "Dự kiến đăng 20:00"
}
```

API không tự đăng bài. Nó chỉ tạo bản ghi lịch đăng; người dùng đăng qua ứng dụng chính thức hoặc tích hợp API hợp lệ sau này.
