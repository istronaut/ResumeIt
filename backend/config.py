"""Backend configuration loaded from environment variables and defaults."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BASE_DIR / ".env", override=False)

STORAGE_DIR = BASE_DIR / "storage"
DB_PATH = Path(os.getenv("RESUMEIT_DB_PATH", str(STORAGE_DIR / "resumeit.db")))
SECRETS_PATH = STORAGE_DIR / ".secrets.json"
TEMPLATES_DIR = STORAGE_DIR / "templates"
UPLOADS_DIR = STORAGE_DIR / "uploads"
OUTPUT_DIR = STORAGE_DIR / "output"

for _d in (STORAGE_DIR, TEMPLATES_DIR, UPLOADS_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# LLM Configuration
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "meta/llama-3.3-70b-instruct").strip()
NVIDIA_BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").strip().rstrip("/")
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").strip().rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "").strip()

# Web Search Providers (optional standalone fallbacks)
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
BRAVE_SEARCH_API_KEY = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()

# Optional GitHub Read-Only Token
ENV_GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()

# Safety & Budget Constants
RESEARCH_CACHE_TTL_DAYS = 30
MAX_WEB_FETCH_BYTES = 2 * 1024 * 1024  # 2 MB
WEB_FETCH_TIMEOUT_SECONDS = 15.0
MAX_CODE_FILES_PER_REPO = 12
MAX_CODE_BYTES_PER_REPO = 24 * 1024  # 24 KB
MAX_LOCAL_FILE_READ_BYTES = 256 * 1024  # 256 KB
LATEX_COMPILE_TIMEOUT_SECONDS = 15.0
DEFAULT_DEEP_VERIFY_TOP_K = 5
CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
]


def is_real_key(value: str) -> bool:
    """Returns False for empty or placeholder .env.example values."""
    if not value:
        return False
    lowered = value.lower()
    placeholders = ("your_", "_here", "changeme", "replace_me", "xxx")
    return not any(p in lowered for p in placeholders)
