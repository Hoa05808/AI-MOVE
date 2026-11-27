"""Sequential reference-to-original-video production agents."""
import json
import re
import subprocess
import wave
from pathlib import Path

from app.core.ollama import generate
from app.database import SessionLocal, Project, Script, ModerationReport
from app.modules.story_studio import analyze_episode, create_original_series_brief, write_original_episode
from app.modules.media import make_slideshow, burn_subtitles
from app.modules.ai_media import write_srt
from app.modules.moderation import moderate_project


def _storyboard(script: str) -> list[dict]:
    prompt = f"""
Chuyển kịch bản NGUYÊN BẢN sau thành storyboard JSON để sản xuất video tại Việt Nam.
Chỉ trả JSON dạng {{"scenes":[{{"location":"...","visual":"...","narration":"..."}}]}}.
Tạo 4 đến 12 cảnh, lời dẫn tiếng Việt tự nhiên, mỗi cảnh vừa ngắn để lồng tiếng.
Không thêm nhân vật/sự kiện từ phim tham khảo. Phần visual là mô tả để đội sản xuất
tìm hoặc tạo hình ảnh Việt Nam mới, không mô phỏng khung hình có sẵn.

KỊCH BẢN:
{script}
"""
    raw = generate(prompt, "Bạn là đạo diễn phân cảnh. Chỉ trả JSON hợp lệ.")
    match = re.search(r"\{[\s\S]*\}", raw)
    if not match:
        raise ValueError("Agent 3 không trả storyboard JSON hợp lệ.")
    data = json.loads(match.group(0))
    scenes = data.get("scenes") if isinstance(data, dict) else None
    scenes = [x for x in scenes or [] if isinstance(x, dict) and str(x.get("narration", "")).strip()]
    if not scenes:
        raise ValueError("Agent 3 chưa tạo được cảnh có lời dẫn.")
    return scenes


def _make_voice_and_srt(scenes: list[dict], piper_exe: str, piper_voice: str, folder: Path):
    wav_parts = []
    rows = []
    cursor = 0.0
    for index, scene in enumerate(scenes, 1):
        part = folder / f"voice_scene_{index:02d}.wav"
        result = subprocess.run(
            [piper_exe, "--model", piper_voice, "--output_file", str(part)],
            input=str(scene["narration"]).strip(), text=True, capture_output=True, timeout=900,
        )
        if result.returncode or not part.exists():
            raise RuntimeError(f"Piper lỗi ở cảnh {index}: {result.stderr[-1000:]}")
        with wave.open(str(part), "rb") as audio:
            params = audio.getparams()
            duration = audio.getnframes() / float(audio.getframerate())
        wav_parts.append(part)
        rows.append({"start": cursor, "end": cursor + duration, "vi": str(scene["narration"]).strip()})
        cursor += duration + 0.25

    voice = folder / "voice_vi.wav"
    with wave.open(str(voice), "wb") as merged:
        merged.setparams(params)
        for part in wav_parts:
            with wave.open(str(part), "rb") as audio:
                if audio.getparams()[:3] != params[:3]:
                    raise RuntimeError("Các đoạn Piper có thông số âm thanh không khớp.")
                merged.writeframes(audio.readframes(audio.getnframes()))
                merged.writeframes(b"\x00" * int(params.framerate * 0.25) * params.sampwidth * params.nchannels)
    srt = folder / "subtitles_vi.srt"
    write_srt(rows, srt)
    return voice, srt


def _write_state(path: Path, stages: list[dict], current: int, status: str, message: str = ""):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"status": status, "current_stage": current, "message": message, "stages": stages}, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def run_production_pipeline(project_id: int, job_id: int, references: list[str], output_dir: Path, brief_path: Path | None,
                            piper_exe: str, piper_voice: str, update_job, setting: str, direction: str, episode_number: int):
    stages = [
        {"name": "Agent 1 · Phân tích video tham khảo", "status": "queued", "message": "Chờ chạy"},
        {"name": "Agent 2 · Sáng tác kịch bản nguyên bản", "status": "queued", "message": "Chờ Agent 1"},
        {"name": "Agent 3 · Đạo diễn phân cảnh", "status": "queued", "message": "Chờ Agent 2"},
        {"name": "Agent 4 · Lồng tiếng và dựng video nháp", "status": "queued", "message": "Chờ Agent 3"},
        {"name": "Agent 5 · Kiểm duyệt nội dung", "status": "queued", "message": "Chờ Agent 4"},
    ]
    state_path = output_dir / "pipeline_status.json"
    output_dir.mkdir(parents=True, exist_ok=True)

    def start_stage(index: int, message: str):
        stages[index]["status"] = "running"; stages[index]["message"] = message
        _write_state(state_path, stages, index + 1, "running", message)
        update_job(job_id, "running", int(index * 19), f"{stages[index]['name']}: {message}")

    def finish_stage(index: int, message: str):
        stages[index]["status"] = "completed"; stages[index]["message"] = message
        _write_state(state_path, stages, index + 1, "running", message)

    try:
        start_stage(0, f"Đang xử lý {len(references)} tập; chỉ trích xuất mô-típ và nhịp kể.")
        analyses = [analyze_episode(Path(file), output_dir, index) for index, file in enumerate(references, 1)]
        (output_dir / "inspiration_analysis_vi.md").write_text("\n\n".join(analyses), encoding="utf-8")
        finish_stage(0, "Đã phân tích xong video tham khảo.")

        start_stage(1, "Đang tạo thế giới, nhân vật và kịch bản mới.")
        brief = brief_path.read_text(encoding="utf-8") if brief_path and brief_path.exists() else create_original_series_brief(analyses, setting, direction)
        (output_dir / "series_brief_vi.md").write_text(brief, encoding="utf-8")
        script = write_original_episode(brief, episode_number, direction)
        (output_dir / f"episode_{episode_number:02d}_script_vi.md").write_text(script, encoding="utf-8")
        db = SessionLocal()
        try:
            project = db.get(Project, project_id)
            version = db.query(Script).filter_by(project_id=project_id).count() + 1
            db.add(Script(project_id=project_id, version=version, content=script))
            project.status = "processing"
            db.commit()
        finally:
            db.close()
        finish_stage(1, f"Đã lưu hồ sơ series và kịch bản tập {episode_number}.")

        start_stage(2, "Đang chuyển kịch bản thành cảnh quay và lời dẫn.")
        scenes = _storyboard(script)
        (output_dir / "storyboard_vi.json").write_text(json.dumps({"scenes": scenes}, ensure_ascii=False, indent=2), encoding="utf-8")
        finish_stage(2, f"Đã chia thành {len(scenes)} cảnh.")

        start_stage(3, "Đang tạo giọng đọc tiếng Việt.")
        voice, subtitles = _make_voice_and_srt(scenes, piper_exe, piper_voice, output_dir)
        assets_dir = output_dir.parent / "assets"
        images = sorted(x for x in assets_dir.glob("*") if x.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
        if not images:
            raise RuntimeError("Chưa có ảnh Việt Nam để dựng. Hãy tải ảnh bạn có quyền sử dụng lên mục Tài sản Pipeline B rồi chạy lại.")
        raw_video = output_dir / "video_draft_no_subtitles.mp4"
        video = output_dir / "video_for_review.mp4"
        make_slideshow(images, voice, raw_video)
        burn_subtitles(raw_video, subtitles, video)
        raw_video.unlink(missing_ok=True)
        finish_stage(3, "Đã dựng video nháp, lồng tiếng và ghép phụ đề.")

        start_stage(4, "Đang kiểm tra kịch bản và trạng thái quyền tài sản.")
        db = SessionLocal()
        try:
            project = db.get(Project, project_id)
            result = moderate_project(project)
            report = ModerationReport(project_id=project_id, score=result["score"], decision=result["decision"], findings_json=json.dumps(result["findings"], ensure_ascii=False))
            db.add(report); project.status = "rejected" if result["decision"] == "REJECT" else "human_review"; db.commit()
        finally:
            db.close()
        finish_stage(4, f"Kiểm duyệt tự động: {result['decision']}. Cần người dùng xem video và xác nhận quyền tài sản.")
        _write_state(state_path, stages, 5, "completed", "Video nháp sẵn sàng để xem và tải xuống.")
        update_job(job_id, "completed", 100, f"Đã tạo video nháp; kiểm duyệt tự động: {result['decision']}.", str(video))
    except Exception as exc:
        running = next((i for i, stage in enumerate(stages) if stage["status"] == "running"), None)
        if running is not None:
            stages[running]["status"] = "failed"; stages[running]["message"] = str(exc)
        _write_state(state_path, stages, running + 1 if running is not None else 0, "failed", str(exc))
        db = SessionLocal()
        try:
            project = db.get(Project, project_id)
            if project and project.status == "processing": project.status = "draft"; db.commit()
        finally:
            db.close()
        update_job(job_id, "failed", 100, "Quy trình dừng ở bước bị lỗi. Sửa yêu cầu rồi chạy lại.", error=str(exc))
