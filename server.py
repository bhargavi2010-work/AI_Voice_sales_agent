"""VoxDemo AI — 2-Sided FastAPI REST + WebSocket Server.

- `/`      -> Customer / Kiosk View (Welcome, Photorealistic Catalogue, Live Voice Demo)
- `/admin` -> Protected Admin Panel (Dashboard Trends, Catalogue + Photo Upload,
              Knowledge Base & RAG Lab, Demo Studio + MP4, History/CSV, Settings)
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.config import (
    ADMIN_PASSWORD,
    ALLOWED_AUDIO_EXTENSIONS,
    ALLOWED_DOC_EXTENSIONS,
    ALLOWED_IMAGE_EXTENSIONS,
    ALLOWED_ORIGINS,
    ALLOWED_OUTPUT_EXTENSIONS,
    AUDIO_TMP_DIR,
    AVATAR_CACHE_DIR,
    AVAILABLE_VOICES,
    DEFAULT_LANGUAGE,
    DEFAULT_PRESENTER_GENDER,
    DEMO_PERSONAS,
    GEMINI_EMBEDDING_MODEL,
    GEMINI_MODEL,
    GEMINI_STT_MODEL,
    HOST,
    MAX_AUDIO_BYTES,
    MAX_IMAGE_BYTES,
    MAX_UPLOAD_BYTES,
    MEDIA_DIR,
    OUTPUTS_DIR,
    PORT,
    SCENE_PRESETS,
    SUPPORTED_LANGUAGES,
    VIDEO_DIR,
    WEB_DIR,
    can_reach_edge_tts,
    can_reach_gemini,
    get_logger,
    has_valid_echo_config,
    has_valid_gemini_key,
)
from src.database import db
from src.engines.conversation import LiveConversationEngine
from src.engines.demonstration import InteractiveDemoEngine
from src.engines.intelligence import ProductIntelligenceEngine
from src.providers.avatar_providers import DIDAvatarProvider
from src.providers.did_echo_provider import DIDEchoProvider
from src.providers.gemini_providers import GeminiSTTProvider
from src.providers.livekit_service import echo_manager, resolve_safe_audio_path
from src.seed import ensure_seeded
from src.video_generator import render_demo_video

logger = get_logger("voxdemo.server")

_VIDEO_LOCK = asyncio.Lock()
_ADMIN_TOKENS: dict[str, float] = {}
_LOGIN_FAILURES: dict[str, list[float]] = {}
_LOGIN_MAX_ATTEMPTS = 8
_LOGIN_WINDOW_SEC = 300
_SESSION_TTL = 60 * 60 * 24  # 24 hours
ADMIN_COOKIE_NAME = "voxdemo_admin_session"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_seeded(db)
    logger.info("VoxDemo AI initialized (Gemini=%s, Echo=%s, 2-sided mode active)", has_valid_gemini_key(), has_valid_echo_config())
    logger.info("Open Customer TV View: http://localhost:%s/  |  Admin Panel: http://localhost:%s/admin", PORT, PORT)
    yield


app = FastAPI(
    title="VoxDemo AI — 2-Sided Multilingual Live Product Experience API",
    version="2.1.0",
    description="Separate Customer Showroom Kiosk (/) & Protected Admin Control Panel (/admin).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")


# Restricted safe /outputs handler (allows ONLY media extensions in known subdirs!)
_SAFE_OUTPUT_DIRS = {
    "audio": AUDIO_TMP_DIR.resolve(),
    "avatar_cache": AVATAR_CACHE_DIR.resolve(),
    "videos": VIDEO_DIR.resolve(),
}


@app.get("/outputs/{subdir}/{filename}")
async def serve_safe_output(subdir: str, filename: str):
    base = _SAFE_OUTPUT_DIRS.get(subdir)
    if not base or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=403, detail="Forbidden output path.")
    candidate = (base / filename).resolve()
    if candidate.parent != base or candidate.suffix.lower() not in ALLOWED_OUTPUT_EXTENSIONS:
        raise HTTPException(status_code=403, detail="Output file type not permitted.")
    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Output file not found.")
    return FileResponse(str(candidate))


def _validate_session_ownership(session_id: str | None, product_key: str) -> None:
    if not session_id:
        return
    sess = db.get_session(session_id)
    if sess and sess.get("product_key") and sess["product_key"] != product_key:
        raise HTTPException(status_code=403, detail="Session does not belong to the selected product.")


# ---------------------------------------------------------------------------
# Admin Authentication Helpers
# ---------------------------------------------------------------------------
def _extract_token(request: Request) -> str | None:
    cookie_tok = request.cookies.get(ADMIN_COOKIE_NAME)
    if cookie_tok:
        return cookie_tok
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def _is_token_valid(token: str | None) -> bool:
    if not token:
        return False
    exp = _ADMIN_TOKENS.get(token)
    if not exp:
        return False
    if time.time() > exp:
        _ADMIN_TOKENS.pop(token, None)
        return False
    return True


def require_admin(request: Request) -> str:
    token = _extract_token(request)
    if not _is_token_valid(token):
        raise HTTPException(status_code=401, detail="Admin authentication required.")
    return token  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class AdminLoginRequest(BaseModel):
    password: str = Field(..., min_length=1)


class SpecItem(BaseModel):
    group_name: str = "General"
    spec_label: str
    spec_value: str
    compare_value: str = ""


class ProductCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    brand: str = ""
    model_number: str = ""
    category_key: str = "custom"
    tagline: str = ""
    price_display: str = ""
    availability: str = "In Stock"
    accent_color: str = "#4F46E5"
    visualizer_type: str = "generic"
    image_url: str = ""
    showroom_bg_url: str = ""
    initial_text: str = ""
    doc_title: str = "01_product_overview"
    specs: list[SpecItem] = Field(default_factory=list)


class ProductUpdateRequest(BaseModel):
    name: str | None = None
    brand: str | None = None
    model_number: str | None = None
    category_key: str | None = None
    tagline: str | None = None
    price_display: str | None = None
    availability: str | None = None
    accent_color: str | None = None
    image_url: str | None = None
    showroom_bg_url: str | None = None
    specs: list[SpecItem] | None = None


class KBTextRequest(BaseModel):
    title: str = Field(default="product_notes", min_length=1, max_length=100)
    content: str = Field(..., min_length=10)


class KBSearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=4, ge=1, le=12)


class DemoSceneItem(BaseModel):
    stage_key: str
    title_en: str
    title_hi: str = ""
    badge: str = "FEATURE"
    metric: str = ""
    narration_en: str
    narration_hi: str = ""
    highlights_en: list[str] = Field(default_factory=list)
    highlights_hi: list[str] = Field(default_factory=list)
    visual_mode: str = "overview"
    hotspot_target: str = ""
    image_url: str = ""


class DemoScenesUpdateRequest(BaseModel):
    scenes: list[DemoSceneItem] = Field(..., min_length=1)


class RenderVideoRequest(BaseModel):
    language: str = Field(default="en")
    presenter_gender: str = Field(default="female")
    voice_override: str | None = None
    title: str | None = None
    stage_keys: list[str] | None = None


class CreateSessionRequest(BaseModel):
    product_key: str
    preferred_lang: str = DEFAULT_LANGUAGE
    presenter_gender: str = DEFAULT_PRESENTER_GENDER


class ProductViewRequest(BaseModel):
    product_key: str
    session_id: str | None = None
    language: str = "auto"


class VoiceTurnRequest(BaseModel):
    product_key: str
    question: str = Field(..., min_length=1)
    session_id: str | None = None
    language_hint: str = "auto"
    detected_style_hint: str | None = None
    presenter_gender: str = "female"
    generate_audio: bool = True
    voice_override: str | None = None


class FeedbackRequest(BaseModel):
    feedback: int = Field(..., ge=-1, le=1)


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1200)
    language: str = Field(default="en")
    presenter_gender: str = Field(default="female")
    cache_key: str | None = None
    translate: bool = Field(default=False)


class AvatarTalkRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=650)
    language: str = Field(default="en")
    presenter_gender: str = Field(default="female")
    source_image: str | None = None


class EchoSessionRequest(BaseModel):
    session_id: str = Field(..., min_length=4, max_length=128)
    product_key: str | None = None


class EchoStreamRequest(BaseModel):
    session_id: str = Field(..., min_length=4, max_length=128)
    audio_ref: str = Field(..., min_length=3, max_length=256)
    interrupt_first: bool = False


class EchoControlRequest(BaseModel):
    session_id: str = Field(..., min_length=4, max_length=128)


class SettingsUpdateRequest(BaseModel):
    default_language: str | None = None
    default_tts_voice: str | None = None
    default_presenter_gender: str | None = None
    enable_live_demo: bool | None = None
    allow_interrupt: bool | None = None
    save_conversation: bool | None = None
    use_did_avatar: bool | None = None
    idle_reset_seconds: int | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _require_product(product_key: str) -> dict[str, Any]:
    prod = db.get_product(product_key)
    if not prod:
        raise HTTPException(status_code=404, detail=f"Product '{product_key}' not found.")
    return prod


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]
    return slug or f"product_{uuid.uuid4().hex[:6]}"


def _default_scenes_for_product(name: str, tagline: str, price_display: str, image_url: str = "") -> list[dict[str, Any]]:
    short = name[:44]
    return [
        {
            "stage_key": "intro",
            "title_en": f"{short} Overview",
            "title_hi": f"{short} परिचय",
            "badge": "OVERVIEW",
            "metric": price_display or "Live Demo",
            "narration_en": f"Welcome! This is {name}. {tagline} Ask me anything in Hindi or English.",
            "narration_hi": f"{name} के लाइव डेमो में आपका स्वागत है। कोई भी सवाल हिन्दी या अंग्रेज़ी में पूछें।",
            "highlights_en": [tagline[:60] or "Verified Product Guide", "Live EN / HI Voice Q&A", "Instant Grounded Answers"],
            "highlights_hi": ["सत्यापित उत्पाद गाइड", "लाइव हिन्दी / अंग्रेज़ी वॉइस Q&A", "सटीक उत्तर"],
            "visual_mode": "overview",
            "hotspot_target": "intro",
            "image_url": image_url,
        },
        {
            "stage_key": "features",
            "title_en": "Key Features & Specs",
            "title_hi": "मुख्य फीचर्स और स्पेक्स",
            "badge": "FEATURES",
            "metric": "Verified Info",
            "narration_en": f"Explore the core highlights and specifications of {name}. Interrupt anytime with your questions.",
            "narration_hi": f"{name} की मुख्य विशेषताएं जानें। कभी भी बोलकर सवाल पूछ सकते हैं।",
            "highlights_en": ["Ask About Features & Usage", "Zero Hallucination Guardrail", "Source Proof Included"],
            "highlights_hi": ["फीचर्स और उपयोग पूछें", "सटीक प्रमाणित उत्तर", "स्रोत सहित"],
            "visual_mode": "features",
            "hotspot_target": "features",
            "image_url": image_url,
        },
        {
            "stage_key": "summary",
            "title_en": "Pricing & Warranty",
            "title_hi": "कीमत और वारंटी",
            "badge": "SUMMARY",
            "metric": price_display or "Verified",
            "narration_en": f"Thank you for exploring {name}. Ask about warranty, price, or comparisons anytime.",
            "narration_hi": f"{name} देखने के लिए धन्यवाद। कीमत, वारंटी या तुलना के बारे में पूछें।",
            "highlights_en": ["Ask About Price & Coverage", "Official Support Included", "Instant Voice Replies"],
            "highlights_hi": ["कीमत और वारंटी पूछें", "आधिकारिक सहायता", "तुरंत वॉइस उत्तर"],
            "visual_mode": "summary",
            "hotspot_target": "summary",
            "image_url": image_url,
        },
    ]


# ---------------------------------------------------------------------------
# HTML Entry Routes (2 Completely Separate Views)
# ---------------------------------------------------------------------------
@app.api_route("/", methods=["GET", "HEAD"])
async def serve_customer_kiosk():
    return FileResponse(str(WEB_DIR / "customer.html"))


@app.api_route("/admin", methods=["GET", "HEAD"])
async def serve_admin_panel():
    return FileResponse(str(WEB_DIR / "admin.html"))


# ---------------------------------------------------------------------------
# Health & Config
# ---------------------------------------------------------------------------
@app.api_route("/api/health", methods=["GET", "HEAD"])
async def health_check() -> dict[str, Any]:
    return {"status": "ok", "service": "voxdemo-ai", "version": "2.0.0", "timestamp": int(time.time())}


@app.get("/api/public/config")
async def get_public_config() -> dict[str, Any]:
    """Minimal safe config for the Customer / Kiosk view (no admin internals)."""
    settings = db.get_settings()
    did = DIDAvatarProvider()
    return {
        "app_name": "AI Product Experience",
        "categories": [c for c in db.list_categories() if c.get("is_active")],
        "settings": {
            "default_language": settings.get("default_language", "auto"),
            "default_presenter_gender": settings.get("default_presenter_gender", "female"),
            "enable_live_demo": settings.get("enable_live_demo", True),
            "allow_interrupt": settings.get("allow_interrupt", True),
            "use_did_avatar": bool(settings.get("use_did_avatar", True) and did.is_configured),
            "echo_enabled": bool(settings.get("use_did_avatar", True) and echo_manager.get_public_status().get("enabled")),
            "idle_reset_seconds": settings.get("idle_reset_seconds", 120),
        },
    }


@app.get("/api/config")
async def get_config() -> dict[str, Any]:
    demo_engine = InteractiveDemoEngine(db)
    return {
        "app_name": "AI Product Experience",
        "gemini_configured": has_valid_gemini_key(),
        "llm_model": GEMINI_MODEL,
        "stt_model": GEMINI_STT_MODEL,
        "embedding_model": GEMINI_EMBEDDING_MODEL,
        "languages": SUPPORTED_LANGUAGES,
        "voices": AVAILABLE_VOICES,
        "personas": DEMO_PERSONAS,
        "categories": db.list_categories(),
        "demo_modules": demo_engine.get_modules(),
        "scene_presets": SCENE_PRESETS,
    }


# ---------------------------------------------------------------------------
# Admin Authentication Endpoints
# ---------------------------------------------------------------------------
@app.post("/api/admin/login")
async def admin_login(req: AdminLoginRequest, request: Request, response: Response) -> dict[str, Any]:
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    attempts = [t for t in _LOGIN_FAILURES.get(client_ip, []) if (now - t) < _LOGIN_WINDOW_SEC]
    if len(attempts) >= _LOGIN_MAX_ATTEMPTS:
        _LOGIN_FAILURES[client_ip] = attempts
        raise HTTPException(status_code=429, detail="Too many failed login attempts. Try again in 5 minutes.")
    if not secrets.compare_digest(req.password, ADMIN_PASSWORD):
        attempts.append(now)
        _LOGIN_FAILURES[client_ip] = attempts
        raise HTTPException(status_code=401, detail="Invalid Admin password / PIN.")
    _LOGIN_FAILURES.pop(client_ip, None)
    token = secrets.token_urlsafe(32)
    _ADMIN_TOKENS[token] = time.time() + _SESSION_TTL
    response.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=token,
        max_age=_SESSION_TTL,
        httponly=True,
        samesite="lax",
    )
    return {"authenticated": True, "token": token}


@app.post("/api/admin/logout")
async def admin_logout(request: Request, response: Response) -> dict[str, Any]:
    tok = _extract_token(request)
    if tok:
        _ADMIN_TOKENS.pop(tok, None)
    response.delete_cookie(ADMIN_COOKIE_NAME)
    return {"authenticated": False}


@app.get("/api/admin/me")
async def admin_me(request: Request) -> dict[str, Any]:
    return {"authenticated": _is_token_valid(_extract_token(request))}


# ---------------------------------------------------------------------------
# Public Product Read & View Tracking
# ---------------------------------------------------------------------------
@app.get("/api/categories")
async def list_categories() -> dict[str, Any]:
    return {"categories": db.list_categories()}


@app.get("/api/products")
async def list_products(category: str = "all", q: str = "", sort: str = "default") -> dict[str, Any]:
    items = db.list_products(category_key=category)
    if q.strip():
        ql = q.strip().lower()
        items = [p for p in items if ql in p["name"].lower() or ql in (p.get("brand") or "").lower() or ql in (p.get("tagline") or "").lower()]
    if sort == "name":
        items.sort(key=lambda x: x["name"].lower())
    elif sort == "newest":
        items.sort(key=lambda x: x.get("created_at", 0), reverse=True)
    return {"products": items}


@app.get("/api/products/{product_key}")
async def get_product(product_key: str) -> dict[str, Any]:
    return {"product": _require_product(product_key)}


@app.get("/api/products/{product_key}/compare")
async def compare_product(product_key: str) -> dict[str, Any]:
    _require_product(product_key)
    demo_engine = InteractiveDemoEngine(db)
    return {"comparison": demo_engine.build_comparison(product_key)}


@app.post("/api/views")
async def record_product_view(req: ProductViewRequest) -> dict[str, Any]:
    _require_product(req.product_key)
    vid = db.log_product_view(req.product_key, req.session_id, req.language, "kiosk")
    return {"ok": True, "view_id": vid}


# ---------------------------------------------------------------------------
# Protected Admin Product CRUD + Real Image Upload
# ---------------------------------------------------------------------------
@app.post("/api/products")
async def create_product(req: ProductCreateRequest, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    key = _slugify(req.name)
    if db.get_product(key):
        key = f"{key}_{uuid.uuid4().hex[:4]}"
    cat_keys = {c["key"] for c in db.list_categories()}
    cat_key = req.category_key if req.category_key in cat_keys else "custom"

    db.upsert_product({
        "key": key,
        "name": req.name.strip(),
        "brand": req.brand.strip(),
        "model_number": req.model_number.strip(),
        "category_key": cat_key,
        "tagline": req.tagline.strip(),
        "price_display": req.price_display.strip(),
        "availability": req.availability.strip() or "In Stock",
        "accent_color": req.accent_color or "#4F46E5",
        "visualizer_type": req.visualizer_type or "generic",
        "image_url": req.image_url or "",
        "showroom_bg_url": req.showroom_bg_url or "/static/assets/showroom_living_room.jpg",
        "comparison": {},
        "suggested_questions": [
            {"lang": "hi", "text": "Is product ki keemat aur khaas features kya hain?"},
            {"lang": "en", "text": "What are the key features and warranty?"},
        ],
        "is_starter": False,
    })
    if req.specs:
        db.replace_specs(key, [s.model_dump() for s in req.specs])
    db.replace_scenes(key, _default_scenes_for_product(req.name.strip(), req.tagline.strip(), req.price_display.strip(), req.image_url or ""))

    kb_result = None
    if req.initial_text.strip() and len(req.initial_text.strip()) >= 10:
        intel = ProductIntelligenceEngine(db)
        kb_result = await asyncio.to_thread(intel.ingest_text, key, req.doc_title, req.initial_text.strip())

    db.log_event("product_created", product_key=key, payload={"name": req.name})
    return {"product": db.get_product(key), "kb_result": kb_result}


@app.put("/api/products/{product_key}")
async def update_product(product_key: str, req: ProductUpdateRequest, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    existing = _require_product(product_key)
    updated = {
        "key": product_key,
        "name": req.name.strip() if req.name is not None else existing["name"],
        "brand": req.brand.strip() if req.brand is not None else existing["brand"],
        "model_number": req.model_number.strip() if req.model_number is not None else existing["model_number"],
        "category_key": req.category_key if req.category_key is not None else existing["category_key"],
        "tagline": req.tagline.strip() if req.tagline is not None else existing["tagline"],
        "price_display": req.price_display.strip() if req.price_display is not None else existing["price_display"],
        "availability": req.availability.strip() if req.availability is not None else existing["availability"],
        "accent_color": req.accent_color if req.accent_color is not None else existing["accent_color"],
        "visualizer_type": existing["visualizer_type"],
        "image_url": req.image_url if req.image_url is not None else existing.get("image_url", ""),
        "showroom_bg_url": req.showroom_bg_url if req.showroom_bg_url is not None else existing.get("showroom_bg_url", ""),
        "comparison": existing["comparison"],
        "suggested_questions": existing["suggested_questions"],
        "is_starter": existing["is_starter"],
    }
    db.upsert_product(updated)
    if req.specs is not None:
        db.replace_specs(product_key, [s.model_dump() for s in req.specs])
    return {"product": db.get_product(product_key)}


@app.delete("/api/products/{product_key}")
async def delete_product(product_key: str, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    _require_product(product_key)
    return {"deleted": db.delete_product(product_key), "product_key": product_key}


@app.post("/api/products/{product_key}/image")
async def upload_product_image(
    product_key: str,
    file: UploadFile = File(...),
    _tok: str = Depends(require_admin),
) -> dict[str, Any]:
    _require_product(product_key)
    ext = Path(file.filename or "photo.jpg").suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Allowed image formats: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}.")
    data = await file.read()
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds 6 MB limit.")
    filename = f"{product_key}_{int(time.time())}{ext}"
    (MEDIA_DIR / filename).write_bytes(data)
    url = f"/media/{filename}"
    db.update_product_image(product_key, url)
    return {"image_url": url}


@app.post("/api/products/{product_key}/background")
async def upload_product_background(
    product_key: str,
    file: UploadFile = File(...),
    _tok: str = Depends(require_admin),
) -> dict[str, Any]:
    """Upload a custom showroom room/lifestyle background photo (e.g., Bedroom for AC, Kitchen for Fridge, On-Ear for Earbuds)."""
    _require_product(product_key)
    ext = Path(file.filename or "room.jpg").suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Allowed image formats: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}.")
    data = await file.read()
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds 6 MB limit.")
    filename = f"{product_key}_bg_{int(time.time())}{ext}"
    (MEDIA_DIR / filename).write_bytes(data)
    url = f"/media/{filename}"
    db.update_product_background(product_key, url)
    return {"showroom_bg_url": url}


@app.post("/api/demos/{product_key}/scenes/{stage_key}/image")
async def upload_scene_image(
    product_key: str,
    stage_key: str,
    file: UploadFile = File(...),
    _tok: str = Depends(require_admin),
) -> dict[str, Any]:
    _require_product(product_key)
    ext = Path(file.filename or "stage.jpg").suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported image format.")
    data = await file.read()
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds 6 MB limit.")
    filename = f"{product_key}_{stage_key}_{int(time.time())}{ext}"
    (MEDIA_DIR / filename).write_bytes(data)
    url = f"/media/{filename}"
    db.update_scene_image(product_key, stage_key, url)
    return {"image_url": url}


# ---------------------------------------------------------------------------
# Engine 1: Knowledge Base & RAG Lab (Protected)
# ---------------------------------------------------------------------------
@app.get("/api/knowledge/{product_key}/documents")
async def list_kb_documents(product_key: str, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    _require_product(product_key)
    return {"documents": db.list_documents(product_key)}


@app.post("/api/knowledge/{product_key}/upload")
async def upload_kb_document(
    product_key: str,
    file: UploadFile = File(...),
    _tok: str = Depends(require_admin),
) -> dict[str, Any]:
    _require_product(product_key)
    filename = Path(file.filename or "document.txt").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_DOC_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Allowed: {', '.join(sorted(ALLOWED_DOC_EXTENSIONS))}.")
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 10 MB limit.")
    intel = ProductIntelligenceEngine(db)
    try:
        return await asyncio.to_thread(intel.ingest_bytes, product_key, filename, content, "upload")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/knowledge/{product_key}/text")
async def add_kb_text(product_key: str, req: KBTextRequest, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    _require_product(product_key)
    intel = ProductIntelligenceEngine(db)
    try:
        return await asyncio.to_thread(intel.ingest_text, product_key, req.title, req.content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/knowledge/{product_key}/documents/{doc_id}")
async def delete_kb_document(product_key: str, doc_id: int, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    _require_product(product_key)
    if not db.delete_document(product_key, doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"deleted": True}


@app.post("/api/knowledge/{product_key}/search")
async def search_kb(product_key: str, req: KBSearchRequest, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    _require_product(product_key)
    intel = ProductIntelligenceEngine(db)
    res = await asyncio.to_thread(intel.retrieve, product_key, req.query, req.top_k)
    return {
        "mode": res.mode,
        "has_evidence": res.has_evidence,
        "expanded_query": res.expanded_query,
        "top_score": res.top_score,
        "chunks": [
            {
                "source": c.source,
                "section": c.section,
                "page_number": c.page_number,
                "score": c.score,
                "bm25_score": c.bm25_score,
                "dense_score": c.dense_score,
                "text": c.text,
            }
            for c in res.chunks
        ],
    }


# ---------------------------------------------------------------------------
# Engine 3: Demo Studio & Optional MP4 Export
# ---------------------------------------------------------------------------
@app.get("/api/demos/{product_key}/scenes")
async def get_demo_scenes(product_key: str) -> dict[str, Any]:
    _require_product(product_key)
    return {"scenes": db.list_scenes(product_key)}


@app.put("/api/demos/{product_key}/scenes")
async def update_demo_scenes(
    product_key: str,
    req: DemoScenesUpdateRequest,
    _tok: str = Depends(require_admin),
) -> dict[str, Any]:
    _require_product(product_key)
    db.replace_scenes(product_key, [s.model_dump() for s in req.scenes])
    return {"scenes": db.list_scenes(product_key)}


async def _run_render_job(
    job_id: str,
    product_name: str,
    scenes: list[dict[str, Any]],
    filename: str,
    language: str,
    presenter_gender: str,
    voice_override: str | None,
) -> None:
    def progress_cb(pct: int, msg: str) -> None:
        db.update_render_job(job_id, status="running", progress=pct, stage_message=msg)

    try:
        async with _VIDEO_LOCK:
            progress_cb(8, "Preparing voice & presenter...")
            out_path = await asyncio.to_thread(
                render_demo_video,
                product_name,
                scenes,
                filename,
                language,
                presenter_gender,
                voice_override,
                progress_cb,
            )
        db.update_render_job(job_id, status="completed", progress=100, stage_message="Ready!", filename=out_path.name)
    except Exception as exc:
        logger.exception("Video render job %s failed", job_id)
        db.update_render_job(job_id, status="failed", progress=0, stage_message="Render failed", error_message=str(exc)[:300])


@app.post("/api/demos/{product_key}/render-video")
async def start_video_export(
    product_key: str,
    req: RenderVideoRequest,
    _tok: str = Depends(require_admin),
) -> dict[str, Any]:
    product = _require_product(product_key)
    all_scenes = db.list_scenes(product_key)
    selected = [s for s in all_scenes if s["stage_key"] in req.stage_keys] if req.stage_keys else all_scenes[:4]
    if not selected:
        raise HTTPException(status_code=400, detail="No demo stages available.")
    lang = "hi" if req.language == "hi" else "en"
    gender = "male" if req.presenter_gender == "male" else "female"
    job_id = uuid.uuid4().hex[:12]
    filename = f"{product_key}_{lang}_{int(time.time())}_{job_id[:4]}.mp4"
    title = req.title or f"{product['name']} ({'Hindi' if lang == 'hi' else 'English'})"
    db.create_render_job(job_id, product_key, title, lang, req.voice_override or gender)
    asyncio.create_task(_run_render_job(job_id, product["name"], selected, filename, lang, gender, req.voice_override))
    return {"job_id": job_id, "status": "queued", "filename": filename}


@app.get("/api/jobs/{job_id}")
async def get_job_status(job_id: str, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    job = db.get_render_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Render job not found.")
    if job.get("filename"):
        job["video_url"] = f"/outputs/videos/{job['filename']}"
    return job


@app.get("/api/videos")
async def list_videos(product_key: str = "all", _tok: str = Depends(require_admin)) -> dict[str, Any]:
    videos = db.list_videos(product_key=product_key)
    for v in videos:
        if v.get("filename"):
            v["video_url"] = f"/outputs/videos/{v['filename']}"
    return {"videos": videos}


# ---------------------------------------------------------------------------
# Engine 2: Public Customer Voice Session, STT & WebSocket
# ---------------------------------------------------------------------------
@app.post("/api/sessions")
async def create_voice_session(req: CreateSessionRequest) -> dict[str, Any]:
    _require_product(req.product_key)
    session = db.create_session(req.product_key, req.preferred_lang, req.presenter_gender)
    db.log_event("session_started", product_key=req.product_key, session_id=session["session_id"])
    return {"session": session}


@app.post("/api/stt")
async def speech_to_text(audio: UploadFile = File(...), language_hint: str = Form("auto")) -> dict[str, Any]:
    raw_name = Path(audio.filename or "clip.webm").name
    ext = Path(raw_name).suffix.lower() or ".webm"
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported audio format '{ext}'.")
    audio_bytes = await audio.read()
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio exceeds 8 MB limit.")
    if len(audio_bytes) < 200:
        return {"transcript": "", "detected_language": "en", "detected_style": "english", "confidence": "low", "provider": "too_short"}

    mime = audio.content_type or "audio/webm"
    if mime == "application/octet-stream":
        mime = {".webm": "audio/webm", ".ogg": "audio/ogg", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4"}.get(ext, "audio/webm")

    stt = GeminiSTTProvider()
    if not stt.is_available:
        return JSONResponse(status_code=503, content={"error": "gemini_stt_unavailable", "message": "Use browser Speech Recognition or text."})
    res = await asyncio.to_thread(stt.transcribe, audio_bytes, mime, language_hint)
    return {
        "transcript": res.transcript,
        "detected_language": res.detected_language,
        "detected_style": res.detected_style,
        "confidence": res.confidence,
        "provider": res.provider,
    }


@app.post("/api/voice/turn")
async def process_voice_turn(req: VoiceTurnRequest) -> dict[str, Any]:
    _require_product(req.product_key)
    _validate_session_ownership(req.session_id, req.product_key)
    settings = db.get_settings()
    voice_ov = req.voice_override
    engine = LiveConversationEngine(db)
    turn = await asyncio.to_thread(
        engine.process_turn,
        req.product_key,
        req.question,
        req.session_id,
        req.language_hint or settings.get("default_language", "auto"),
        req.detected_style_hint,
        req.presenter_gender or settings.get("default_presenter_gender", "female"),
        req.generate_audio,
        voice_ov,
    )
    return turn.to_dict()


@app.get("/api/avatar/status")
async def avatar_status() -> dict[str, Any]:
    did = DIDAvatarProvider()
    credits = await asyncio.to_thread(did.get_credits)
    return {
        "provider": "D-ID Talks API" if did.is_configured else "Fast Static Presenter",
        "enabled": bool(db.get_settings().get("use_did_avatar", True) and did.is_configured),
        **credits,
    }


@app.post("/api/avatar/talk")
async def create_avatar_talk(req: AvatarTalkRequest) -> dict[str, Any]:
    """Generate (or return locally cached) D-ID real-human lip-sync MP4 video of the showroom presenter."""
    did = DIDAvatarProvider()
    if not did.is_configured:
        return {"ok": False, "error": "DID_API_KEY not configured"}
    if not db.get_settings().get("use_did_avatar", True):
        return {"ok": False, "error": "D-ID avatar disabled in Admin Settings"}
    # Animate the exact SINGLE blue-purple blazer presenter (waist-up portrait crop!)
    if req.presenter_gender == "male":
        presenter_img = "presenter_male.jpg"
    else:
        presenter_img = "presenter_showroom_waist.jpg"
    if req.source_image:
        cand = Path(req.source_image).name
        if cand in ("presenter_showroom_waist.jpg", "showroom_living_room.jpg", "kiosk_hero_presenter.jpg"):
            presenter_img = cand
    lang = req.language if req.language in ("en", "hi", "de", "fr", "es") else "en"
    result = await asyncio.to_thread(
        did.generate_talk,
        req.text,
        lang,
        "male" if req.presenter_gender == "male" else "female",
        presenter_img,
    )
    logger.info(
        "D-ID avatar talk: img=%s lang=%s ok=%s cached=%s err=%s",
        presenter_img,
        lang,
        result.get("ok"),
        result.get("cached", False),
        result.get("error", ""),
    )
    return result


@app.get("/api/avatar/echo/status")
async def echo_status(session_id: str | None = None) -> dict[str, Any]:
    return echo_manager.get_public_status(app_session_id=session_id)


@app.post("/api/avatar/echo/session")
async def create_echo_session(req: EchoSessionRequest) -> dict[str, Any]:
    """Create a real-time D-ID Echo Session; NEVER exposes server `echo_token`!"""
    if req.product_key:
        _require_product(req.product_key)
        _validate_session_ownership(req.session_id, req.product_key)
    if not db.get_settings().get("use_did_avatar", True):
        raise HTTPException(status_code=503, detail="Live presenter is disabled in Admin Settings.")
    try:
        creds = await echo_manager.start_session(req.session_id)
        return {"ok": True, **creds}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/api/avatar/echo/stream")
async def stream_echo_audio(req: EchoStreamRequest) -> dict[str, Any]:
    """Publish a validated server-generated MP3/WAV utterance to LiveKit `did.audio-stream`."""
    try:
        resolve_safe_audio_path(req.audio_ref)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    try:
        return await echo_manager.stream_audio_ref(req.session_id, req.audio_ref, interrupt_first=req.interrupt_first)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/api/avatar/echo/interrupt")
async def interrupt_echo_audio(req: EchoControlRequest) -> dict[str, Any]:
    return await echo_manager.interrupt(req.session_id)


@app.post("/api/avatar/echo/close")
async def close_echo_audio(req: EchoControlRequest) -> dict[str, Any]:
    return await echo_manager.close_session(req.session_id)


@app.post("/api/tts")
async def synthesize_tts_clip(req: TTSRequest) -> dict[str, Any]:
    """Fast cached multilingual Neural TTS (EN/HI/DE/FR/ES) with optional Gemini translation for demo narration."""
    import hashlib
    from src.config import AUDIO_TMP_DIR
    from src.providers.gemini_providers import GeminiLLMProvider
    from src.providers.tts_providers import EdgeTTSProvider

    lang = req.language if req.language in ("en", "hi", "de", "fr", "es") else "en"
    gender = "male" if req.presenter_gender == "male" else "female"
    raw_key = req.cache_key or f"{lang}:{gender}:{req.text.strip()}"
    digest = hashlib.sha1(raw_key.encode("utf-8")).hexdigest()[:16]
    base_path = AUDIO_TMP_DIR / f"stage_{digest}"
    mp3_path = base_path.with_suffix(".mp3")
    txt_cache = base_path.with_suffix(".txt")
    if mp3_path.exists() and mp3_path.stat().st_size >= 400:
        spoken_text = txt_cache.read_text(encoding="utf-8") if txt_cache.exists() else req.text.strip()
        return {"audio_url": f"/outputs/audio/{mp3_path.name}", "spoken_text": spoken_text, "engine": "edge-tts-cached", "language": lang}

    spoken_text = req.text.strip()
    if req.translate and lang in ("de", "fr", "es"):
        lang_names = {"de": "German (Deutsch)", "fr": "French (Français)", "es": "Spanish (Español)"}
        llm = GeminiLLMProvider()
        translated = await asyncio.to_thread(
            llm.generate_json,
            f"Translate this showroom product presenter narration into natural, friendly spoken {lang_names[lang]}. Preserve brand names, prices (₹), and specs (OLED, 144Hz, HDMI 2.1, ANC). Return ONLY JSON: {{\"text\": \"...\"}}",
            spoken_text,
            0.2,
        )
        if translated and translated.get("text"):
            spoken_text = str(translated["text"]).strip()

    tts = EdgeTTSProvider()
    res = await asyncio.to_thread(tts.synthesize, spoken_text, base_path, lang, gender, None)
    if res.audio_path is None:
        return {"audio_url": None, "spoken_text": spoken_text, "engine": res.engine, "voice": res.voice, "language": lang}
    try:
        txt_cache.write_text(spoken_text, encoding="utf-8")
    except Exception:
        pass
    return {"audio_url": f"/outputs/audio/{res.audio_path.name}", "spoken_text": spoken_text, "engine": res.engine, "voice": res.voice, "language": lang}


@app.post("/api/conversations/{conversation_id}/feedback")
async def submit_feedback(conversation_id: int, req: FeedbackRequest) -> dict[str, Any]:
    if not db.set_conversation_feedback(conversation_id, req.feedback):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"ok": True, "conversation_id": conversation_id, "feedback": req.feedback}


@app.websocket("/ws/voice/{session_id}")
async def voice_websocket(ws: WebSocket, session_id: str) -> None:
    await ws.accept()
    active_turn_id = 0
    active_task: asyncio.Task | None = None
    await ws.send_json({"event": "connected", "session_id": session_id})

    async def _cancel_active_turn() -> None:
        nonlocal active_task
        if active_task and not active_task.done():
            active_task.cancel()
            try:
                await active_task
            except (asyncio.CancelledError, Exception):
                pass
        active_task = None

    async def _run_turn(
        my_turn: int,
        product_key: str,
        question: str,
        language_hint: str,
        detected_style_hint: Any,
        presenter_gender: str,
        generate_audio: bool,
        voice_override: Any,
    ) -> None:
        engine = LiveConversationEngine(db)
        try:
            turn = await asyncio.to_thread(
                engine.process_turn,
                product_key,
                question,
                session_id,
                language_hint,
                detected_style_hint,
                presenter_gender,
                generate_audio,
                voice_override,
            )
            if my_turn == active_turn_id:
                await ws.send_json({"event": "turn_result", "turn_id": my_turn, "data": turn.to_dict()})
        except asyncio.CancelledError:
            logger.info("WebSocket turn %s cancelled by barge-in (session=%s)", my_turn, session_id)
            raise
        except Exception as exc:
            if my_turn == active_turn_id:
                logger.exception("WebSocket turn error")
                await ws.send_json({"event": "error", "message": str(exc)[:200]})

    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                await ws.send_json({"event": "error", "message": "Invalid JSON."})
                continue

            mtype = msg.get("type", "")
            if mtype == "interrupt":
                active_turn_id += 1
                await _cancel_active_turn()
                await echo_manager.interrupt(session_id)
                await ws.send_json({"event": "interrupted", "turn_id": active_turn_id})
                continue
            if mtype == "set_stage":
                db.touch_session(session_id, current_stage_key=str(msg.get("stage_key", "intro")))
                await ws.send_json({"event": "stage_sync", "stage_key": str(msg.get("stage_key", "intro"))})
                continue
            if mtype == "set_paused":
                db.touch_session(session_id, is_paused=bool(msg.get("paused", False)))
                await ws.send_json({"event": "pause_sync", "paused": bool(msg.get("paused", False))})
                continue
            if mtype == "text_turn":
                active_turn_id += 1
                my_turn = active_turn_id
                await _cancel_active_turn()
                product_key = str(msg.get("product_key", "")).strip()
                question = str(msg.get("question", "")).strip()
                if not product_key or not question:
                    await ws.send_json({"event": "error", "message": "product_key and question required."})
                    continue
                sess = db.get_session(session_id)
                if sess and sess.get("product_key") and sess["product_key"] != product_key:
                    await ws.send_json({"event": "error", "message": "Session does not belong to the selected product."})
                    continue
                await ws.send_json({"event": "thinking", "turn_id": my_turn, "question": question})
                active_task = asyncio.create_task(
                    _run_turn(
                        my_turn=my_turn,
                        product_key=product_key,
                        question=question,
                        language_hint=str(msg.get("language_hint", "auto")),
                        detected_style_hint=msg.get("detected_style_hint"),
                        presenter_gender=str(msg.get("presenter_gender", "female")),
                        generate_audio=bool(msg.get("generate_audio", True)),
                        voice_override=msg.get("voice_override"),
                    )
                )
    except WebSocketDisconnect:
        await _cancel_active_turn()
        logger.info("WebSocket closed: %s", session_id)


# ---------------------------------------------------------------------------
# Protected Admin Analytics (Daily/Monthly/Yearly), History, CSV & Settings
# ---------------------------------------------------------------------------
@app.get("/api/admin/analytics")
async def admin_analytics(period: str = "daily", _tok: str = Depends(require_admin)) -> dict[str, Any]:
    return db.get_analytics_by_period(period=period)


@app.get("/api/admin/history")
async def admin_history(
    period: str = "all",
    product_key: str = "all",
    limit: int = 120,
    _tok: str = Depends(require_admin),
) -> dict[str, Any]:
    return {
        "conversations": db.list_conversations_filtered(period=period, product_key=product_key, limit=limit),
        "views": db.list_product_views(period=period, product_key=product_key, limit=limit),
    }


@app.get("/api/admin/export-csv")
async def export_csv(
    period: str = "all",
    product_key: str = "all",
    kind: str = "conversations",
    _tok: str = Depends(require_admin),
):
    buf = io.StringIO()
    writer = csv.writer(buf)
    if kind == "views":
        writer.writerow(["Time", "Product", "Category", "Language", "Source"])
        for v in db.list_product_views(period=period, product_key=product_key, limit=1000):
            ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(v["created_at"]))
            writer.writerow([ts, v.get("product_name", v["product_key"]), v.get("category_key", ""), v.get("language", ""), v.get("source", "")])
        fname = f"voxdemo_views_{period}.csv"
    else:
        writer.writerow(["Time", "Product", "Language", "Style", "Intent", "Question", "Answer", "Action", "Grounded", "Latency_ms"])
        for c in db.list_conversations_filtered(period=period, product_key=product_key, limit=1000):
            ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(c["created_at"]))
            act = c.get("demo_action", {}).get("target") or c.get("demo_action", {}).get("type") or ""
            writer.writerow([ts, c.get("product_name", c["product_key"]), c["detected_lang"], c["detected_style"], c["intent"], c["question"], c["answer"], act, c["grounded"], c["response_time_ms"]])
        fname = f"voxdemo_conversations_{period}.csv"

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/admin/settings")
async def get_admin_settings(_tok: str = Depends(require_admin)) -> dict[str, Any]:
    gemini_key = has_valid_gemini_key()
    gemini_net = can_reach_gemini() if gemini_key else False
    tts_net = can_reach_edge_tts()
    did = DIDAvatarProvider()
    did_credits = await asyncio.to_thread(did.get_credits) if did.is_configured else {"configured": False}
    return {
        "settings": db.get_settings(),
        "voices": AVAILABLE_VOICES,
        "system": {
            "llm_provider": "Gemini" if (gemini_key and gemini_net) else "Offline Fallback",
            "llm_model": GEMINI_MODEL,
            "stt_provider": "Gemini Multimodal Audio STT" if (gemini_key and gemini_net) else "Browser Web Speech",
            "tts_provider": "edge-tts Neural (EN/HI/DE/FR/ES)" if tts_net else "Offline Fallback",
            "avatar_provider": f"D-ID Talking Avatar ({did_credits.get('remaining', 0)} credits left)" if did.is_configured else "Fast Static Presenter",
            "vector_store": "SQLite Hybrid (BM25 + Gemini Embeddings)" if (gemini_key and gemini_net) else "SQLite BM25",
            "database": "SQLite (WAL Mode)",
            "gemini_configured": gemini_key,
            "did_configured": did.is_configured,
            "did_credits_remaining": did_credits.get("remaining", 0),
            "admin_password_is_default": ADMIN_PASSWORD == "admin123",
        },
    }


@app.put("/api/admin/settings")
async def update_admin_settings(req: SettingsUpdateRequest, _tok: str = Depends(require_admin)) -> dict[str, Any]:
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    saved = db.save_settings(updates)
    return {"settings": saved}


# Backward-compat summary alias (protected)
@app.get("/api/analytics/overview")
async def analytics_overview(_tok: str = Depends(require_admin)) -> dict[str, Any]:
    return db.get_analytics_by_period("all")


@app.get("/api/settings/status")
async def settings_status() -> dict[str, Any]:
    gemini_key = has_valid_gemini_key()
    gemini_net = can_reach_gemini() if gemini_key else False
    tts_net = can_reach_edge_tts()
    return {
        "llm_provider": "Gemini" if (gemini_key and gemini_net) else "Offline RAG Fallback",
        "llm_model": GEMINI_MODEL,
        "stt_provider": "Gemini Multimodal Audio STT" if (gemini_key and gemini_net) else "Browser Web Speech API",
        "tts_provider": "edge-tts Neural (EN/HI)" if tts_net else "Local Offline Fallback",
        "vector_store": "SQLite Hybrid (BM25 + Gemini Embeddings)" if (gemini_key and gemini_net) else "SQLite Local BM25",
        "database": "SQLite (WAL Mode)",
        "gemini_key_configured": gemini_key,
        "gemini_reachable": gemini_net,
        "edge_tts_reachable": tts_net,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host=HOST, port=PORT, reload=False)
