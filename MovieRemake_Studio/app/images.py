"""Brand-new scene/character images. Never derived from the source video's frames."""
import random
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote

import requests

from app import gemini
from app.config import settings

NEGATIVE = "no text, no watermark"


def ascii_prompt(text: str, limit: int = 900) -> str:
    """Pollinations largely ignores prompts containing Vietnamese diacritics or very long text."""
    t = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    t = " ".join(t.split())
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0]

SIZES = {"9:16": (720, 1280), "16:9": (1280, 720)}


_gemini_off_until = [0.0]  # set when Gemini image generation hits a hard quota (free tier has none)


def gemini_images_blocked() -> bool:
    return time.time() < _gemini_off_until[0]


def provider() -> str:
    p = settings()["IMAGE_PROVIDER"].strip().lower() or "auto"
    if p == "auto":
        return "gemini" if gemini.has_key() and not gemini_images_blocked() else "pollinations"
    return p


FREE_INTERVAL = 47  # anonymous tier: 1 image / 45 s per IP, and early retries restart the clock
_last_call = [0.0]
_pace_lock = threading.Lock()


def pollinations(prompt: str, aspect: str, seed: int, wait_note=None) -> bytes:
    w, h = SIZES.get(aspect, SIZES["9:16"])
    url = "https://image.pollinations.ai/prompt/" + quote(ascii_prompt(prompt), safe="")
    params = {"width": w, "height": h, "seed": seed, "nologo": "true", "model": settings()["POLLINATIONS_MODEL"] or "flux"}
    key = settings()["POLLINATIONS_KEY"].strip()
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    last = ""
    with _pace_lock:
        for _attempt in range(5):
            if not key:
                wait = FREE_INTERVAL - (time.time() - _last_call[0])
                if wait > 0:
                    if wait_note:
                        wait_note(f"Chờ {wait:.0f}s theo giới hạn miễn phí của Pollinations...")
                    time.sleep(wait)
            try:
                r = requests.get(url, params=params, headers=headers, timeout=240)
                _last_call[0] = time.time()
                if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image") and len(r.content) > 5000:
                    return r.content
                last = f"HTTP {r.status_code} {r.text[:200]}"
                if r.status_code in (401, 403):
                    break
            except requests.RequestException as exc:
                _last_call[0] = time.time()
                last = str(exc)
            if key:
                time.sleep(5)
    raise RuntimeError(f"Pollinations không vẽ được ảnh: {last}")


def _write(stem: Path, data: bytes) -> Path:
    suffix = ".png" if data[:8] == b"\x89PNG\r\n\x1a\n" else ".webp" if data[8:12] == b"WEBP" else ".jpg"
    for old in stem.parent.glob(stem.name + ".*"):
        old.unlink(missing_ok=True)
    out = stem.with_suffix(suffix)
    out.write_bytes(data)
    return out


def find(stem: Path) -> Path | None:
    hits = [x for x in stem.parent.glob(stem.name + ".*") if x.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    return hits[0] if hits else None


def make_image(prompt: str, aspect: str, stem: Path, seed: int | None = None,
               refs: list[Path] | None = None, wait_note=None) -> tuple[Path, str]:
    """Writes stem.<ext> and returns (path, provider actually used)."""
    full = f"{prompt}. {NEGATIVE}"
    seed = seed if seed is not None else random.randint(1, 10_000_000)
    chosen = provider()
    last_error = ""
    if chosen == "gemini":
        try:
            ref_note = " Keep each character's face, hair and outfit consistent with the reference portraits." if refs else ""
            return _write(stem, gemini.generate_image(full + ref_note, aspect, refs)), "gemini"
        except Exception as exc:
            if settings()["IMAGE_PROVIDER"].strip().lower() == "gemini":
                raise
            last_error = str(exc)  # auto mode: fall back to the free provider
            if isinstance(exc, gemini.QuotaError):
                _gemini_off_until[0] = time.time() + 6 * 3600  # stop wasting minutes on every image
    path = _write(stem, pollinations(full, aspect, seed, wait_note))
    return path, ("pollinations" if chosen == "pollinations" else f"pollinations (Gemini lỗi: {last_error[:160]})")
