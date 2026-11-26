from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
def _resolve(p: str) -> Path:
    # Relative paths in .env are relative to the app folder, not the current working directory.
    path = Path(p)
    return (path if path.is_absolute() else BASE_DIR / path).resolve()

DATA_DIR = _resolve(os.getenv("DATA_DIR", "data"))
DB_PATH = DATA_DIR / "database.sqlite3"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DB_PATH.as_posix()}")
if DATABASE_URL.startswith("sqlite:///./") or DATABASE_URL.startswith("sqlite:///../"):
    DATABASE_URL = "sqlite:///" + _resolve(DATABASE_URL[len("sqlite:///"):]).as_posix()
APP_NAME = os.getenv("APP_NAME", "Movie Translator Business System")
APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("APP_PORT", "8765"))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "2048"))
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
PIPER_EXE = os.getenv("PIPER_EXE", "")
PIPER_VOICE = os.getenv("PIPER_VOICE", "")
for folder in [DATA_DIR, DATA_DIR / "projects", DATA_DIR / "license_documents", DATA_DIR / "exports"]:
    folder.mkdir(parents=True, exist_ok=True)
