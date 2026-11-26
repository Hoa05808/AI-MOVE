import requests
from app.config import OLLAMA_URL, OLLAMA_MODEL

def ollama_status():
    try:
        r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=4)
        r.raise_for_status()
        models = [x.get("name", "") for x in r.json().get("models", [])]
        return {"ok": True, "model": OLLAMA_MODEL, "models": models, "model_present": any(x == OLLAMA_MODEL or x.startswith(OLLAMA_MODEL + ":") for x in models)}
    except Exception as exc:
        return {"ok": False, "model": OLLAMA_MODEL, "error": str(exc)}

def generate(prompt: str, system: str = "Bạn là trợ lý sản xuất nội dung tiếng Việt.") -> str:
    payload = {"model": OLLAMA_MODEL, "messages": [{"role":"system","content":system},{"role":"user","content":prompt}], "stream":False, "options":{"temperature":0.35}}
    r = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=600)
    r.raise_for_status()
    return r.json().get("message", {}).get("content", "").strip()
