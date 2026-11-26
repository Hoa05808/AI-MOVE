from concurrent.futures import ThreadPoolExecutor
from threading import Lock

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mtv2-worker")
_lock = Lock()

def submit(fn, *args, **kwargs):
    with _lock:
        return _executor.submit(fn, *args, **kwargs)
