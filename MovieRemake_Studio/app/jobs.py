"""One background worker: jobs run one at a time so a weak PC is never overloaded.

Jobs can be stopped: a queued job is skipped when its turn comes; a running job stops at its next progress
report, and any FFmpeg/demucs process it is waiting on is killed immediately.
"""
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

from app import store

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="remake-worker")
_cancel: dict[str, threading.Event] = {}
_procs: dict[str, object] = {}
_lock = threading.Lock()
_local = threading.local()


class Busy(Exception):
    pass


class Cancelled(Exception):
    pass


def _flag(job_id: str) -> threading.Event:
    with _lock:
        return _cancel.setdefault(job_id, threading.Event())


def current_job() -> str | None:
    return getattr(_local, "job_id", None)


def check():
    """Raise Cancelled if the job running on this thread was asked to stop."""
    jid = current_job()
    if jid and _flag(jid).is_set():
        raise Cancelled()


def register_proc(proc):
    jid = current_job()
    if jid:
        with _lock:
            _procs[jid] = proc
        if _flag(jid).is_set():
            proc.kill()


def unregister_proc(proc):
    jid = current_job()
    if jid:
        with _lock:
            if _procs.get(jid) is proc:
                _procs.pop(jid, None)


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
            raise Busy("Dự án đang có tác vụ chạy, hãy chờ xong hoặc bấm Dừng.")
        p["job"] = {"id": job_id, "label": label, "status": "queued", "progress": 0, "stage": None,
                    "message": "Đang chờ tới lượt...", "error": "", "started": store.now()}
    store.update(pid, claim)
    _flag(job_id)
    _executor.submit(_run, pid, job_id, steps)
    return job_id


def cancel(pid: str) -> dict:
    p = store.get(pid)
    job = p.get("job")
    if not job or job["status"] not in ("queued", "running"):
        raise ValueError("Dự án không có tác vụ nào đang chạy.")
    _flag(job["id"]).set()
    if job["status"] == "queued":
        _job_update(pid, status="cancelled", message="Đã bỏ khỏi hàng chờ.", finished=store.now())
    else:
        _job_update(pid, cancel_requested=True, message="Đang dừng...")
        with _lock:
            proc = _procs.get(job["id"])
        if proc:
            try:
                proc.kill()
            except Exception:
                pass
    return store.get(pid)


def _run(pid: str, job_id: str, steps):
    _local.job_id = job_id
    try:
        if _flag(job_id).is_set():
            return  # stopped while waiting in the queue
        try:
            if (store.get(pid).get("job") or {}).get("id") != job_id:
                return
        except KeyError:
            return  # project deleted while queued
        for stage, fn in steps:
            def prog(pct, msg, stage=stage):
                check()
                _job_update(pid, progress=int(pct), message=msg)
                if stage:
                    store.update(pid, lambda p: p["stages"][stage].update(message=msg))
            try:
                check()
                _job_update(pid, status="running", stage=stage, progress=0, message="Bắt đầu...")
                if stage:
                    store.update(pid, lambda p: (store.set_stage(p, stage, "running", "Đang chạy..."), store.invalidate_after(p, stage)))
                message = fn(prog) or "Xong."
                check()
                if stage:
                    store.update(pid, lambda p: store.set_stage(p, stage, "completed", message))
            except Exception as exc:
                stopped = isinstance(exc, Cancelled) or _flag(job_id).is_set()
                if not stopped:
                    traceback.print_exc()
                err = str(exc)
                try:
                    if stage:
                        store.update(pid, lambda p: store.set_stage(p, stage, "pending" if stopped else "failed",
                                                                    "Đã dừng theo yêu cầu." if stopped else err))
                except KeyError:
                    return
                if stopped:
                    _job_update(pid, status="cancelled", progress=0, message="Đã dừng theo yêu cầu.", error="", finished=store.now())
                else:
                    _job_update(pid, status="failed", progress=100, message="Tác vụ dừng vì lỗi.", error=err, finished=store.now())
                return
        _job_update(pid, status="completed", progress=100, message="Hoàn tất.", finished=store.now())
    finally:
        _local.job_id = None
        with _lock:
            _cancel.pop(job_id, None)
            _procs.pop(job_id, None)


def recover_on_startup():
    for p in store.all_projects():
        if p.get("job") and p["job"]["status"] in ("queued", "running"):
            def fn(pr):
                pr["job"].update(status="failed", error="Ứng dụng đã tắt khi tác vụ đang chạy. Hãy chạy lại.")
                for s in pr["stages"].values():
                    if s["status"] == "running":
                        s.update(status="failed", message="Bị gián đoạn, hãy chạy lại.")
            store.update(p["id"], fn)
