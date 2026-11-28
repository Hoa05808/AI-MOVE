"""Stop button: a running FFmpeg job is killed at once, a queued job is skipped, the next project then runs."""
import os
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="remake_cancel_"))
os.environ["DATA_DIR"] = str(TMP / "data")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import jobs, store, video  # noqa: E402


def _wait(pid, statuses, limit=30):
    end = time.time() + limit
    while time.time() < end:
        j = store.get(pid)["job"]
        if j["status"] in statuses:
            return j
        time.sleep(0.2)
    return store.get(pid)["job"]


def test_stop_running_and_queued():
    a, b, c = (store.create(n, {}) for n in ("A", "B", "C"))
    out = TMP / "long.mp4"

    def long_ffmpeg(prog):  # ~a minute of encoding on this PC unless killed
        prog(5, "encoding")
        video.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=s=1280x720:r=25:d=600", "-c:v", "libx264", "-preset", "slow", str(out)])
        return "should not finish"

    def quick(prog):
        prog(50, "quick")
        return "done"

    jobs.start(a["id"], "A", [("recognize", long_ffmpeg)])
    jobs.start(b["id"], "B", [("recognize", quick)])
    jobs.start(c["id"], "C", [("recognize", quick)])
    assert _wait(a["id"], ("running",))["status"] == "running"
    time.sleep(1.5)  # let ffmpeg actually start

    assert jobs.cancel(b["id"])["job"]["status"] == "cancelled"   # queued → removed from the queue
    t0 = time.time()
    jobs.cancel(a["id"])                                          # running → ffmpeg killed
    ja = _wait(a["id"], ("cancelled", "failed", "completed"))
    assert ja["status"] == "cancelled" and time.time() - t0 < 5, ja
    assert store.get(a["id"])["stages"]["recognize"]["status"] == "pending"

    jc = _wait(c["id"], ("completed", "failed"))                  # next in line runs right away
    assert jc["status"] == "completed"
    assert store.get(b["id"])["stages"]["recognize"]["status"] == "pending"   # skipped job never ran

    # a stopped project can be started again
    jobs.start(b["id"], "B again", [("recognize", quick)])
    assert _wait(b["id"], ("completed",))["status"] == "completed"
