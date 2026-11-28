"""Each project is one folder with a project.json. A single lock serialises all reads/writes."""
import json
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path

from app.config import PROJECTS_DIR

STAGES = ["recognize", "translate", "script", "render", "review"]
STAGE_NAMES = {
    "recognize": "1 · Nhận dạng lời thoại & phân tích",
    "translate": "2 · Dịch sang tiếng Việt",
    "script": "3 · Sáng tác kịch bản mới",
    "render": "4 · Vẽ cảnh, lồng tiếng & dựng video",
    "review": "5 · Kiểm duyệt",
}
STAGE_NAMES_DUB = {
    "recognize": "1 · Nhận dạng lời thoại & phân tích",
    "translate": "2 · Dịch sang tiếng Việt",
    "script": "3 · Trau chuốt lời thoại & tách giọng gốc",
    "render": "4 · Lồng tiếng Việt & phụ đề",
    "review": "5 · Kiểm duyệt",
}


def stage_names(p: dict) -> dict:
    return STAGE_NAMES_DUB if p["options"].get("mode") == "dub" else STAGE_NAMES


DEFAULT_OPTIONS = {
    "mode": "remake",            # remake = brand-new film · dub = original picture with Vietnamese voices
    "rights_confirmed": False,   # dub mode: user confirms they may use the source video
    "setting": "Việt Nam hiện đại",
    "style": "Điện ảnh chân thực",
    "aspect": "9:16",
    "scenes": 8,
    "direction": "",
    "bgm_volume": 0.15,
    "narrator_voice": "vi-VN-NamMinhNeural",
    "visual_source": "pexels",   # pexels = real stock footage per line · ai = AI-drawn image per scene
}

_lock = threading.RLock()


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def project_dir(pid: str) -> Path:
    if not pid or any(c not in "0123456789abcdefABCDEF_" for c in pid):
        raise KeyError(pid)
    return PROJECTS_DIR / pid


def _file(pid: str) -> Path:
    return project_dir(pid) / "project.json"


def _blank_stages():
    return {s: {"status": "pending", "message": "", "updated": ""} for s in STAGES}


def create(title: str, options: dict) -> dict:
    pid = datetime.now().strftime("%Y%m%d%H%M%S") + "_" + uuid.uuid4().hex[:6]
    folder = project_dir(pid)
    folder.mkdir(parents=True)
    opts = dict(DEFAULT_OPTIONS)
    opts.update({k: v for k, v in options.items() if k in DEFAULT_OPTIONS})
    project = {
        "id": pid, "title": title, "created_at": now(), "options": opts,
        "source": None, "bgm": None,
        "stages": _blank_stages(),
        "transcript": [], "analysis": None, "script": None,
        "render": None, "review": None, "approval": None,
        "job": None, "warnings": [],
    }
    save(project)
    return project


def save(project: dict):
    with _lock:
        f = _file(project["id"])
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(f)


def get(pid: str) -> dict:
    with _lock:
        f = _file(pid)
        if not f.exists():
            raise KeyError(pid)
        return json.loads(f.read_text(encoding="utf-8"))


def update(pid: str, fn):
    """Read-modify-write under the lock. fn mutates the dict in place."""
    with _lock:
        p = get(pid)
        fn(p)
        save(p)
        return p


def all_projects() -> list[dict]:
    out = []
    with _lock:
        for f in sorted(PROJECTS_DIR.glob("*/project.json"), reverse=True):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except Exception:
                continue
    return out


def delete(pid: str):
    with _lock:
        folder = project_dir(pid)
        if folder.exists():
            shutil.rmtree(folder)


def set_stage(p: dict, stage: str, status: str, message: str = ""):
    p["stages"][stage] = {"status": status, "message": message, "updated": now()}


def invalidate_after(p: dict, stage: str):
    """Editing or re-running a stage makes every later stage stale."""
    later = STAGES[STAGES.index(stage) + 1:]
    for s in later:
        if p["stages"][s]["status"] != "pending":
            set_stage(p, s, "pending", "Cần chạy lại vì bước trước đã thay đổi.")
    if "render" in later:
        p["render"] = None
    if "review" in later or stage == "review":
        p["review"] = None
        p["approval"] = None
