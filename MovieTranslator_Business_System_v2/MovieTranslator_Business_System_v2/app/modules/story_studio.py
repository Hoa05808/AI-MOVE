"""Reference-film analysis and original Vietnamese story development."""
import json
from pathlib import Path

from app.core.ollama import generate
from app.modules.ai_media import transcribe_chinese
from app.modules.media import extract_audio


def analyze_episode(video_path: Path, output_dir: Path, episode_number: int) -> str:
    audio_path = output_dir / f"episode_{episode_number:02d}_audio.wav"
    try:
        extract_audio(video_path, audio_path)
        rows, language = transcribe_chinese(audio_path)
    finally:
        audio_path.unlink(missing_ok=True)
    if not rows:
        raise RuntimeError(f"Không nhận dạng được lời thoại ở tập {episode_number}.")

    summaries = []
    # Sample across the whole episode. This keeps local LLM calls bounded and
    # encourages structural analysis instead of reproducing scene-by-scene plots.
    stride = max(1, len(rows) // 80)
    sampled = rows[::stride][:80]
    for start in range(0, len(sampled), 40):
        excerpt = [{"time": round(x["start"]), "dialogue": x["zh"]} for x in sampled[start:start + 40]]
        prompt = (
            "Phân tích đoạn thoại phim tham khảo sau ở mức khái quát. Chỉ nêu thể loại, "
            "nhịp kể, loại xung đột và cảm xúc; không chép lời, không giữ tên riêng, "
            "không mô tả lại cảnh cụ thể, tình tiết đặc trưng hay thiết kế nhân vật. "
            "Trả lời tiếng Việt ngắn gọn. Đoạn thoại: " + json.dumps(excerpt, ensure_ascii=False)
        )
        summaries.append(generate(prompt, "Bạn là chuyên viên phân tích cấu trúc kể chuyện; chỉ rút ra mô-típ trừu tượng."))
    return f"Tập {episode_number} (ngôn ngữ nhận dạng: {language}):\n" + "\n".join(summaries)


def create_original_series_brief(episode_analyses: list[str], setting: str, user_direction: str) -> str:
    prompt = f"""
Tạo bộ hồ sơ cho một series phim ngắn HOÀN TOÀN NGUYÊN BẢN bằng tiếng Việt.
Tài liệu dưới đây chỉ là tham khảo để suy ra thể loại, nhịp kể và cảm xúc chung.
TUYỆT ĐỐI không chuyển thể, viết lại hoặc tái tạo cốt truyện, nhân vật, tên, lời thoại,
cảnh quay, bí mật, quan hệ, chuỗi sự kiện hay chi tiết nhận diện của phim tham khảo.
Hãy sáng tạo xung đột, nhân vật, quan hệ, bí mật và kết thúc mới. Bối cảnh ưu tiên:
{setting or 'các địa điểm có thật tại Việt Nam'}.
Yêu cầu của người dùng: {user_direction or 'tạo series hấp dẫn, giàu cảm xúc'}.

Trả về tiếng Việt theo các mục:
1. Tên series và logline
2. Chủ đề/thể loại và điểm khác biệt
3. Hồ sơ nhân vật gốc (ngoại hình, tính cách, mục tiêu, giọng nói gợi ý)
4. Quy tắc hình ảnh và địa điểm Việt Nam gợi ý
5. Cốt truyện tổng thể gồm {max(1, min(len(episode_analyses), 20))} tập, mỗi tập có mở đầu, bước ngoặt, kết thúc gợi tò mò
6. Ghi chú nhất quán cho biên kịch và dựng phim

GHI CHÚ PHÂN TÍCH TRỪU TƯỢNG:
{chr(10).join(episode_analyses)}
"""
    return generate(prompt, "Bạn là biên kịch trưởng chuyên sáng tạo series Việt Nam nguyên bản.")


def write_original_episode(series_brief: str, episode_number: int, direction: str = "") -> str:
    prompt = f"""
Dựa trên hồ sơ series gốc dưới đây, viết kịch bản hoàn chỉnh cho tập {episode_number}.
Kịch bản phải tuân thủ nhân vật và quy tắc đã định, đặt cảnh tại Việt Nam, có lời thoại
tiếng Việt tự nhiên, chia cảnh với địa điểm/thời gian/hình ảnh/âm thanh/lời thoại.
Không đưa thêm chi tiết từ phim tham khảo. Không mô phỏng câu chữ hoặc cảnh phim cụ thể.
Yêu cầu riêng: {direction or 'tạo nhịp hấp dẫn và kết thúc có sức gợi'}.

HỒ SƠ SERIES:
{series_brief}
"""
    return generate(prompt, "Bạn là biên kịch phim Việt Nam. Viết sáng tạo mới, nhất quán và có thể sản xuất.")
