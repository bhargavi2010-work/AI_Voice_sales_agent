"""Central configuration, voice catalogs, allowlists, and runtime helpers."""

from __future__ import annotations

import logging
import os
import socket
import time
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

KNOWLEDGE_BASE_DIR = BASE_DIR / "knowledge_base"
STORAGE_DIR = BASE_DIR / "storage"
MEDIA_DIR = STORAGE_DIR / "media"
OUTPUTS_DIR = BASE_DIR / "outputs"
AUDIO_TMP_DIR = OUTPUTS_DIR / "audio"
AVATAR_CACHE_DIR = OUTPUTS_DIR / "avatar_cache"
VIDEO_DIR = OUTPUTS_DIR / "videos"
WEB_DIR = BASE_DIR / "web"
ASSETS_DIR = WEB_DIR / "assets"

for _d in (KNOWLEDGE_BASE_DIR, STORAGE_DIR, MEDIA_DIR, OUTPUTS_DIR, AUDIO_TMP_DIR, AVATAR_CACHE_DIR, VIDEO_DIR, ASSETS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Database
DB_PATH = Path(os.getenv("DB_PATH", str(STORAGE_DIR / "voxdemo.db")))
if not DB_PATH.is_absolute():
    DB_PATH = BASE_DIR / DB_PATH

# LLM / STT / Embeddings configuration
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
GEMINI_STT_MODEL: str = os.getenv("GEMINI_STT_MODEL", GEMINI_MODEL).strip()
GEMINI_EMBEDDING_MODEL: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001").strip()

# Real-Human Talking Avatar Provider (D-ID Echo real-time + Talks fallback)
DID_API_KEY: str = os.getenv("DID_API_KEY", "").strip()
DID_AGENT_ID: str = os.getenv("DID_AGENT_ID", "").strip()
HEYGEN_API_KEY: str = os.getenv("HEYGEN_API_KEY", "").strip()


def has_valid_did_key(api_key: str | None = None) -> bool:
    key = (api_key if api_key is not None else DID_API_KEY).strip()
    return bool(key) and ":" in key and len(key) >= 16


def has_valid_echo_config(api_key: str | None = None, agent_id: str | None = None) -> bool:
    aid = (agent_id if agent_id is not None else DID_AGENT_ID).strip()
    return has_valid_did_key(api_key) and bool(aid) and len(aid) >= 4


# Server & Admin Security
HOST: str = os.getenv("HOST", "0.0.0.0")
PORT: int = int(os.getenv("PORT", "8080"))
ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "admin123").strip()

# Safe CORS Origins (never combine wildcard '*' with allow_credentials=True)
_raw_origins = os.getenv("ALLOWED_ORIGINS", "").strip()
_render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
if _raw_origins:
    ALLOWED_ORIGINS: list[str] = [o.strip().rstrip("/") for o in _raw_origins.split(",") if o.strip()]
else:
    ALLOWED_ORIGINS = [
        f"http://localhost:{PORT}",
        f"http://127.0.0.1:{PORT}",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ]
    if _render_url:
        ALLOWED_ORIGINS.append(_render_url)
ALLOWED_OUTPUT_EXTENSIONS: set[str] = {".mp3", ".wav", ".mp4", ".ogg", ".webm"}

# RAG Parameters
CHUNK_SIZE: int = 700
CHUNK_OVERLAP: int = 110
DEFAULT_TOP_K: int = 4
RAG_RELEVANCE_THRESHOLD: float = 0.22
MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MB
MAX_IMAGE_BYTES: int = 6 * 1024 * 1024    # 6 MB product/stage photo
MAX_AUDIO_BYTES: int = 8 * 1024 * 1024    # 8 MB short voice clip
ALLOWED_DOC_EXTENSIONS: set[str] = {".pdf", ".txt", ".md"}
ALLOWED_IMAGE_EXTENSIONS: set[str] = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_AUDIO_EXTENSIONS: set[str] = {".webm", ".ogg", ".wav", ".mp3", ".m4a", ".mp4"}

# Languages (5 full languages + Auto)
SUPPORTED_LANGUAGES: dict[str, dict[str, str]] = {
    "auto": {"label": "Auto (Multilingual)", "short": "Auto", "speech_code": "en-IN"},
    "en": {"label": "English", "short": "English", "speech_code": "en-IN"},
    "hi": {"label": "हिन्दी (Hindi)", "short": "हिन्दी", "speech_code": "hi-IN"},
    "de": {"label": "Deutsch (German)", "short": "Deutsch", "speech_code": "de-DE"},
    "fr": {"label": "Français (French)", "short": "Français", "speech_code": "fr-FR"},
    "es": {"label": "Español (Spanish)", "short": "Español", "speech_code": "es-ES"},
}
DEFAULT_LANGUAGE: str = os.getenv("DEFAULT_LANGUAGE", "auto")
DEFAULT_PRESENTER_GENDER: str = os.getenv("DEFAULT_PRESENTER_GENDER", "female")

# Neural TTS Voices (edge-tts — free, zero API key required)
AVAILABLE_VOICES: dict[str, dict[str, str]] = {
    "hi-IN-SwaraNeural": {"label": "Swara (Hindi Female)", "lang": "hi", "gender": "female"},
    "hi-IN-MadhurNeural": {"label": "Madhur (Hindi Male)", "lang": "hi", "gender": "male"},
    "en-IN-NeerjaNeural": {"label": "Neerja (English IN Female)", "lang": "en", "gender": "female"},
    "en-IN-PrabhatNeural": {"label": "Prabhat (English IN Male)", "lang": "en", "gender": "male"},
    "en-US-AriaNeural": {"label": "Aria (English US Female)", "lang": "en", "gender": "female"},
    "en-US-GuyNeural": {"label": "Guy (English US Male)", "lang": "en", "gender": "male"},
    "de-DE-KatjaNeural": {"label": "Katja (German Female)", "lang": "de", "gender": "female"},
    "de-DE-ConradNeural": {"label": "Conrad (German Male)", "lang": "de", "gender": "male"},
    "fr-FR-DeniseNeural": {"label": "Denise (French Female)", "lang": "fr", "gender": "female"},
    "fr-FR-HenriNeural": {"label": "Henri (French Male)", "lang": "fr", "gender": "male"},
    "es-ES-ElviraNeural": {"label": "Elvira (Spanish Female)", "lang": "es", "gender": "female"},
    "es-ES-AlvaroNeural": {"label": "Alvaro (Spanish Male)", "lang": "es", "gender": "male"},
}

DEFAULT_VOICE_MAP: dict[tuple[str, str], str] = {
    ("hi", "female"): "hi-IN-SwaraNeural",
    ("hi", "male"): "hi-IN-MadhurNeural",
    ("en", "female"): "en-IN-NeerjaNeural",
    ("en", "male"): "en-IN-PrabhatNeural",
    ("de", "female"): "de-DE-KatjaNeural",
    ("de", "male"): "de-DE-ConradNeural",
    ("fr", "female"): "fr-FR-DeniseNeural",
    ("fr", "male"): "fr-FR-HenriNeural",
    ("es", "female"): "es-ES-ElviraNeural",
    ("es", "male"): "es-ES-AlvaroNeural",
}


def resolve_tts_voice(language: str = "en", gender: str = "female", override: str | None = None) -> str:
    """Select the best matching Neural TTS voice for the response language and presenter gender."""
    if override and override in AVAILABLE_VOICES:
        if AVAILABLE_VOICES[override]["lang"] == language:
            return override
    lang_key = language if language in ("hi", "en", "de", "fr", "es") else "en"
    gender_key = "male" if gender == "male" else "female"
    return DEFAULT_VOICE_MAP.get((lang_key, gender_key), "en-IN-NeerjaNeural")


# Allowlisted Demo Actions (Security Guardrail — LLM can ONLY emit these)
ALLOWED_DEMO_ACTION_TYPES: set[str] = {
    "none",
    "go_to_stage",
    "highlight_feature",
    "show_specs",
    "compare_models",
    "pause_demo",
    "resume_demo",
}

# Consumer Demo Personas (for optional Video Studio MP4 generation)
DEMO_PERSONAS: list[str] = [
    "Everyday Shopper",
    "Gamer & Entertainment Fan",
    "Family Buyer",
    "Tech Enthusiast",
    "Budget-Conscious Buyer",
    "Store / Wholesale Buyer",
]

# Video Export Settings (Render 512 MB safe)
VIDEO_WIDTH: int = 1280
VIDEO_HEIGHT: int = 720
VIDEO_FPS: int = 20
TEMP_AUDIO_MAX_AGE_SEC: int = 3600  # Cleanup temp voice clips older than 1 hour

# Built-In Showroom Scene Presets (managed exclusively inside Admin -> Demo Studio)
SCENE_PRESETS: list[dict[str, str]] = [
    {
        "key": "living_room",
        "label": "Luxury Living Room (TV)",
        "category": "smart_tv",
        "url": "/static/assets/showroom_living_room.jpg",
        "theme": "living_room",
        "unified_presenter": "true",
    },
    {
        "key": "gaming_room",
        "label": "Gaming OLED Room (TV)",
        "category": "smart_tv",
        "url": "/static/assets/showroom_tv_gaming.jpg",
        "theme": "gaming_room",
        "unified_presenter": "true",
    },
    {
        "key": "bedroom_ac",
        "label": "Modern Bedroom / Hall (AC)",
        "category": "home_appliances",
        "url": "/static/assets/showroom_living_room.jpg",
        "theme": "bedroom_ac",
        "unified_presenter": "true",
    },
    {
        "key": "audio_lounge",
        "label": "Audio Showroom Lounge (Earbuds)",
        "category": "audio_wearables",
        "url": "/static/assets/showroom_living_room.jpg",
        "theme": "audio_lounge",
        "unified_presenter": "true",
    },
    {
        "key": "tech_studio",
        "label": "Minimal Tech Studio (Phone)",
        "category": "smartphones",
        "url": "/static/assets/showroom_living_room.jpg",
        "theme": "tech_studio",
        "unified_presenter": "true",
    },
    {
        "key": "kitchen",
        "label": "Luxury Kitchen (Fridge / Appliances)",
        "category": "home_appliances",
        "url": "/static/assets/showroom_living_room.jpg",
        "theme": "kitchen",
        "unified_presenter": "true",
    },
]


def has_valid_gemini_key(api_key: str | None = None) -> bool:
    key = (api_key if api_key is not None else GEMINI_API_KEY).strip()
    return bool(key) and key != "your_gemini_api_key_here" and len(key) >= 12


_NETWORK_CACHE: dict[str, tuple[float, bool]] = {}


def _check_tcp(host: str, port: int = 443, timeout: float = 1.5) -> bool:
    cache_key = f"{host}:{port}"
    now = time.time()
    cached = _NETWORK_CACHE.get(cache_key)
    if cached and (now - cached[0]) < 45.0:
        return cached[1]
    ok = False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            ok = True
    except OSError:
        ok = False
    _NETWORK_CACHE[cache_key] = (now, ok)
    return ok


def can_reach_gemini() -> bool:
    return _check_tcp("generativelanguage.googleapis.com", 443, timeout=1.5)


def can_reach_edge_tts() -> bool:
    return _check_tcp("speech.platform.bing.com", 443, timeout=1.5)


def get_logger(name: str = "voxdemo") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger
