# TEST PLAN – MOVIE TRANSLATOR v2.0

## 1. Smoke test sau cài đặt

- [ ] `run_web.bat` mở app tại 127.0.0.1:8765.
- [ ] `/api/health` trả database ok.
- [ ] FFmpeg được nhận diện.
- [ ] Ollama/model được nhận diện.
- [ ] Dashboard tải được.
- [ ] Tạo và xem lại một dự án.

## 2. Rights Gate

| ID | Kịch bản | Kết quả mong đợi |
|---|---|---|
| RG-01 | Dự án A không có giấy phép | Chặn chạy dịch |
| RG-02 | Giấy phép pending | Chặn chạy dịch |
| RG-03 | Giấy phép rejected | Chặn chạy dịch |
| RG-04 | Thiếu quyền thương mại | Chặn |
| RG-05 | Thiếu quyền dịch/chỉnh sửa/lồng tiếng | Chặn |
| RG-06 | Giấy phép hết hạn | Chặn |
| RG-07 | Platform không nằm trong allowed_platforms | Chặn tạo publication |
| RG-08 | Giấy phép đủ điều kiện và đã duyệt | Cho phép qua Rights Gate |

## 3. Pipeline A

- [ ] Upload MP4/MKV hợp lệ.
- [ ] Từ chối file không phải video.
- [ ] Tách audio WAV bằng FFmpeg.
- [ ] Whisper trả timestamp và tiếng Trung.
- [ ] Ollama dịch đủ số segment.
- [ ] SRT/TXT/JSON được tạo UTF-8.
- [ ] Job chuyển completed hoặc failed, có thông báo.
- [ ] Render phụ đề khi project được duyệt cuối.

## 4. Pipeline B

- [ ] Tạo project original_creation.
- [ ] Ollama tạo script.
- [ ] Lưu nhiều phiên bản script.
- [ ] Upload ảnh/âm thanh hợp lệ.
- [ ] Từ chối định dạng không cho phép.
- [ ] Moderation yêu cầu review tài sản.
- [ ] Render chỉ chạy sau duyệt cuối và xác nhận quyền tài sản.

## 5. Moderation / Human approval

- [ ] Project không có report không được approve.
- [ ] Report REJECT không được approve.
- [ ] Project A không có Rights Gate không được approve.
- [ ] Project B có nhắc nhở asset rights.
- [ ] Audit log ghi lại thao tác quan trọng.

## 6. Data & recovery

- [ ] Database được tạo tự động.
- [ ] Dự án và file còn sau khi restart.
- [ ] Job đang chạy khi tắt app được đánh dấu failed khi mở lại.
- [ ] Backup database và data folder.
- [ ] Khôi phục trên bản sao thử nghiệm.

## 7. Điều kiện nghiệm thu MVP

- Tạo được hai loại dự án.
- Rights Gate chặn Pipeline A khi thiếu giấy phép.
- Pipeline A chạy được Whisper + Ollama khi môi trường được cài.
- Pipeline B tạo được kịch bản và render slideshow từ tài sản được phép.
- Có moderation report và human approval.
- Có lịch publication thủ công và nhập analytics.

Lưu ý: test tự động trong gói chỉ kiểm tra logic đơn vị; end-to-end phải thực hiện trên máy Windows có FFmpeg, Ollama, model Whisper và Piper (nếu dùng).
