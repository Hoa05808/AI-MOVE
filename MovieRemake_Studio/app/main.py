from contextlib import asynccontextmanager
from pathlib import Path
import os
import shutil
import tempfile

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from app import exporter, gemini, images, jobs, pipeline, stock, store, tts, video
from app.config import MAX_UPLOAD_MB, DATA_DIR, export_dir, save_settings, settings

STATIC = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app):
    jobs.recover_on_startup()
    yield


app = FastAPI(title="MovieRemake Studio", version="1.0.0", docs_url="/api/docs", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _get(pid: str) -> dict:
    try:
        return store.get(pid)
    except KeyError:
        raise HTTPException(404, "Không tìm thấy dự án.")


def _not_busy(p: dict):
    if p.get("job") and p["job"]["status"] in ("queued", "running"):
        raise HTTPException(409, "Dự án đang chạy tác vụ — chờ xong hoặc bấm ⏹ Dừng trước.")


async def _save_upload(file: UploadFile, dest: Path):
    """Stream to disk with a size cap; the handle is closed before any cleanup (Windows-safe)."""
    max_bytes, size = MAX_UPLOAD_MB * 1024 * 1024, 0
    try:
        with dest.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, f"File vượt quá {MAX_UPLOAD_MB} MB.")
                out.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


@app.get("/", response_class=HTMLResponse)
def home():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/api/health")
def health():
    info = {"ffmpeg": video.available(), "gemini_key": gemini.has_key(), "image_provider": images.provider(),
            "stock_key": stock.has_key(),
            "data_dir": str(DATA_DIR), "text_models": [], "image_models": [], "gemini_error": ""}
    if info["gemini_key"]:
        try:
            info["text_models"] = gemini.text_models()
            info["image_models"] = gemini.image_models()
        except Exception as exc:
            info["gemini_error"] = str(exc)
    return info


@app.get("/api/settings")
def get_settings():
    s = settings()
    key = s["GEMINI_API_KEY"]
    return {"has_key": bool(key), "key_hint": ("…" + key[-4:]) if len(key) > 8 else "",
            "GEMINI_TEXT_MODEL": s["GEMINI_TEXT_MODEL"], "GEMINI_IMAGE_MODEL": s["GEMINI_IMAGE_MODEL"],
            "IMAGE_PROVIDER": s["IMAGE_PROVIDER"], "POLLINATIONS_MODEL": s["POLLINATIONS_MODEL"],
            "has_pollinations_key": bool(s["POLLINATIONS_KEY"]),
            "has_pixabay_key": bool(s["PIXABAY_API_KEY"]), "has_pexels_key": bool(s["PEXELS_API_KEY"])}


@app.put("/api/settings")
def put_settings(payload: dict):
    updates = {k: v for k, v in payload.items() if k in ("GEMINI_TEXT_MODEL", "GEMINI_IMAGE_MODEL", "IMAGE_PROVIDER", "POLLINATIONS_MODEL")}
    if payload.get("GEMINI_API_KEY"):
        updates["GEMINI_API_KEY"] = payload["GEMINI_API_KEY"]
    if payload.get("clear_key"):
        updates["GEMINI_API_KEY"] = ""
    for k in ("PIXABAY_API_KEY", "PEXELS_API_KEY"):
        if payload.get(k):
            updates[k] = payload[k]
    if payload.get("POLLINATIONS_KEY"):
        updates["POLLINATIONS_KEY"] = payload["POLLINATIONS_KEY"]
    if payload.get("clear_pollinations_key"):
        updates["POLLINATIONS_KEY"] = ""
    if updates.get("IMAGE_PROVIDER", "auto") not in ("auto", "pollinations", "gemini"):
        raise HTTPException(400, "IMAGE_PROVIDER không hợp lệ.")
    save_settings(updates)
    gemini._model_cache["at"] = 0
    return get_settings()


@app.get("/api/voices")
def voices():
    return [{"id": k, "name": v} for k, v in tts.VOICES.items()]


@app.post("/api/voice-preview")
def voice_preview(payload: dict):
    voice = payload.get("voice")
    if voice not in tts.VOICES:
        raise HTTPException(400, "Giọng không hợp lệ.")
    text = (payload.get("text") or "Xin chào, đây là giọng đọc thử của nhân vật.").strip()[:300]
    out = Path(tempfile.gettempdir()) / f"remake_preview_{abs(hash((voice, text, payload.get('rate'), payload.get('pitch'))))}.mp3"
    try:
        tts.synthesize(text, voice, int(payload.get("rate", 0)), int(payload.get("pitch", 0)), out)
    except Exception as exc:
        raise HTTPException(503, str(exc))
    return FileResponse(out, media_type="audio/mpeg")


# ------------------------------------------------------------------ projects
@app.get("/api/projects")
def list_projects():
    return [{"id": p["id"], "title": p["title"], "created_at": p["created_at"],
             "stages": {k: v["status"] for k, v in p["stages"].items()},
             "job": p.get("job"), "approved": bool((p.get("approval") or {}).get("approved"))} for p in store.all_projects()]


@app.post("/api/projects")
async def create_project(title: str = Form(""), setting: str = Form(""), style: str = Form(""), aspect: str = Form("9:16"),
                         scenes: int = Form(8), direction: str = Form(""), visual_source: str = Form("pexels"),
                         mode: str = Form("remake"), rights_confirmed: bool = Form(False), file: UploadFile = File(...)):
    if mode not in ("remake", "dub"):
        raise HTTPException(400, "Chế độ không hợp lệ.")
    if mode == "dub" and not rights_confirmed:
        raise HTTPException(400, "Chế độ lồng tiếng video gốc cần xác nhận bạn có quyền sử dụng video này.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in video.VIDEO_EXTS:
        raise HTTPException(400, "Chỉ nhận file video (mp4, mkv, mov, avi, webm, m4v, flv).")
    if aspect not in ("9:16", "16:9"):
        raise HTTPException(400, "Tỉ lệ khung hình không hợp lệ.")
    opts = {"aspect": aspect, "scenes": max(3, min(int(scenes), 30)), "direction": direction.strip(),
            "visual_source": visual_source if visual_source in ("pexels", "ai") else "pexels",
            "mode": mode, "rights_confirmed": bool(rights_confirmed)}
    if setting.strip():
        opts["setting"] = setting.strip()
    if style.strip():
        opts["style"] = style.strip()
    p = store.create(title.strip() or Path(file.filename or "Video").stem, opts)
    dest = store.project_dir(p["id"]) / f"source{suffix}"
    try:
        await _save_upload(file, dest)
    except BaseException:
        store.delete(p["id"])
        raise

    def apply(pr):
        pr["source"] = {"file": dest.name, "original_name": file.filename, "size_mb": round(dest.stat().st_size / 1048576, 1)}
    return store.update(p["id"], apply)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    return _get(pid)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    _not_busy(_get(pid))
    store.delete(pid)
    return {"ok": True}


@app.post("/api/projects/{pid}/cancel")
def cancel_job(pid: str):
    _get(pid)
    try:
        return jobs.cancel(pid)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/projects/{pid}/reset")
def reset_project(pid: str):
    """Start over: keep the source video, background music, title and options; drop every generated result."""
    _not_busy(_get(pid))
    folder = store.project_dir(pid)
    for sub in ("work", "render"):
        shutil.rmtree(folder / sub, ignore_errors=True)

    def apply(pr):
        pr["stages"] = store._blank_stages()
        for k in ("analysis", "script", "render", "review", "approval", "dub", "export", "job"):
            pr[k] = None
        pr["transcript"] = []
        pr["warnings"] = []
        if pr.get("source"):
            pr["source"] = {k: v for k, v in pr["source"].items() if k in ("file", "original_name", "size_mb")}
    return store.update(pid, apply)


@app.put("/api/projects/{pid}/options")
def put_options(pid: str, payload: dict):
    p = _get(pid)
    _not_busy(p)

    def apply(pr):
        o = pr["options"]
        before = dict(o)
        for k in ("setting", "style", "direction", "narrator_voice"):
            if k in payload:
                o[k] = str(payload[k]).strip()
        if payload.get("aspect") in ("9:16", "16:9"):
            o["aspect"] = payload["aspect"]
        if payload.get("visual_source") in ("pexels", "ai"):
            o["visual_source"] = payload["visual_source"]
        if "rights_confirmed" in payload:
            o["rights_confirmed"] = payload["rights_confirmed"] in (True, "true", "on", "1", 1)
        if payload.get("mode") in ("remake", "dub") and payload["mode"] != o.get("mode", "remake"):
            if payload["mode"] == "dub" and not o.get("rights_confirmed"):
                raise HTTPException(400, "Chế độ lồng tiếng video gốc cần xác nhận bạn có quyền sử dụng video này.")
            o["mode"] = payload["mode"]
            store.invalidate_after(pr, "translate")  # stage 3/4 mean different things in each mode
        if "scenes" in payload:
            o["scenes"] = max(3, min(int(payload["scenes"]), 30))
        if "bgm_volume" in payload:
            o["bgm_volume"] = max(0.0, min(1.0, float(payload["bgm_volume"])))
        if "title" in payload and str(payload["title"]).strip():
            pr["title"] = str(payload["title"]).strip()
        if pr.get("script") and o["narrator_voice"] in tts.VOICES:
            pr["script"].setdefault("narrator", {"rate": -4, "pitch": 0})["voice"] = o["narrator_voice"]
        if any(before.get(k) != o.get(k) for k in ("aspect", "style", "bgm_volume", "narrator_voice", "visual_source")):
            store.invalidate_after(pr, "script")
    return store.update(pid, apply)


@app.post("/api/projects/{pid}/run")
def run(pid: str, payload: dict):
    p = _get(pid)
    stage = payload.get("stage", "all")
    if stage == "all":
        todo = [s for s in store.STAGES if p["stages"][s]["status"] != "completed"]
        if not todo:
            raise HTTPException(400, "Tất cả các bước đã hoàn tất. Chọn chạy lại từng bước nếu muốn.")
        start = store.STAGES.index(todo[0])
        todo = store.STAGES[start:]
    elif stage in store.STAGES:
        todo = [stage]
        if payload.get("continue"):
            todo = store.STAGES[store.STAGES.index(stage):]
    else:
        raise HTTPException(400, "Bước không hợp lệ.")
    extra = {"render": {"fresh_images": bool(payload.get("fresh_images"))}}
    steps = [(s, (lambda prog, s=s: pipeline.STAGE_FUNCS[s](pid, prog, **extra.get(s, {})))) for s in todo]
    try:
        jobs.start(pid, " → ".join(store.stage_names(p)[s] for s in todo), steps)
    except jobs.Busy as exc:
        raise HTTPException(409, str(exc))
    return _get(pid)


@app.put("/api/projects/{pid}/translation")
def put_translation(pid: str, payload: dict):
    p = _get(pid)
    _not_busy(p)
    lines = payload.get("vi")
    dubs = payload.get("dub")
    if not isinstance(lines, list) or len(lines) != len(p["transcript"]):
        raise HTTPException(400, "Số câu dịch không khớp.")
    if dubs is not None and (not isinstance(dubs, list) or len(dubs) != len(p["transcript"])):
        raise HTTPException(400, "Số câu lồng tiếng không khớp.")

    def apply(pr):
        vi_changed = any(seg.get("vi", "") != str(vi).strip() for seg, vi in zip(pr["transcript"], lines))
        for k, (seg, vi) in enumerate(zip(pr["transcript"], lines)):
            new_vi = str(vi).strip()
            new_dub = " ".join(str(dubs[k]).split()) if dubs is not None else seg.get("dub")
            if new_vi != seg.get("vi", "") and new_dub == seg.get("dub"):
                new_dub = None  # translation changed but its dubbed line was not touched → re-polish it in stage 3
            seg["vi"] = new_vi
            if new_dub:
                seg["dub"] = new_dub
            else:
                seg.pop("dub", None)
        pipeline.write_srt(pr["transcript"], store.project_dir(pid) / "work" / "ban_dich_goc_vi.srt", key="vi")
        if vi_changed:
            store.invalidate_after(pr, "translate")
        elif dubs is not None:
            store.invalidate_after(pr, "script")  # only the dubbed lines changed: re-voice, keep separation
    return store.update(pid, apply)


@app.put("/api/projects/{pid}/dub-settings")
def put_dub_settings(pid: str, payload: dict):
    p = _get(pid)
    _not_busy(p)
    if not p.get("dub"):
        raise HTTPException(400, "Hãy chạy bước 3 trước.")

    def apply(pr):
        d = pr["dub"]
        for label, v in (payload.get("voices") or {}).items():
            if label in d["voices"] and v.get("voice") in tts.VOICES:
                d["voices"][label].update(voice=v["voice"], rate=max(-50, min(50, int(v.get("rate", 0)))),
                                          pitch=max(-50, min(50, int(v.get("pitch", 0)))))
        b = payload.get("band")
        if isinstance(b, dict):
            top, bottom = float(b.get("top", d["band"]["top"])), float(b.get("bottom", d["band"]["bottom"]))
            if not 0 <= top < bottom <= 1:
                raise HTTPException(400, "Vùng phụ đề không hợp lệ.")
            d["band"] = {"present": bool(b.get("present")), "top": round(top, 3), "bottom": round(bottom, 3)}
        if "bg_volume" in payload:
            d["bg_volume"] = max(0.0, min(1.5, float(payload["bg_volume"])))
        store.invalidate_after(pr, "script")
    return store.update(pid, apply)


@app.put("/api/projects/{pid}/script")
def put_script(pid: str, payload: dict):
    p = _get(pid)
    _not_busy(p)
    script = payload.get("script")
    if not isinstance(script, dict) or not script.get("scenes"):
        raise HTTPException(400, "Kịch bản không hợp lệ.")
    for c in script.get("characters", []):
        v = c.get("voice") or {}
        if v.get("voice") not in tts.VOICES:
            c.pop("voice", None)
        else:
            v["rate"] = max(-50, min(50, int(v.get("rate", 0))))
            v["pitch"] = max(-50, min(50, int(v.get("pitch", 0))))
    script = pipeline.normalize_script(script, p["options"].get("narrator_voice") or tts.MALE)

    def apply(pr):
        pr["script"] = script
        store.set_stage(pr, "script", "completed", "Kịch bản đã được bạn chỉnh sửa.")
        store.invalidate_after(pr, "script")
    pipeline._save_script_text(pid, script)
    return store.update(pid, apply)


@app.post("/api/projects/{pid}/scenes/{index}/image")
def regenerate_scene(pid: str, index: int):
    p = _get(pid)
    if not p.get("script") or not (0 <= index < len(p["script"]["scenes"])):
        raise HTTPException(400, "Cảnh không hợp lệ.")

    def work(prog):
        prog(20, f"Đang vẽ lại cảnh {index + 1}...")
        _, used = pipeline.scene_image(pid, index, fresh=True)

        def apply(pr):
            if pr["stages"]["render"]["status"] == "completed":
                store.set_stage(pr, "render", "pending", f"Cảnh {index + 1} đã vẽ lại — bấm dựng lại video để cập nhật.")
                store.invalidate_after(pr, "render")
        store.update(pid, apply)
        return f"Đã vẽ lại cảnh {index + 1} ({used})."
    try:
        jobs.start(pid, f"Vẽ lại cảnh {index + 1}", [(None, work)])
    except jobs.Busy as exc:
        raise HTTPException(409, str(exc))
    return _get(pid)


@app.post("/api/projects/{pid}/bgm")
async def upload_bgm(pid: str, file: UploadFile = File(...)):
    p = _get(pid)
    _not_busy(p)
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in video.AUDIO_EXTS:
        raise HTTPException(400, "Chỉ nhận file nhạc mp3, wav, m4a, aac, ogg.")
    folder = store.project_dir(pid)
    for old in folder.glob("bgm.*"):
        old.unlink(missing_ok=True)
    dest = folder / f"bgm{suffix}"
    await _save_upload(file, dest)

    def apply(pr):
        pr["bgm"] = {"file": dest.name, "original_name": file.filename}
        store.invalidate_after(pr, "script")
    return store.update(pid, apply)


@app.delete("/api/projects/{pid}/bgm")
def delete_bgm(pid: str):
    p = _get(pid)
    _not_busy(p)
    for old in store.project_dir(pid).glob("bgm.*"):
        old.unlink(missing_ok=True)

    def apply(pr):
        pr["bgm"] = None
        store.invalidate_after(pr, "script")
    return store.update(pid, apply)


@app.post("/api/projects/{pid}/approve")
def approve(pid: str, payload: dict):
    p = _get(pid)
    r = p.get("review")
    if not r:
        raise HTTPException(400, "Hãy chạy kiểm duyệt (bước 5) trước.")
    if payload.get("approved") is True:
        if r["decision"] == "REJECT":
            raise HTTPException(403, "Kiểm duyệt REJECT — sửa lỗi nghiêm trọng rồi chạy lại trước khi duyệt.")
        if payload.get("confirm_watched") is not True:
            raise HTTPException(400, "Bạn cần xác nhận đã xem hết video.")
    approval = {"approved": payload.get("approved") is True, "note": str(payload.get("note", ""))[:500], "at": store.now()}
    p = store.update(pid, lambda pr: pr.update(approval=approval))
    if approval["approved"]:
        try:
            exporter.export(pid)  # approved film goes straight to its own folder
        except Exception as exc:
            raise HTTPException(500, f"Đã duyệt nhưng xuất thư mục lỗi: {exc}")
        p = store.get(pid)
    return p


@app.post("/api/projects/{pid}/export")
def export_project(pid: str):
    _get(pid)
    try:
        exporter.export(pid)
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(400, str(exc))
    return store.get(pid)


@app.get("/api/projects/{pid}/export.zip")
def export_zip(pid: str):
    p = _get(pid)
    e = p.get("export") or {}
    if not (p.get("approval") or {}).get("approved") or not e.get("zip") or not Path(e["zip"]).is_file():
        raise HTTPException(404, "Chưa có bản xuất. Hãy duyệt video ở bước 5.")
    return FileResponse(e["zip"], filename=Path(e["zip"]).name, media_type="application/zip")


@app.post("/api/projects/{pid}/open-export")
def open_export(pid: str):
    e = _get(pid).get("export") or {}
    folder = Path(e.get("folder", ""))
    if not e.get("folder") or not folder.is_dir():
        raise HTTPException(404, "Chưa có thư mục xuất.")
    os.startfile(folder)  # the server runs on the user's own Windows PC
    return {"ok": True}


@app.get("/api/export-dir")
def get_export_dir():
    return {"path": str(export_dir())}


@app.get("/api/projects/{pid}/files/{rel:path}")
def get_file(pid: str, rel: str, download: int = 0):
    p = _get(pid)
    root = store.project_dir(pid).resolve()
    f = (root / rel).resolve()
    if not f.is_relative_to(root) or not f.is_file() or f.name == "project.json":
        raise HTTPException(404, "Không tìm thấy file.")
    if download and rel == (p.get("render") or {}).get("video") and not (p.get("approval") or {}).get("approved"):
        raise HTTPException(403, "Video chưa được duyệt ở bước 5. Bạn vẫn xem trước được trong ứng dụng.")
    name = f.name
    if download and f.suffix == ".mp4":
        name = exporter.export_name(p) + ".mp4"
    return FileResponse(f, filename=name if download else None,
                        content_disposition_type="attachment" if download else "inline",
                        headers={"Cache-Control": "no-cache"})
