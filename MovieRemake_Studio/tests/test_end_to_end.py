"""Online end-to-end check of stages 4-5 (Pollinations + Edge TTS + FFmpeg) with a hand-written script.
Stages 1-3 need a Gemini key, so they are not exercised here. Run: .venv\\Scripts\\python -m pytest -s tests"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DATA = Path(tempfile.mkdtemp(prefix="remake_test_"))
os.environ["DATA_DIR"] = str(DATA)
os.environ["IMAGE_PROVIDER"] = "pollinations"
os.environ["GEMINI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

SCRIPT = {
    "title": "Chiếc ô bỏ quên", "logline": "Một chiếc ô bỏ quên nối lại hai người lạ ở Hội An.",
    "inspiration_note": "Test",
    "characters": [
        {"id": "c1", "name": "Lan", "gender": "nữ", "age": 24, "role": "thợ may",
         "appearance_en": "young Vietnamese woman, long black hair, white ao dai"},
        {"id": "c2", "name": "Minh", "gender": "nam", "age": 27, "role": "nhiếp ảnh gia",
         "appearance_en": "young Vietnamese man, short hair, beige shirt, camera on neck"},
    ],
    "scenes": [
        {"location": "Phố cổ Hội An", "time_of_day": "chiều mưa", "summary": "Lan nhặt chiếc ô",
         "visual_en": "rainy old street with yellow walls and lanterns, woman holding a red umbrella", "characters": ["c1"],
         "lines": [{"speaker": "narrator", "text": "Chiều hôm ấy, Hội An mưa không ngớt."},
                   {"speaker": "c1", "text": "Ai lại để quên chiếc ô đẹp thế này nhỉ?"}]},
        {"location": "Quán cà phê ven sông Hoài", "time_of_day": "tối", "summary": "Minh tìm lại ô",
         "visual_en": "cozy riverside cafe at night, lanterns reflecting on the river, man and woman talking", "characters": ["c1", "c2"],
         "lines": [{"speaker": "c2", "text": "Xin lỗi, hình như đó là ô của tôi."},
                   {"speaker": "c1", "text": "Vậy anh phải mời tôi một ly cà phê rồi."}]},
    ],
}


def test_render_and_review():
    sample = DATA / "sample.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25", "-f", "lavfi", "-i", "sine=f=440",
                    "-t", "4", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(sample)], check=True, capture_output=True)
    with TestClient(app) as c:
        # oversize guard + bad extension
        assert c.post("/api/projects", files={"file": ("a.txt", b"x")}).status_code == 400
        r = c.post("/api/projects", data={"title": "Test", "aspect": "9:16", "scenes": "2"},
                   files={"file": ("sample.mp4", sample.read_bytes(), "video/mp4")})
        assert r.status_code == 200, r.text
        pid = r.json()["id"]
        r = c.put(f"/api/projects/{pid}/script", json={"script": SCRIPT})
        assert r.status_code == 200, r.text
        voices = {ch["id"]: ch["voice"]["voice"] for ch in r.json()["script"]["characters"]}
        assert voices == {"c1": "vi-VN-HoaiMyNeural", "c2": "vi-VN-NamMinhNeural"}
        # path traversal must be refused
        assert c.get(f"/api/projects/{pid}/files/../../config.py").status_code == 404
        assert c.post(f"/api/projects/{pid}/run", json={"stage": "render", "continue": True}).status_code == 200
        deadline = time.time() + 900
        while True:
            p = c.get(f"/api/projects/{pid}").json()
            if p["job"]["status"] in ("completed", "failed") or time.time() > deadline:
                break
            time.sleep(3)
        assert p["job"]["status"] == "completed", p["job"]
        assert p["stages"]["render"]["status"] == "completed" and p["stages"]["review"]["status"] == "completed"
        print("\nRENDER:", p["stages"]["render"]["message"])
        print("REVIEW:", p["review"]["decision"], p["review"]["score"], [f["message"] for f in p["review"]["findings"]])
        final = DATA / "projects" / pid / p["render"]["video"]
        assert final.exists() and final.stat().st_size > 50_000
        # download is blocked until approved, preview is allowed
        assert c.get(f"/api/projects/{pid}/files/{p['render']['video']}?download=1").status_code == 403
        assert c.get(f"/api/projects/{pid}/files/{p['render']['video']}").status_code == 200
        assert c.post(f"/api/projects/{pid}/approve", json={"approved": True}).status_code == 400
        assert c.post(f"/api/projects/{pid}/approve", json={"approved": True, "confirm_watched": True}).status_code == 200
        assert c.get(f"/api/projects/{pid}/files/{p['render']['video']}?download=1").status_code == 200
        print("FINAL VIDEO:", final)
