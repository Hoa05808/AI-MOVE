"""Offline check of the export folder + zip (no network)."""
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="remake_export_"))
os.environ["DATA_DIR"] = str(TMP / "data")
os.environ["EXPORT_DIR"] = str(TMP / "xuat")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402
from app import store  # noqa: E402
from app.main import app  # noqa: E402


def test_export_folder_and_zip():
    p = store.create("Phim thử", {})
    d = store.project_dir(p["id"])
    (d / "render" / "images").mkdir(parents=True)
    (d / "work").mkdir()
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x568:d=1", "-f", "lavfi", "-i", "sine",
                    "-t", "1", "-shortest", str(d / "render" / "video_final.mp4")], check=True, capture_output=True)
    (d / "render" / "phu_de_vi.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nXin chào\n", encoding="utf-8")
    (d / "render" / "images" / "scene_01.jpg").write_bytes(b"\xff\xd8fake")
    (d / "work" / "kich_ban_moi.md").write_text("# Đêm Đà Lạt", encoding="utf-8")

    def setup(pr):
        pr["script"] = {"title": "Đêm Đà Lạt", "logline": "Thử", "characters": [], "scenes": []}
        pr["render"] = {"video": "render/video_final.mp4", "srt": "render/phu_de_vi.srt", "scene_images": ["render/images/scene_01.jpg"],
                        "duration": 1, "size": "320x568"}
        pr["review"] = {"decision": "PASS", "score": 100, "findings": [], "note": ""}
    store.update(p["id"], setup)

    with TestClient(app) as c:
        assert c.get(f"/api/projects/{p['id']}/export.zip").status_code == 404  # not approved yet
        assert c.post(f"/api/projects/{p['id']}/export").status_code == 403
        r = c.post(f"/api/projects/{p['id']}/approve", json={"approved": True, "confirm_watched": True})
        assert r.status_code == 200, r.text
        e = r.json()["export"]
        folder = Path(e["folder"])
        assert folder.parent == TMP / "xuat" and folder.name.startswith("Dem_Da_Lat_")
        assert set(e["files"]) == {"Dem_Da_Lat.mp4", "phu_de_tieng_viet.srt", "kich_ban_moi.md", "thong_tin_phim.txt", "anh_khung_canh/canh_01.jpg"}
        z = c.get(f"/api/projects/{p['id']}/export.zip")
        assert z.status_code == 200
        zp = TMP / "dl.zip"; zp.write_bytes(z.content)
        assert len(zipfile.ZipFile(zp).namelist()) == 5
        # re-export replaces the same folder instead of piling up copies
        e2 = c.post(f"/api/projects/{p['id']}/export").json()["export"]
        assert e2["folder"] == e["folder"] and len(list((TMP / "xuat").iterdir())) == 2  # folder + zip
