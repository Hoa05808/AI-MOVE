"""Copies an approved film and everything that belongs with it into its own folder (and a zip)."""
import re
import shutil
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path

from app import store
from app.config import export_dir


def safe_name(title: str) -> str:
    """Folder-safe name without Vietnamese diacritics (avoids trouble with old tools and zip readers)."""
    t = title.replace("đ", "d").replace("Đ", "D")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9 _-]+", "", t).strip().replace(" ", "_")
    return t[:60] or "phim"


def _info_text(p: dict) -> str:
    s, r, rv = p.get("script") or {}, p.get("render") or {}, p.get("review") or {}
    names = {c["id"]: c["name"] for c in s.get("characters", [])}
    out = [
        f"TÊN PHIM: {s.get('title', p['title'])}",
        f"GIỚI THIỆU: {s.get('logline', '')}",
        f"Bối cảnh: {p['options']['setting']} · Phong cách: {p['options']['style']} · Khung hình: {p['options']['aspect']}",
        f"Thời lượng: {r.get('duration', '?')} giây · Kích thước: {r.get('size', '?')}",
        f"Kiểm duyệt tự động: {rv.get('decision', '?')} ({rv.get('score', '?')}/100)",
        f"Người dùng duyệt lúc: {(p.get('approval') or {}).get('at', '')}",
        f"Video gốc tham khảo: {(p.get('source') or {}).get('original_name', '')}",
        "",
        "NHÂN VẬT:",
    ]
    out += [f"- {c['name']} ({c.get('gender', '')}, {c.get('age', '')}): {c.get('role', '')}" for c in s.get("characters", [])]
    out += ["", "GỢI Ý CAPTION ĐĂNG BÀI:", f"{s.get('title', '')} — {s.get('logline', '')}", "",
            "KỊCH BẢN RÚT GỌN:"]
    for i, sc in enumerate(s.get("scenes", []), 1):
        out.append(f"\nCảnh {i} — {sc.get('location', '')}")
        out += [f"  {names.get(l['speaker'], 'Người dẫn chuyện')}: {l['text']}" for l in sc.get("lines", [])]
    return "\n".join(out) + "\n"


def export(pid: str) -> dict:
    p = store.get(pid)
    if not (p.get("approval") or {}).get("approved"):
        raise PermissionError("Video chưa được duyệt ở bước 5.")
    r = p.get("render") or {}
    src_dir = store.project_dir(pid)
    video = src_dir / r.get("video", "")
    if not r.get("video") or not video.exists():
        raise FileNotFoundError("Không tìm thấy video đã dựng.")

    base = export_dir()
    base.mkdir(parents=True, exist_ok=True)
    name = safe_name((p.get("script") or {}).get("title") or p["title"])
    old = (p.get("export") or {}).get("folder")
    folder = Path(old) if old and Path(old).parent == base else base / f"{name}_{datetime.now():%Y%m%d_%H%M}"
    if folder.exists():
        shutil.rmtree(folder)  # re-export replaces this project's previous export only
    folder.mkdir(parents=True)

    shutil.copy2(video, folder / f"{name}.mp4")
    extras = {r.get("srt", ""): "phu_de_tieng_viet.srt", "work/kich_ban_moi.md": "kich_ban_moi.md",
              "work/ban_dich_goc_vi.srt": "tham_khao_ban_dich_goc.srt"}
    for rel, dst in extras.items():
        f = src_dir / rel
        if rel and f.is_file():
            shutil.copy2(f, folder / dst)
    imgs = [src_dir / x for x in r.get("scene_images", []) if (src_dir / x).is_file()]
    if imgs:
        (folder / "anh_khung_canh").mkdir()
        for i, img in enumerate(imgs, 1):
            shutil.copy2(img, folder / "anh_khung_canh" / f"canh_{i:02d}{img.suffix}")
    (folder / "thong_tin_phim.txt").write_text(_info_text(p), encoding="utf-8-sig")
    if r.get("shots"):
        credits = ["Cảnh quay sử dụng (giấy phép miễn phí, dùng thương mại được):", ""]
        seen = set()
        for s in r["shots"]:
            if s["page"] in seen:
                continue
            seen.add(s["page"])
            credits.append(f"- {s.get('provider', '')} · {s.get('author', '')} · {s['page']}")
        (folder / "nguon_canh_quay.txt").write_text("\n".join(credits) + "\n", encoding="utf-8-sig")

    zip_path = folder.with_suffix(".zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:  # mp4/jpg are already compressed
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, f"{folder.name}/{f.relative_to(folder).as_posix()}")
    if old and Path(old) != folder:
        Path(old).with_suffix(".zip").unlink(missing_ok=True)

    info = {"folder": str(folder), "zip": str(zip_path), "at": store.now(),
            "files": sorted(f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file())}
    store.update(pid, lambda pr: pr.update(export=info))
    return info
