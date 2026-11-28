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
    p = store.create("Đêm Đà Lạt", {})
    store.update(p["id"], lambda pr: pr.update(source={"file": "source.mp4", "original_name": "Đêm Đà Lạt: tập 1.mp4"}))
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
        # named after the uploaded video + "lồng tiếng"; the ':' Windows forbids is dropped, Vietnamese is kept
        assert folder.parent == TMP / "xuat" and folder.name == "Đêm Đà Lạt tập 1 - lồng tiếng"
        assert set(e["files"]) == {"Đêm Đà Lạt tập 1 - lồng tiếng.mp4", "phu_de_tieng_viet.srt", "kich_ban_moi.md",
                                   "thong_tin_phim.txt", "anh_khung_canh/canh_01.jpg"}
        dl = c.get(f"/api/projects/{p['id']}/files/render/video_final.mp4?download=1")
        assert "l%E1%BB%93ng%20ti%E1%BA%BFng.mp4" in dl.headers["content-disposition"]
        z = c.get(f"/api/projects/{p['id']}/export.zip")
        assert z.status_code == 200
        zp = TMP / "dl.zip"; zp.write_bytes(z.content)
        assert len(zipfile.ZipFile(zp).namelist()) == 5
        # re-export replaces the same folder instead of piling up copies
        e2 = c.post(f"/api/projects/{p['id']}/export").json()["export"]
        assert e2["folder"] == e["folder"] and len(list((TMP / "xuat").iterdir())) == 2  # folder + zip

        # a second project from a video with the same name must not overwrite the first export
        q = store.create("x", {})
        qd = store.project_dir(q["id"]); (qd / "render").mkdir(parents=True)
        (qd / "render" / "video_final.mp4").write_bytes((d / "render" / "video_final.mp4").read_bytes())
        store.update(q["id"], lambda pr: pr.update(source={"file": "s.mp4", "original_name": "Đêm Đà Lạt: tập 1.mp4"},
                                                   render={"video": "render/video_final.mp4"}, review={"decision": "PASS"},
                                                   approval={"approved": True}))
        e3 = c.post(f"/api/projects/{q['id']}/export").json()["export"]
        assert Path(e3["folder"]).name == "Đêm Đà Lạt tập 1 - lồng tiếng (2)" and Path(e["folder"]).exists()
