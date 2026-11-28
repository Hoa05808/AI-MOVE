"""Real stock footage from Pixabay and/or Pexels (both free for commercial use; credits are kept anyway)."""
import time
from pathlib import Path

import requests

from app.config import settings


class StockError(RuntimeError):
    pass


def _keys() -> dict:
    s = settings()
    return {k: v for k, v in (("pixabay", s["PIXABAY_API_KEY"].strip()), ("pexels", s["PEXELS_API_KEY"].strip())) if v}


def has_key() -> bool:
    return bool(_keys())


def _key():
    if not _keys():
        raise StockError("Chưa có key thư viện video. Lấy key Pixabay miễn phí (pixabay.com/api/docs) hoặc Pexels rồi dán vào "
                         "Cài đặt — hoặc chuyển Nguồn hình ảnh sang 'Ảnh AI vẽ' trong tab Tuỳ chọn.")


def _get(url: str, **kw) -> requests.Response:
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=30, **kw)
        except requests.RequestException as exc:
            last = str(exc)
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code == 200:
            return r
        if r.status_code in (400, 401, 403):
            raise StockError(f"Key thư viện video không hợp lệ hoặc bị từ chối (HTTP {r.status_code}). Kiểm tra lại trong Cài đặt.")
        last = f"HTTP {r.status_code}"
        time.sleep(15 if r.status_code == 429 else 3 * (attempt + 1))
    raise StockError(f"Thư viện video lỗi: {last}")


def _pixabay(query: str, key: str) -> list[dict]:
    r = _get("https://pixabay.com/api/videos/", params={"key": key, "q": query[:100], "per_page": 30, "safesearch": "true"})
    out = []
    for v in r.json().get("hits", []):
        files = [f for f in (v.get("videos") or {}).values() if f.get("url") and f.get("width") and f.get("height")]
        out.append({"id": f"pb{v['id']}", "page": v.get("pageURL", ""), "author": v.get("user", ""), "provider": "Pixabay",
                    "duration": float(v.get("duration") or 0), "files": [{"url": f["url"], "w": f["width"], "h": f["height"]} for f in files]})
    return out


def _pexels(query: str, key: str, orientation: str) -> list[dict]:
    r = _get("https://api.pexels.com/videos/search", headers={"Authorization": key},
             params={"query": query, "orientation": orientation, "per_page": 30, "size": "medium"})
    out = []
    for v in r.json().get("videos", []):
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")]
        out.append({"id": f"px{v['id']}", "page": v.get("url", ""), "author": (v.get("user") or {}).get("name", ""), "provider": "Pexels",
                    "duration": float(v.get("duration") or 0), "files": [{"url": f["link"], "w": f["width"], "h": f["height"]} for f in files]})
    return out


def search(query: str, orientation: str) -> list[dict]:
    keys, results, errors = _keys(), [], []
    for name, key in keys.items():
        try:
            results += _pixabay(query, key) if name == "pixabay" else _pexels(query, key, orientation)
        except StockError as exc:
            errors.append(str(exc))
    if errors and not results and len(errors) == len(keys):
        raise StockError(" | ".join(errors))
    return results


def _best_file(item: dict, w: int, h: int) -> dict | None:
    files = item["files"]
    if not files:
        return None
    need = min(w, h)
    big = [f for f in files if min(f["w"], f["h"]) >= need]
    return min(big, key=lambda f: f["w"] * f["h"]) if big else max(files, key=lambda f: f["w"] * f["h"])


def _variants(query: str) -> list[str]:
    words = query.split()
    out = [query]
    if len(words) > 4:
        out.append(" ".join(words[:4]))
    if len(words) > 2:
        out.append(" ".join(words[:2]))
    return list(dict.fromkeys(out))


def find_clip(query: str, w: int, h: int, used: set, min_seconds: float) -> dict:
    """Best unused clip: right orientation first (no awkward crop), long enough, else shorter query."""
    _key()
    portrait = h > w
    fallback = None
    for q in _variants(query):
        ranked = []
        for item in search(q, "portrait" if portrait else "landscape"):
            f = _best_file(item, w, h)
            if not f:
                continue
            same_orientation = (f["h"] > f["w"]) == portrait
            ranked.append((item["id"] in used, not same_orientation, item["duration"] < min(min_seconds, 6), item, f))
        ranked.sort(key=lambda x: x[:3])
        for in_used, _wrong, _short, item, f in ranked:
            clip = {"id": item["id"], "url": f["url"], "page": item["page"], "author": item["author"],
                    "provider": item["provider"], "duration": item["duration"], "query": q}
            if not in_used:
                return clip
            fallback = fallback or clip
    if fallback:
        return fallback
    raise StockError(f"Không tìm thấy video phù hợp cho: “{query}”. Sửa “cảnh quay” của câu này trong tab Kịch bản mới rồi dựng lại.")


def download(item: dict, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{item['id']}.mp4"
    if out.exists() and out.stat().st_size > 10_000:
        return out
    tmp = out.with_suffix(".part")
    last = None
    for attempt in range(3):
        try:
            with requests.get(item["url"], stream=True, timeout=120, headers={"User-Agent": "MovieRemakeStudio/1.0"}) as r:
                r.raise_for_status()
                with tmp.open("wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
            tmp.replace(out)
            return out
        except requests.RequestException as exc:
            tmp.unlink(missing_ok=True)
            last = exc
            time.sleep(5 * (attempt + 1))
    raise StockError(f"Tải video thất bại: {last}")
