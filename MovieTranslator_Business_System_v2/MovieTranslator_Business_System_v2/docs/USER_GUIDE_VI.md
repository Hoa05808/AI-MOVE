# HƯỚNG DẪN SỬ DỤNG – MOVIE TRANSLATOR BUSINESS SYSTEM v2

## 1. Yêu cầu máy tính

- Windows 11 64-bit.
- Python 3.11 x64.
- RAM 16GB là mức khởi đầu; xử lý nhanh hơn nếu có GPU NVIDIA tương thích, nhưng cấu hình mặc định dùng CPU.
- Dung lượng trống: nên có ít nhất 20–30GB để chứa video, audio, model và file render.
- Kết nối Internet chỉ cần khi tải phần mềm/model hoặc dùng dịch vụ online; Ollama và Whisper có thể chạy local sau khi tải model.

## 2. Cài đặt phần mềm

### Bước 1 – Python

Tải Python 3.11 x64 từ trang chính thức `https://www.python.org/downloads/`. Khi cài, đánh dấu **Add Python to PATH**. Mở CMD và chạy:

```bat
py -3.11 --version
```

### Bước 2 – FFmpeg

Cài bản Windows build đáng tin cậy của FFmpeg. Thêm thư mục `bin` chứa `ffmpeg.exe` và `ffprobe.exe` vào biến môi trường PATH. Mở CMD mới:

```bat
ffmpeg -version
ffprobe -version
```

Cả hai lệnh phải hiện phiên bản.

### Bước 3 – Ollama và mô hình dịch

Cài Ollama từ `https://ollama.com/`. Mở CMD:

```bat
ollama pull qwen2.5:3b
ollama list
```

Giữ Ollama chạy nền. Mặc định app gọi `http://127.0.0.1:11434`.

### Bước 4 – Cài Movie Translator

1. Giải nén ZIP vào thư mục dễ nhớ, ví dụ `D:\AI\MovieTranslator_Business_System_v2`.
2. Chạy `install.bat` bằng tài khoản Windows thông thường.
3. Nếu `.env` chưa tồn tại, file được tạo từ `.env.example`.
4. Chạy `run_web.bat`.
5. Trình duyệt mở `http://127.0.0.1:8765`.

Nếu cài `faster-whisper` thất bại do thiếu runtime hoặc môi trường, đọc lỗi trong CMD, cập nhật Microsoft Visual C++ Redistributable x64 rồi chạy lại `pip install faster-whisper` trong môi trường `.venv`.

## 3. Cấu hình .env

Đóng ứng dụng trước khi sửa `.env`. Các thiết lập chính:

```ini
OLLAMA_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:3b
WHISPER_MODEL=small
WHISPER_DEVICE=cpu
WHISPER_COMPUTE_TYPE=int8
```

RAM 16GB: bắt đầu với `small`, CPU, `int8`. Nếu quá chậm hoặc thiếu RAM, thử `base`. Không tăng nhiều worker AI đồng thời.

## 4. Pipeline A – Dịch phim được cấp quyền

1. Vào **Tạo dự án** → chọn **A – Dịch/lồng tiếng phim được cấp quyền**.
2. Trong chi tiết dự án, thêm URL Douyin hoặc thông tin nguồn.
3. Gửi hồ sơ giấy phép: chủ sở hữu, file bằng chứng (PDF/JPG/PNG/DOCX), quyền thương mại, quyền dịch, chỉnh sửa, lồng tiếng, nền tảng, lãnh thổ, ngày hiệu lực và hết hạn. Không thể xác minh hợp lệ nếu thiếu file bằng chứng.
4. Người quản trị kiểm tra hợp đồng gốc và bấm **Xác minh hợp lệ** hoặc **Từ chối hồ sơ**. Không bấm xác minh chỉ dựa trên lời khai của người tải file.
5. Chỉ khi giấy phép được xác minh và bao gồm quyền cần thiết, tải file video nguồn lên.
6. Bấm **Nhận dạng + dịch Trung–Việt**. Whisper sẽ nhận dạng lời nói, Qwen dịch và app xuất `subtitle_vi.srt`, `transcript_vi.txt`, `transcript.json` trong thư mục dự án.
7. Dùng khung **Biên tập phụ đề SRT** trong giao diện để tải, chỉnh sửa và lưu phụ đề; vẫn nên rà soát timestamp, tên riêng, xưng hô và câu thiếu.
8. Nếu cài Piper, bấm **Tạo giọng đọc Piper**. Kiểm tra âm thanh và đồng bộ thủ công trước khi phát hành. Bản TTS tạo một track đọc tổng thể, không tự động khớp chính xác từng câu thoại như phòng thu lồng tiếng.
9. Chạy kiểm duyệt, sửa các lỗi, người có thẩm quyền duyệt cuối.
10. Bấm **Render video có phụ đề** để FFmpeg tạo video phụ đề cứng.
11. Tạo lịch đăng cho kênh được cấp quyền. Phiên bản này không tự động đăng bài.

### Giấy phép cần kiểm tra

Đọc `RIGHTS_CHECKLIST_VI.md`. Đặc biệt xác nhận quyền phân phối tại Việt Nam, quyền biên tập/dịch/lồng tiếng, quyền khai thác thương mại, quyền dùng âm nhạc và diễn xuất, quyền trên từng nền tảng, thời hạn và lãnh thổ.

## 5. Pipeline B – Nghiên cứu và sáng tạo nội dung mới

1. Tạo dự án loại **B – Sáng tạo video mới từ nghiên cứu**.
2. Lưu URL Douyin và ghi chú chủ đề/xu hướng. Không tải hoặc đưa cảnh phim/lời thoại/âm thanh không có quyền vào tài sản dựng.
3. Nhập chủ đề và bấm **AI tạo kịch bản mới**. Kịch bản được tạo bởi Qwen thông qua Ollama.
4. Rà soát nội dung, tính độc lập, thông tin thực tế, tên nhân vật, rủi ro quyền tác giả và các tài liệu tham khảo.
5. Tải ảnh và/hoặc âm thanh mà bạn sở hữu hoặc được cấp quyền.
6. Tích chọn xác nhận quyền sử dụng tất cả tài sản và bấm **Lưu xác nhận quyền tài sản**. Đây là điều kiện bắt buộc trước khi duyệt cuối.
7. Cấu hình Piper nếu muốn tạo giọng đọc từ kịch bản.
8. Chạy kiểm duyệt và người quản trị duyệt cuối.
9. Bấm **Render slideshow video**. Renderer hiện tạo video dạng slideshow ảnh 16:9; chưa phải hệ thống text-to-video AI.

### Dây chuyền 5 agent từ video tham khảo

1. Trong chi tiết dự án Pipeline B, ở **Studio sáng tác series nguyên bản**, tải 1–20 tập video tham khảo lên.
2. Chọn bối cảnh và hướng sáng tác. Có thể chạy phân tích riêng để xem hồ sơ series, hoặc chọn tập cần làm rồi chạy **Chạy 5 agent lần lượt**.
3. Agent 1 nhận dạng một phần lời thoại để rút ra thể loại/nhịp kể; Agent 2 tạo series và kịch bản mới; Agent 3 chia cảnh và viết lời dẫn; Agent 4 tạo giọng Piper, phụ đề và video slideshow từ ảnh trong **Tài sản Pipeline B**; Agent 5 chạy kiểm duyệt nội dung.
4. Khi hoàn tất, xem video trong trang và tải bản nháp. Kiểm tra báo cáo, xác nhận quyền của ảnh/âm thanh trong giao diện và dùng nút duyệt cuối nếu phù hợp.

Video tham khảo không được chèn vào bản dựng. Đầu ra hình ảnh dùng ảnh đã tải lên; hệ thống chưa tự tạo footage AI, chưa dùng nhiều giọng theo nhân vật và cần Piper/giọng Việt cùng FFmpeg/ffprobe. Pipeline xử lý tuần tự; nếu một agent lỗi thì trạng thái nêu bước lỗi để có thể sửa điều kiện rồi chạy lại.

## 6. Piper TTS tiếng Việt (tùy chọn)

Piper không được đóng gói sẵn vì cần chọn binary và voice model phù hợp với Windows, chất lượng tiếng Việt và giấy phép model.

1. Tải Piper Windows binary từ nguồn phát hành chính thức/đáng tin cậy.
2. Tải voice model tiếng Việt có giấy phép cho phép mục đích bạn sử dụng. Kiểm tra điều khoản của chính model/voice.
3. Đặt đường dẫn trong `.env`:

```ini
PIPER_EXE=C:\Tools\Piper\piper.exe
PIPER_VOICE=C:\Tools\Piper\vi_voice.onnx
```

4. Khởi động lại app và kiểm tra Settings.
5. Nếu model có file `.json` đi kèm, giữ file đó cạnh model theo hướng dẫn của nhà cung cấp.

## 7. Quản lý kênh và số liệu

- Vào **Kênh & lịch đăng** để xem ba kênh mẫu.
- Chỉ dự án đã duyệt cuối mới tạo được lịch đăng.
- Với Pipeline A, quyền phải bao gồm đúng nền tảng của kênh.
- Sau khi đăng thủ công, nhập Publication ID và số liệu thực tế trong **Thống kê**.
- Không lấy tổng lượt xem làm doanh thu. Chỉ nhập doanh thu đã được nền tảng xác nhận.

## 8. Sao lưu và khôi phục

Đóng ứng dụng trước khi sao lưu. Chạy `backup_database.bat` để sao lưu SQLite. Nên sao lưu cả thư mục `data/projects` và `data/license_documents`; database riêng không chứa file video/hợp đồng.

Để khôi phục, đóng app, chép file backup vào `data/database.sqlite3`, sau đó khởi động lại. Giữ một bản sao độc lập trên ổ khác.

## 9. Xử lý lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| FFmpeg not found | Kiểm tra PATH và mở CMD mới; xác nhận `ffmpeg -version`. |
| Ollama unavailable | Mở Ollama, chạy `ollama list`, kiểm tra `.env`. |
| Model missing | `ollama pull qwen2.5:3b`. |
| Whisper import error | Cài lại `faster-whisper` trong `.venv`; kiểm tra Python 3.11. |
| RAM đầy/chậm | Dùng Whisper `base`, xử lý từng video, đóng ứng dụng nặng. |
| Không thể tạo giọng Piper | Kiểm tra đường dẫn binary/model và model voice tương thích. |
| Render phụ đề lỗi | Kiểm tra FFmpeg có filter subtitles/libass; thử đường dẫn file ngắn, không dấu. |
| Job thất bại sau khi tắt máy | Job đang chạy được đánh dấu failed khi mở lại; tạo job mới. |

## 10. Giới hạn và an toàn

- Ứng dụng hiện chỉ bind `127.0.0.1`, không mở cho Internet.
- Chưa có đăng nhập/phân quyền nhiều người dùng; chỉ sử dụng trên máy tin cậy.
- Kiểm duyệt từ khóa chỉ là sàng lọc cơ bản, không phải AI moderation chuyên nghiệp.
- AI không xác minh được bản quyền chỉ bằng cách nhìn video. Người quản trị phải đọc hợp đồng và lưu bằng chứng.
- Không có tính năng né Content ID, watermark, nhận diện bản quyền hoặc quy tắc nền tảng.
- Lịch đăng hiện là thủ công; API tự đăng cần được phát triển riêng và phải dùng API chính thức, quyền truy cập hợp lệ.
