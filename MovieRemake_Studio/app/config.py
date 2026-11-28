"""Paths and user settings. Settings live in .env so the user can edit them in the app or by hand."""
from pathlib import Path
import os
import threading
from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

DEFAULTS = {
    "GEMINI_API_KEY": "",
    "GEMINI_TEXT_MODEL": "",      # blank = auto-pick newest stable Flash model
    "GEMINI_IMAGE_MODEL": "",     # blank = auto-pick newest Flash image model
    "IMAGE_PROVIDER": "auto",     # auto | pollinations | gemini
    "POLLINATIONS_MODEL": "flux",
    "POLLINATIONS_KEY": "",       # optional; removes the 1-image-per-45s free limit
    "PEXELS_API_KEY": "",         # free key from pexels.com/api — real stock footage per dialogue line
    "PIXABAY_API_KEY": "",        # free key shown at pixabay.com/api/docs after signing in
    "DATA_DIR": "data",
    "EXPORT_DIR": "",             # blank = D:/MovieRemake_XuatBan if drive D exists, else ./exports
    "MAX_UPLOAD_MB": "2048",
}
EDITABLE = ("GEMINI_API_KEY", "GEMINI_TEXT_MODEL", "GEMINI_IMAGE_MODEL", "IMAGE_PROVIDER", "POLLINATIONS_MODEL",
            "POLLINATIONS_KEY", "PEXELS_API_KEY", "PIXABAY_API_KEY")

_lock = threading.Lock()


def settings() -> dict:
    values = dict(DEFAULTS)
    if ENV_PATH.exists():
        values.update({k: (v or "") for k, v in dotenv_values(ENV_PATH).items() if k in DEFAULTS})
    for k in DEFAULTS:  # real environment variables win
        if os.environ.get(k):
            values[k] = os.environ[k]
    return values


def save_settings(updates: dict):
    with _lock:
        current = {}
        if ENV_PATH.exists():
            current = {k: (v or "") for k, v in dotenv_values(ENV_PATH).items()}
        for k, v in updates.items():
            if k in EDITABLE:
                current[k] = str(v).strip().replace("\n", "")
        ENV_PATH.write_text("".join(f"{k}={v}\n" for k, v in current.items()), encoding="utf-8")


def _resolve(p: str) -> Path:
    path = Path(p)
    return (path if path.is_absolute() else BASE_DIR / path).resolve()


DATA_DIR = _resolve(settings()["DATA_DIR"])
PROJECTS_DIR = DATA_DIR / "projects"
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_MB = int(settings()["MAX_UPLOAD_MB"] or 2048)


def export_dir() -> Path:
    """Finished films go to their own folder outside the app; drive D is preferred because C is often full."""
    custom = settings()["EXPORT_DIR"].strip()
    if custom:
        return _resolve(custom)
    if Path("D:/").exists():
        return Path("D:/MovieRemake_XuatBan")
    return BASE_DIR / "exports"
