"""Minimal Gemini REST client (no SDK): model auto-discovery, file upload, JSON text and image generation."""
import base64
import json
import re
import time
from pathlib import Path

import requests

from app.config import settings

BASE = "https://generativelanguage.googleapis.com"
_model_cache = {"at": 0, "text": [], "image": []}


class GeminiError(RuntimeError):
    pass


class QuotaError(GeminiError):
    """Hard quota (e.g. free tier 'limit: 0' or daily cap) — retrying minutes later will not help."""


def _key() -> str:
    key = settings()["GEMINI_API_KEY"].strip()
    if not key:
        raise GeminiError("Chưa có GEMINI_API_KEY. Vào Cài đặt, dán API key lấy miễn phí tại aistudio.google.com.")
    return key


def has_key() -> bool:
    return bool(settings()["GEMINI_API_KEY"].strip())


def _headers(extra=None):
    h = {"x-goog-api-key": _key()}
    h.update(extra or {})
    return h


def _err(resp) -> str:
    try:
        return resp.json().get("error", {}).get("message", resp.text)[:500]
    except Exception:
        return resp.text[:500]


def _version(name: str) -> float:
    m = re.match(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def discover_models(force=False) -> dict:
    """Pick candidates from ListModels: stable before preview, newest version first."""
    if not force and _model_cache["text"] and time.time() - _model_cache["at"] < 3600:
        return _model_cache
    r = requests.get(f"{BASE}/v1beta/models", params={"pageSize": 1000}, headers=_headers(), timeout=30)
    if r.status_code != 200:
        raise GeminiError(f"Không đọc được danh sách model Gemini: {_err(r)}")
    names = [m["name"].removeprefix("models/") for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]

    def ranked(pattern):
        hits = [n for n in names if re.fullmatch(pattern, n)]
        return sorted(hits, key=lambda n: ("preview" in n or "exp" in n, -_version(n), len(n)))

    text = ranked(r"gemini-\d+(?:\.\d+)?-flash(?:-preview(?:-[\w-]+)?)?")
    image = ranked(r"gemini-\d+(?:\.\d+)?-flash-image(?:-preview(?:-[\w-]+)?)?")
    _model_cache.update(at=time.time(), text=text or ["gemini-2.5-flash"], image=image or ["gemini-2.5-flash-image"])
    return _model_cache


def text_candidates() -> list[str]:
    """Up to 4 models so one overloaded/new model never blocks the job."""
    fixed = settings()["GEMINI_TEXT_MODEL"].strip()
    auto = discover_models()["text"][:4]
    return [fixed] + [m for m in auto if m != fixed] if fixed else auto


def text_models() -> list[str]:
    fixed = settings()["GEMINI_TEXT_MODEL"].strip()
    return [fixed] if fixed else discover_models()["text"][:3]


def image_models() -> list[str]:
    fixed = settings()["GEMINI_IMAGE_MODEL"].strip()
    return [fixed] if fixed else discover_models()["image"][:2]


_cooldown: dict[str, float] = {}   # model -> time until which it is skipped (overloaded / hanging)
COOLDOWN_S = 600


def _post(model: str, body: dict, timeout: int) -> dict:
    """Short, bounded attempts: an overloaded or hanging model is handed back quickly so the next one is tried."""
    from app import jobs
    url = f"{BASE}/v1beta/models/{model}:generateContent"
    last = ""
    for attempt in range(3):
        jobs.check()
        try:
            r = requests.post(url, headers=_headers({"Content-Type": "application/json"}), json=body, timeout=(15, timeout))
        except (requests.Timeout, requests.ConnectionError) as exc:
            _cooldown[model] = time.time() + COOLDOWN_S
            raise GeminiError(f"{model} — không phản hồi ({type(exc).__name__})")
        if r.status_code == 200:
            return r.json()
        last = f"HTTP {r.status_code}: {_err(r)}"
        if r.status_code == 429 and ("limit: 0" in last or "per day" in last.lower() or "PerDay" in last):
            raise QuotaError(f"{model} — {last}")
        if r.status_code == 503:                       # "high demand": give another model a chance
            if attempt == 0:
                time.sleep(4)
                continue
            _cooldown[model] = time.time() + COOLDOWN_S
            break
        if r.status_code == 429:                       # per-minute limit: a short wait usually clears it
            time.sleep(20)
            continue
        if r.status_code in (500, 502, 504) and attempt == 0:
            time.sleep(4)
            continue
        break
    raise GeminiError(f"{model} — {last}")


def _call_with_fallback(models: list[str], body: dict, timeout: int = 180) -> tuple[dict, str]:
    now = time.time()
    ordered = [m for m in models if _cooldown.get(m, 0) <= now] + [m for m in models if _cooldown.get(m, 0) > now]
    errors, all_quota = [], True
    for m in ordered:
        try:
            return _post(m, body, timeout), m
        except QuotaError as exc:
            errors.append(str(exc))
        except GeminiError as exc:
            all_quota = False
            errors.append(str(exc))
    msg = "Gemini lỗi (đã thử " + ", ".join(ordered) + "): " + " | ".join(errors)
    raise QuotaError(msg) if all_quota else GeminiError(msg)


def _text_of(resp: dict) -> str:
    cands = resp.get("candidates") or []
    if not cands:
        reason = resp.get("promptFeedback", {}).get("blockReason", "không rõ")
        raise GeminiError(f"Gemini không trả kết quả (bị chặn: {reason}).")
    parts = cands[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        raise GeminiError(f"Gemini trả về rỗng (finishReason={cands[0].get('finishReason')}).")
    return text


def parse_json(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"[\[{][\s\S]*[\]}]", t)
        if m:
            return json.loads(m.group(0))
        raise GeminiError("Gemini không trả JSON hợp lệ: " + t[:300])


def generate_json(prompt: str, system: str = "", files: list[dict] | None = None, temperature: float = 0.7,
                  images: list[Path] | None = None):
    parts = [{"file_data": f} for f in (files or [])]
    parts += [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(p.read_bytes()).decode()}} for p in images or []]
    parts.append({"text": prompt})
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
    }
    if system:
        body["system_instruction"] = {"parts": [{"text": system}]}
    # a whole-video analysis can legitimately take minutes; plain text requests should not
    resp, _ = _call_with_fallback(text_candidates(), body, timeout=900 if files else 180)
    return parse_json(_text_of(resp))


def upload_file(path: Path, mime: str, progress=None) -> dict:
    """Resumable upload to the Files API, then wait until the file is ACTIVE."""
    size = path.stat().st_size
    start = requests.post(
        f"{BASE}/upload/v1beta/files",
        headers=_headers({
            "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(size), "X-Goog-Upload-Header-Content-Type": mime,
            "Content-Type": "application/json",
        }),
        json={"file": {"display_name": path.name}}, timeout=60,
    )
    upload_url = start.headers.get("x-goog-upload-url")
    if start.status_code != 200 or not upload_url:
        raise GeminiError(f"Không khởi tạo được upload: {_err(start)}")
    with path.open("rb") as fh:
        done = requests.post(upload_url, headers={
            "Content-Length": str(size), "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize"}, data=fh, timeout=3600)
    if done.status_code != 200:
        raise GeminiError(f"Upload thất bại: {_err(done)}")
    info = done.json()["file"]
    deadline = time.time() + 900
    while info.get("state") == "PROCESSING":
        if time.time() > deadline:
            raise GeminiError("Gemini xử lý video quá lâu.")
        if progress:
            progress("Gemini đang xử lý video đã tải lên...")
        time.sleep(5)
        r = requests.get(f"{BASE}/v1beta/{info['name']}", headers=_headers(), timeout=30)
        if r.status_code != 200:
            raise GeminiError(f"Không kiểm tra được file: {_err(r)}")
        info = r.json()
    if info.get("state") != "ACTIVE":
        raise GeminiError(f"File không dùng được (state={info.get('state')}).")
    return {"mime_type": mime, "file_uri": info["uri"]}


def generate_image(prompt: str, aspect: str, refs: list[Path] | None = None) -> bytes:
    parts = []
    for ref in refs or []:
        parts.append({"inline_data": {"mime_type": "image/jpeg" if ref.suffix.lower() in (".jpg", ".jpeg") else "image/png",
                                      "data": base64.b64encode(ref.read_bytes()).decode()}})
    parts.append({"text": prompt})
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}}}
    try:
        resp, _ = _call_with_fallback(image_models(), body)
    except GeminiError as exc:
        if "imageConfig" not in str(exc) and "aspect" not in str(exc).lower():
            raise
        body["generationConfig"].pop("imageConfig")
        resp, _ = _call_with_fallback(image_models(), body)
    for cand in resp.get("candidates") or []:
        for p in cand.get("content", {}).get("parts", []):
            data = p.get("inlineData") or p.get("inline_data")
            if data and data.get("data"):
                return base64.b64decode(data["data"])
    raise GeminiError("Gemini không trả về ảnh (có thể prompt bị chặn).")
