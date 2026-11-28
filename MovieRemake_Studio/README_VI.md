# MovieRemake Studio

Biến một video gốc thành **phim ngắn tiếng Việt hoàn toàn mới**: kịch bản mới, nhân vật và khung cảnh Việt Nam do AI vẽ mới, lồng tiếng Việt, phụ đề Việt. Phần mềm **không dùng lại bất kỳ khung hình nào của video gốc**, nên không dính chữ mờ hay watermark của bản gốc.

## Hai chế độ

**🎙 Lồng tiếng video gốc** (giữ hình gốc): 1 nhận dạng → 2 dịch → 3 AI **trau chuốt lời thoại** (sửa câu cứng, thêm/bớt chút cho tự nhiên, dễ hiểu, hấp dẫn, vừa thời lượng câu gốc) + **tách giọng gốc** bằng demucs (giữ nhạc nền, tiếng động) + tìm dải phụ đề chữ cũ → 4 lồng tiếng Việt từng nhân vật đúng thời điểm, làm mờ dải phụ đề cũ, gắn phụ đề Việt → 5 kiểm duyệt. Cần tích xác nhận có quyền sử dụng video. Logo/watermark của chủ sở hữu **không** bị xoá. Tách giọng mất khoảng 2 lần độ dài video trên máy này.

**🎬 Dựng phim mới**: như mô tả bên dưới.

## 5 bước (chế độ Dựng phim mới)

| Bước | Làm gì | Công cụ |
|---|---|---|
| 1 · Nhận dạng | Nghe toàn bộ lời thoại gốc (kèm thời gian, người nói), phân tích cốt truyện, nhân vật, phân cảnh | Google Gemini (xem + nghe video) |
| 2 · Dịch | Dịch lời thoại sang tiếng Việt; sửa tay được; tải SRT | Gemini |
| 3 · Kịch bản mới | Sáng tác truyện mới chỉ lấy cảm hứng: tên mới, bối cảnh Việt Nam, sự kiện mới, kết mới; sửa tay toàn bộ | Gemini |
| 4 · Dựng video | Vẽ nhân vật + từng khung cảnh, lồng tiếng từng nhân vật bằng giọng riêng, chuyển động máy quay, phụ đề, nhạc nền | Pollinations / Gemini + Edge TTS + FFmpeg |
| 5 · Kiểm duyệt | Kiểm tra từ khóa nhạy cảm, độ trùng với lời thoại/tên gốc, kỹ thuật video, AI chấm điểm; **bạn phải duyệt mới tải được video** | Quy tắc + Gemini |

## Cài và chạy

1. Cần FFmpeg trong PATH (đã có trên máy này).
2. Chạy `install.bat` (một lần).
3. Chạy `run.bat` → trình duyệt mở `http://127.0.0.1:8770`.
4. Vào **Cài đặt**, dán Gemini API key miễn phí lấy tại https://aistudio.google.com/apikey.
5. Bấm **＋ Dự án mới**, chọn video, bối cảnh, phong cách, khung hình → **Tải lên & tạo dự án**.

## Thư mục xuất phim

Khi bạn bấm **Duyệt** ở bước 5, phần mềm tự xuất phim ra một thư mục riêng, mặc định ở **`D:\MovieRemake_XuatBan\<Tên_phim>_<ngày_giờ>\`** (máy không có ổ D thì ở `MovieRemake_Studio\exports`). Đổi chỗ lưu bằng `EXPORT_DIR=...` trong file `.env`.

Mỗi thư mục gồm: video `.mp4`, `phu_de_tieng_viet.srt`, `kich_ban_moi.md`, `thong_tin_phim.txt` (thông tin phim và gợi ý caption), thư mục `anh_khung_canh/`. Bên cạnh có sẵn file `.zip` của cả thư mục. Trong tab **Kiểm duyệt & xuất** có các nút: Mở thư mục · Tải cả thư mục (ZIP) · Chỉ tải video · Xuất lại.

## Nguồn hình ảnh (chọn trong Tuỳ chọn của dự án)

- **🎥 Video quay thật (mặc định)**: mỗi câu thoại một đoạn video quay thật từ thư viện miễn phí bản quyền **Pixabay** (hoặc Pexels), tìm theo nội dung câu đó. AI tự viết từ khoá cảnh quay; bạn sửa được ô "cảnh quay" của từng câu trong tab Kịch bản mới. Người trong các đoạn là người ngẫu nhiên, không phải cùng một nhân vật. Cần key Pixabay miễn phí: đăng ký tại pixabay.com, mở https://pixabay.com/api/docs/, key nằm ở dòng **key (required)**. Danh sách nguồn video được lưu vào `nguon_canh_quay.txt` khi xuất.
- **🖼 Ảnh AI vẽ**: mỗi cảnh một ảnh AI có chuyển động máy quay (Pollinations miễn phí hoặc Gemini trả phí).

## Ghi chú

- **Vẽ ảnh miễn phí (Pollinations)**: giới hạn 1 ảnh/45 giây, nên 8 cảnh mất khoảng 6–7 phút. Phần mềm tự cắt bỏ dải dưới cùng của ảnh, nơi Pollinations đóng logo. Nhập key Pollinations trong Cài đặt để bỏ giới hạn.
- **Vẽ ảnh bằng Gemini**: đẹp hơn và giữ khuôn mặt nhân vật đồng nhất giữa các cảnh (dùng ảnh chân dung làm mẫu), nhưng model vẽ ảnh của Gemini có thể yêu cầu bật thanh toán. Chế độ "Tự động" sẽ thử Gemini trước, lỗi thì quay về Pollinations.
- **Giọng đọc**: Edge TTS có 2 giọng Việt (Hoài My nữ, Nam Minh nam). Mỗi nhân vật được chỉnh tốc độ/cao độ khác nhau; nghe thử và sửa trong tab Kịch bản mới.
- **Ổ C đầy?** Đặt `DATA_DIR=D:/MovieRemake_data` trong file `.env` để lưu dự án sang ổ D.
- Video gốc chỉ được gửi cho Gemini (bản nén 480p) để phân tích, không xuất hiện trong video kết quả.
- Nhạc nền: chỉ dùng nhạc bạn có quyền sử dụng.
- Kết quả kiểm duyệt tự động chỉ hỗ trợ sàng lọc; bạn chịu trách nhiệm nội dung trước khi đăng.

## Kiểm thử

`.venv\Scripts\python.exe -m pytest -s tests` chạy thật bước 4–5 (cần Internet) với một kịch bản mẫu.
