# VoxDemo AI — Multilingual Real-Time AI Product Experience Platform

A standalone, **2-Sided, 3-Engine Python AI Product Demonstration & Shopping Assistant** supporting **English, Hindi/Hinglish, German, French, and Spanish** voice interaction, **D-ID Echo real-time LiveKit lip-sync** (with cached **D-ID Talks** MP4 fallback), live feature highlighting (`demo_action`), and an Admin Control Panel.

---

## Key Capabilities

1. **2-Sided Architecture (One FastAPI App)**
   - **Customer / Kiosk View (`/`):** Welcome screen → Photorealistic Product Catalogue → **3-Column Live Demo Room** (Compact Product Info & Features | Single Waist-Up AI Presenter | Floating Transparent Product Stage) with **Pause Demo ↔ Resume**, glowing **Tap to Speak** mic (5s auto-stop), collapsible **Ask Me Anything** drawer, **CC Subtitles**, and **5-language selector** (`EN / HI / DE / FR / ES`).
   - **Protected Admin Panel (`/admin`):** Dashboard trends (`Daily` / `Monthly` / `Yearly` / `All Time`), Product Catalogue CRUD & image upload, Knowledge Base & Hybrid RAG Lab, Demo Studio + optional EN/HI `.mp4` export, History & CSV export, Analytics, and System Health.
2. **3 Independent Engines + Clean Provider Interfaces**
   - **Engine 1 — Product Intelligence (`src/engines/intelligence.py`):** Product-isolated Hybrid RAG stored in **SQLite** (Okapi BM25 + `gemini-embedding-001` vectors + cross-lingual query expansion + SHA-256 deduplication + calibrated evidence abstention).
   - **Engine 2 — Live Conversation (`src/engines/conversation.py`):** Per-turn multilingual detection (`en`, `hi`/Hinglish, `de`, `fr`, `es`), warm greetings & small-talk handler, multi-turn session memory, grounded Gemini replies, and free Microsoft Neural TTS (`edge-tts` MP3).
   - **Engine 3 — Interactive Demonstration (`src/engines/demonstration.py`):** Strict **allowlisted `demo_action` controller** for stage navigation, feature highlights, specs, and side-by-side comparisons.
3. **Real-Time Live Avatar (`D-ID Echo` + `LiveKit`) With Zero-Crash Fallback**
   - **Primary (Real-Time):** `src/providers/did_echo_provider.py` + `src/providers/livekit_service.py` + `web/livekit-avatar.js` stream your **Edge TTS MP3** audio straight into D-ID Echo over LiveKit (`did.audio-stream`), with instant barge-in interrupts (`did.interrupt`) and non-blocking WebSocket background turn tasks.
   - **Fallback (Cached MP4 / Fast Voice):** `src/providers/avatar_providers.py` keeps pre-rendered D-ID Talks MP4 clips cached locally inside `outputs/avatar_cache/`, then falls back cleanly to `edge-tts` or browser Web Speech Synthesis (never a synthetic tone).
4. **4 Starter Electronics Products**
   - **LuminaVision X9 65" 4K OLED TV** (vs X7 QLED)
   - **AuraPhone 16 Pro 256GB 5G**
   - **AeroCool Inverter Pro 1.5T Smart AC** (vs 1.0T 3-Star)
   - **NovaBeat Pro ANC Wireless Earbuds** (vs Lite Edition)

---

## Quick Start

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY, ADMIN_PASSWORD, and optional DID_API_KEY + DID_AGENT_ID

python server.py
```

Open:
- **Customer / Kiosk View:** `http://localhost:8080/`
- **Admin Panel:** `http://localhost:8080/admin` (use `ADMIN_PASSWORD` from `.env`)
- **API Docs (Swagger):** `http://localhost:8080/docs`
- **WebSocket Voice Channel:** `ws://localhost:8080/ws/voice/{session_id}`

> **Security Note:** Never commit or zip your `.env` file, `.venv/`, `.git/`, or local `storage/*.db`.

---

## Project Structure

```text
├── server.py                        # FastAPI REST + non-blocking WebSocket hub
├── render.yaml                      # Render Docker blueprint
├── Dockerfile                       # Render 512 MB-safe image with Hindi fonts & FFmpeg
├── src/
│   ├── config.py                    # Languages, Neural voices, CORS, allowlists
│   ├── database.py                  # Thread-safe SQLite repository (products, KB, sessions, analytics)
│   ├── seed.py                      # 4 Electronics starter products, specs & EN/HI scenes
│   ├── providers/
│   │   ├── interfaces.py            # STT, TTS, LLM, Embedding ABCs
│   │   ├── gemini_providers.py      # Gemini LLM, Embeddings, Multimodal Audio STT
│   │   ├── tts_providers.py         # Free edge-tts + Windows SAPI5 + browser speech signal
│   │   ├── avatar_providers.py      # Legacy D-ID Talks MP4 cache fallback
│   │   ├── did_echo_provider.py     # Real-time D-ID Echo Sessions API v2
│   │   └── livekit_service.py       # Server-side LiveKit publisher (`did.audio-stream` / `did.interrupt`)
│   ├── engines/
│   │   ├── intelligence.py          # Engine 1: SQLite Hybrid RAG
│   │   ├── conversation.py          # Engine 2: Multilingual Q&A, greetings & abstention
│   │   └── demonstration.py         # Engine 3: Allowlisted demo_action controller
│   └── video_generator.py           # Optional EN/HI 1280x720 MP4 exporter
├── web/
│   ├── customer.html / .css / .js   # 3-Column Customer / Kiosk UI
│   ├── livekit-avatar.js            # React-free LiveKit Echo browser client
│   └── admin.html / .css / .js      # Protected Admin Control Panel
├── knowledge_base/                  # Product-isolated starter manuals
└── tests/test_platform.py           # Automated test suite
```

---

## Verification

```powershell
python tests/test_platform.py
```
