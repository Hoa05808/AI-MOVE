# DATABASE SCHEMA – MOVIE TRANSLATOR v2

## 1. Công nghệ và file

- SQLite: `data/database.sqlite3`
- ORM: SQLAlchemy 2.x
- Tạo bảng khi app khởi động bằng `Base.metadata.create_all()`.
- Model khai báo trong `app/database.py`.

## 2. ERD

```mermaid
erDiagram
 PROJECTS ||--o{ SOURCES : has
 PROJECTS ||--o{ LICENSES : has
 PROJECTS ||--o{ SCRIPTS : versions
 PROJECTS ||--o{ JOBS : queues
 PROJECTS ||--o{ MODERATION_REPORTS : checks
 CHANNELS ||--o{ PUBLICATIONS : receives
 PROJECTS ||--o{ PUBLICATIONS : publishes
 PUBLICATIONS ||--o{ ANALYTICS_DAILY : measures
 PROJECTS ||--o{ AUDIT_LOGS : records
```

## 3. Bảng và cột

### projects

| Cột | Kiểu | Ý nghĩa |
|---|---|---|
| id | INTEGER PK | Khóa chính |
| code | VARCHAR(40) UNIQUE | Mã dự án |
| title | VARCHAR(250) | Tên dự án |
| workflow_type | VARCHAR(30) | licensed_dubbing/original_creation |
| description | TEXT | Mô tả/chủ đề |
| status | VARCHAR(40) | Trạng thái workflow |
| rights_status | VARCHAR(40) | Trạng thái quyền |
| final_human_approval | BOOLEAN | Người duyệt cuối |
| asset_rights_confirmed | BOOLEAN | Xác nhận quyền tài sản Pipeline B |
| created_at/updated_at | DATETIME | Thời gian |

### sources

`id PK, project_id FK, platform, url, creator, notes, local_file, created_at`.

### licenses

`id PK, project_id FK, owner_name, document_path, verification_status, commercial_use, translation_allowed, editing_allowed, voiceover_allowed, allowed_platforms, territories, start_date, expiry_date, reviewer_notes, created_at`.

`allowed_platforms` hiện lưu chuỗi phân cách dấu phẩy, ví dụ `facebook,youtube`. Có thể chuẩn hóa thành bảng `license_platforms` ở bản sau.

### scripts

`id PK, project_id FK, version, content, created_at`.

### jobs

`id PK, project_id FK, job_type, status, progress, message, result_path, error, created_at, updated_at`.

### moderation_reports

`id PK, project_id FK, score, decision, findings_json, created_at`.

### channels

`id PK, name, platform, niche, status, notes`.

### publications

`id PK, project_id FK, channel_id FK, status, post_url, published_at, notes`.

### analytics_daily

`id PK, publication_id FK, metric_date, views, watch_seconds, likes, comments, shares, followers_gained, revenue_vnd`.

### audit_logs

`id PK, project_id nullable FK, actor, action, detail, created_at`.

## 4. Trạng thái chuẩn

- Project: draft, processing, human_review, approved, exported, published, rejected.
- Rights: unknown, pending_review, approved, rejected, expired.
- License verification: pending, approved, rejected.
- Job: queued, running, completed, failed.
- Moderation decision: PASS, REVIEW, REJECT.
- Publication: draft, planned, published, failed.

## 5. Dữ liệu file không nằm trong SQLite

Video, audio, subtitle, render, giấy phép và tài sản được lưu trong thư mục `data/`. Database chỉ lưu đường dẫn và metadata. Vì vậy phải backup database cùng thư mục data, không chỉ backup SQLite.

## 6. Backup

1. Đóng ứng dụng.
2. Sao lưu `data/database.sqlite3`.
3. Sao lưu `data/projects/` và `data/license_documents/`.
4. Lưu bản sao ra ổ đĩa khác.

Không sửa trực tiếp SQLite khi app đang chạy. Dùng API hoặc dừng app trước khi thay đổi dữ liệu thủ công.
