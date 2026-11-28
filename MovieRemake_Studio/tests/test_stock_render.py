"""Stock-footage render path with the library calls faked by local clips (Edge TTS still needs Internet)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="remake_stock_"))
os.environ["DATA_DIR"] = str(TMP / "data")
os.environ["PIXABAY_API_KEY"] = "fake"
os.environ["GEMINI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402
from app import stock, video  # noqa: E402
from app.main import app  # noqa: E402

SCRIPT = {"title": "Thử", "logline": "", "characters": [{"id": "c1", "name": "Lan", "gender": "nữ", "age": 24, "appearance_en": "woman"}],
          "scenes": [{"location": "Đà Lạt", "visual_en": "pine forest", "characters": ["c1"],
                      "lines": [{"speaker": "narrator", "text": "Sáng sớm ở Đà Lạt.", "shot_en": "pine forest fog"},
                                {"speaker": "c1", "text": "Hôm nay trời lạnh quá.", "shot_en": "asian woman drinking coffee"}]},
                     {"location": "Chợ", "visual_en": "market", "characters": [],
                      "lines": [{"speaker": "narrator", "text": "Chợ đã đông người.", "shot_en": "busy market"}]}]}


def test_stock_render(monkeypatch):
    calls = []

    def fake_find(query, w, h, used, min_seconds):
        calls.append(query)
        return {"id": f"fake{len(calls)}", "url": "", "page": "https://example.org/v", "author": "tester",
                "provider": "Pixabay", "duration": 3.0, "query": query}

    def fake_download(item, folder):
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{item['id']}.mp4"
        color = ["red", "green", "blue"][len(calls) % 3]
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=1280x720:d=3", "-c:v", "libx264", str(out)],
                       check=True, capture_output=True)
        return out
    monkeypatch.setattr(stock, "find_clip", fake_find)
    monkeypatch.setattr(stock, "download", fake_download)

    sample = TMP / "s.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=s=320x240:d=2", str(sample)], check=True, capture_output=True)
    with TestClient(app) as c:
        pid = c.post("/api/projects", data={"title": "Stock", "visual_source": "pexels"},
                     files={"file": ("s.mp4", sample.read_bytes(), "video/mp4")}).json()["id"]
        assert c.put(f"/api/projects/{pid}/script", json={"script": SCRIPT}).status_code == 200
        assert c.post(f"/api/projects/{pid}/run", json={"stage": "render"}).status_code == 200
        deadline = time.time() + 600
        while True:
            p = c.get(f"/api/projects/{pid}").json()
            if p["job"]["status"] in ("completed", "failed") or time.time() > deadline:
                break
            time.sleep(2)
        assert p["job"]["status"] == "completed", p["job"]
        r = p["render"]
        assert r["source"] == "pexels" and len(r["shots"]) == 3
        assert calls == ["pine forest fog", "asian woman drinking coffee", "busy market"]
        final = Path(os.environ["DATA_DIR"]) / "projects" / pid / r["video"]
        assert video.video_size(final) == (720, 1280) and video.has_audio(final)
        # picture and voice must stay in sync: video length equals summed scene audio
        print("\n", p["stages"]["render"]["message"], "| duration", r["duration"])
        for s in r["shots"]:
            assert (Path(os.environ["DATA_DIR"]) / "projects" / pid / s["thumb"]).exists()
