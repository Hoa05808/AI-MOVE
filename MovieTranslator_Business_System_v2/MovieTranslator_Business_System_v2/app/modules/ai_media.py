from pathlib import Path
import json, re
from app.config import WHISPER_MODEL, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE
from app.core.ollama import generate

_whisper = None

def transcribe_chinese(wav_path: Path):
    global _whisper
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("Chưa cài faster-whisper. Chạy install.bat hoặc pip install faster-whisper.") from exc
    if _whisper is None:
        _whisper = WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE_TYPE)
    segments, info = _whisper.transcribe(str(wav_path), language="zh", beam_size=3, vad_filter=True)
    rows = []
    for s in segments:
        text = (s.text or "").strip()
        if text: rows.append({"start": round(float(s.start), 3), "end": round(float(s.end), 3), "zh": text, "vi": ""})
    return rows, getattr(info, "language", "zh")

def translate_segments(rows):
    out = []
    for offset in range(0, len(rows), 8):
        batch = rows[offset:offset+8]
        prompt = "Dịch phụ đề tiếng Trung sang tiếng Việt tự nhiên, ngắn gọn, giữ nguyên ý, tên riêng nhất quán. Chỉ trả JSON dạng mảng [{\"id\":0,\"vi\":\"...\"}]. Dữ liệu: " + json.dumps([{"id":i,"text":x["zh"]} for i,x in enumerate(batch)], ensure_ascii=False)
        raw = generate(prompt, "Bạn là biên dịch viên phụ đề Trung-Việt. Chỉ xuất JSON hợp lệ.")
        match = re.search(r"\[[\s\S]*\]", raw)
        if not match: raise ValueError("Mô hình dịch không trả về JSON hợp lệ: " + raw[:300])
        parsed = json.loads(match.group(0))
        mapping = {int(x["id"]): str(x.get("vi", "")).strip() for x in parsed if isinstance(x, dict) and "id" in x}
        for i, row in enumerate(batch):
            vi = mapping.get(i, "")
            if not vi: raise ValueError(f"Thiếu bản dịch tại câu {offset+i+1}")
            row["vi"] = vi
            out.append(row)
    return out

def generate_original_script(topic: str, style: str, duration_minutes: int, extra: str = ""):
    prompt = f"Tạo kịch bản video tiếng Việt nguyên bản về chủ đề: {topic}. Phong cách: {style}. Thời lượng mục tiêu: {duration_minutes} phút. Ghi chú: {extra}. Cấu trúc: tiêu đề, hook 5 giây, lời dẫn theo cảnh (mỗi cảnh có hình ảnh gợi ý, lời thoại, thời lượng), kết thúc và CTA. Không sao chép lời thoại/cảnh phim có bản quyền; không giả định nội dung nguồn là tài sản được phép sử dụng."
    return generate_original_text(prompt)

def generate_original_text(prompt: str):
    return generate(prompt, "Bạn là biên kịch video tiếng Việt. Hãy tạo nội dung mới, độc lập, rõ ràng và có cấu trúc.")

def srt_time(seconds):
    ms = int(round(seconds*1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def write_srt(rows, path: Path):
    blocks=[]
    for i,x in enumerate(rows,1): blocks += [str(i), f"{srt_time(x['start'])} --> {srt_time(x['end'])}", x.get("vi", ""), ""]
    path.write_text("\n".join(blocks), encoding="utf-8-sig")
