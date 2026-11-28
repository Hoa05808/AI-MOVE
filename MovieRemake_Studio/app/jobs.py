"""One background worker: jobs run one at a time so a weak PC is never overloaded."""
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

from app import store

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="remake-worker")


class Busy(Exception):
    pass


def _job_update(pid: str, **fields):
    def fn(p):
        if p.get("job"):
            p["job"].update(fields)
    try:
        store.update(pid, fn)
    except KeyError:
        pass  # project deleted meanwhile


def start(pid: str, label: str, steps: list[tuple[str | None, callable]]):
    """steps: list of (stage_name or None, fn(prog) -> message)."""
    job_id = uuid.uuid4().hex[:8]

    def claim(p):
        if p.get("job") and p["job"]["status"] in ("queued", "running"):
            raise Busy("Dự án đang có tác vụ chạy, hãy chờ xong.")
        p["job"] = {"id": job_id, "label": label, "status": "queued", "progress": 0, "stage": None,
                    "message": "Đang chờ tới lượt...", "error": "", "started": store.now()}
    store.update(pid, claim)
    _executor.submit(_run, pid, job_id, steps)
    return job_id


def _run(pid: str, job_id: str, steps):
    for stage, fn in steps:
        def prog(pct, msg, stage=stage):
            _job_update(pid, progress=int(pct), message=msg)
            if stage:
                store.update(pid, lambda p: p["stages"][stage].update(message=msg))
        try:
            _job_update(pid, status="running", stage=stage, progress=0, message="Bắt đầu...")
            if stage:
                store.update(pid, lambda p: (store.set_stage(p, stage, "running", "Đang chạy..."), store.invalidate_after(p, stage)))
            message = fn(prog) or "Xong."
            if stage:
                store.update(pid, lambda p: store.set_stage(p, stage, "completed", message))
        except Exception as exc:
            traceback.print_exc()
            err = str(exc)
            try:
                if stage:
                    store.update(pid, lambda p: store.set_stage(p, stage, "failed", err))
            except KeyError:
                return
            _job_update(pid, status="failed", progress=100, message="Tác vụ dừng vì lỗi.", error=err, finished=store.now())
            return
    _job_update(pid, status="completed", progress=100, message="Hoàn tất.", finished=store.now())


def recover_on_startup():
    for p in store.all_projects():
        if p.get("job") and p["job"]["status"] in ("queued", "running"):
            def fn(pr):
                pr["job"].update(status="failed", error="Ứng dụng đã tắt khi tác vụ đang chạy. Hãy chạy lại.")
                for s in pr["stages"].values():
                    if s["status"] == "running":
                        s.update(status="failed", message="Bị gián đoạn, hãy chạy lại.")
            store.update(p["id"], fn)
