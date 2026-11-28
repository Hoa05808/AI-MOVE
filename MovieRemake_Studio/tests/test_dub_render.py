"""Dub-mode stage 4 on a synthetic video (Edge TTS needs Internet; no Gemini, no demucs)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="remake_dub_"))
os.environ["DATA_DIR"] = str(TMP / "data")
os.environ["GEMINI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402
from app import store, video  # noqa: E402
from app.main import app  # noqa: E402


def test_dub_render():
    src = TMP / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=s=540x960:r=25:d=8", "-f", "lavfi", "-i", "sine=f=300:d=8",
                    "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src)], check=True, capture_output=True)
    with TestClient(app) as c:
        # rights confirmation is mandatory for dub mode
        assert c.post("/api/projects", data={"mode": "dub"}, files={"file": ("a.mp4", src.read_bytes(), "video/mp4")}).status_code == 400
        r = c.post("/api/projects", data={"mode": "dub", "rights_confirmed": "true"}, files={"file": ("a.mp4", src.read_bytes(), "video/mp4")})
        assert r.status_code == 200, r.text
        pid = r.json()["id"]
        d = store.project_dir(pid)
        (d / "work").mkdir()
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=f=500:d=8", "-ac", "2", "-ar", "44100", str(d / "work" / "nen_khong_loi.wav")],
                       check=True, capture_output=True)

        def setup(p):
            p["analysis"] = {"summary": "x"}
            p["transcript"] = [
                {"start": 0.5, "end": 2.0, "speaker": "Cô gái", "text": "你好", "vi": "Xin chào", "dub": "Chào anh, lâu rồi không gặp."},
                {"start": 2.2, "end": 3.0, "speaker": "Chàng trai", "text": "好久不见", "vi": "Lâu rồi không gặp",
                 "dub": "Ừ, lâu thật đấy, em vẫn khoẻ chứ, dạo này công việc thế nào rồi?"},  # too long for its slot → must be sped up
                {"start": 5.0, "end": 7.0, "speaker": "Cô gái", "text": "我很好", "vi": "Em khoẻ", "dub": "Em vẫn ổn."}]
            p["dub"] = {"voices": {"Cô gái": {"voice": "vi-VN-HoaiMyNeural", "rate": 0, "pitch": 0, "gender": "nữ", "age": 25},
                                   "Chàng trai": {"voice": "vi-VN-NamMinhNeural", "rate": 0, "pitch": 0, "gender": "nam", "age": 28}},
                        "band": {"present": True, "top": 0.82, "bottom": 0.92}, "bg_volume": 0.8, "background": "work/nen_khong_loi.wav"}
            for s in ("recognize", "translate", "script"):
                store.set_stage(p, s, "completed", "test")
        store.update(pid, setup)
        assert c.post(f"/api/projects/{pid}/run", json={"stage": "render", "continue": True}).status_code == 200
        deadline = time.time() + 300
        while True:
            p = c.get(f"/api/projects/{pid}").json()
            if p["job"]["status"] in ("completed", "failed") or time.time() > deadline:
                break
            time.sleep(2)
        assert p["job"]["status"] == "completed", p["job"]
        final = d / p["render"]["video"]
        assert video.video_size(final) == (540, 960) and video.has_audio(final)
        assert abs(video.duration(final) - 8.0) < 0.3
        srt = (d / p["render"]["srt"]).read_text(encoding="utf-8-sig")
        # the long second line had to finish before the third line starts at 5.0 s
        second_end = srt.split("\n\n")[1].splitlines()[1].split(" --> ")[1]
        h, m, rest = second_end.split(":"); s_, ms = rest.split(",")
        assert int(s_) + int(ms) / 1000 <= 5.0
        assert p["review"]["decision"] in ("REVIEW", "PASS")
        print("\n", p["stages"]["render"]["message"], "|", p["review"]["decision"])
