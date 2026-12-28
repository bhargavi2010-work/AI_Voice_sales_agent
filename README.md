# VoxDemo AI — Multilingual Real-Time AI Product Demonstration & Shopping Assistant

A standalone, **3-Engine Python AI Product Experience Platform** supporting **English, Hindi, and Hinglish** voice interaction, live interactive feature highlighting (`demo_action`), and optional downloadable EN/HI `.mp4` demos.

> **100% Independent Project:** Built cleanly in `d:\AI_Voice_Sales_Agent` without modifying any prior assignment repositories.

---

## Key Capabilities

1. **Dual-Experience Dark Showroom UI**
   - **Customer Showroom Mode:** Sleek visual catalog → **Immersive 3-Zone Live Demo Stage** (Interactive SVG Product Visualizer + Audio-Reactive AI Presenter Orb + Bilingual Conversation Panel) with a floating Voice Control Dock.
   - **Admin Studio Mode (4 Tabs):** Product Catalogue (`+ New Product`), Knowledge Base & Cross-Lingual RAG Lab, Demo Studio & Optional EN/HI MP4 Export, and Insights & Conversation Logs.
2. **3 Independent Engines + Clean Provider Interfaces**
   - **Engine 1 — Product Intelligence (`src/engines/intelligence.py`):** Product-isolated Hybrid RAG (Devanagari + English Okapi BM25 + `gemini-embedding-001` + cross-lingual query expansion + SHA-256 deduplication + calibrated evidence abstention).
   - **Engine 2 — Live Conversation (`src/engines/conversation.py`):** Per-turn Hindi/English/Hinglish detection, intent classification, multi-turn session memory, grounded Gemini replies, and fast Neural TTS (`edge-tts`: Swara/Madhur for Hindi, Neerja/Prabhat for English).
   - **Engine 3 — Interactive Demonstration (`src/engines/demonstration.py`):** Strict **allowlisted `demo_action` controller** that highlights TV/AC/Earbuds features, switches stages, opens Specs, or launches side-by-side Model Comparison in parallel with spoken answers. Includes registry slots for future `home_visualizer` & `smart_home` modules.
3. **Zero-Cost Hybrid Speech Recognition**
   - **Gemini Multimodal Audio STT (`POST /api/stt`)** with auto EN/HI/Hinglish detection (zero local PyTorch RAM overhead — safe for Render 512 MB!).
   - **Browser Web Speech API** live interim captions + seamless offline fallback.
   - **True Barge-In / Interrupt:** Cancel active audio playback and stale WS turns immediately whenever the customer speaks.
4. **3 Starter Electronics Products (Interactive & Comparable)**
   - **LuminaVision X9 65" 4K OLED TV** (vs X7 QLED)
   - **AeroCool Inverter Pro 1.5T Smart AC** (vs 1.0T 3-Star)
   - **NovaBeat Pro ANC Wireless Earbuds** (vs Lite Edition)

---

## Quick Start

```powershell
# 1. Create virtual environment & install packages
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Optional: Add your free Gemini API key for live LLM, Embeddings & Audio STT
Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY=your_actual_key

# 3. Start the server
python server.py
```

Open:
- **Customer / Kiosk Showroom View (Public TV UI):** http://localhost:8080
- **Admin Control Panel (Protected by `ADMIN_PASSWORD`):** http://localhost:8080/admin *(default: `admin123` — override in `.env`)*
- **Interactive API Docs (Swagger):** http://localhost:8080/docs
- **WebSocket Voice Channel:** `ws://localhost:8080/ws/voice/{session_id}`

> **Offline Resilience:** Works out-of-the-box even without a `GEMINI_API_KEY` (local BM25 cross-lingual search + deterministic grounded answers + browser Web Speech / local SAPI5 TTS fallback).

---

## Project Structure

```text
├── server.py                      # FastAPI REST + WebSocket hub
├── src/
│   ├── config.py                  # EN/HI Neural voices, allowlists, config
│   ├── database.py                # Provider-abstracted SQLite repository (11 tables)
│   ├── seed.py                    # 3 Electronics starter products, specs & EN/HI scenes
│   ├── providers/
│   │   ├── interfaces.py          # STT, TTS, LLM, Embedding ABCs
│   │   ├── gemini_providers.py    # Gemini LLM, Embeddings, Multimodal Audio STT
│   │   └── tts_providers.py       # Free edge-tts (EN/HI) + offline SAPI5 fallback
│   ├── engines/
│   │   ├── intelligence.py        # Engine 1: Cross-lingual Hybrid RAG
│   │   ├── conversation.py        # Engine 2: Bilingual voice/text turns & abstention
│   │   └── demonstration.py       # Engine 3: Allowlisted demo_action & module registry
│   └── video_generator.py         # Optional EN/HI 1280x720 MP4 exporter (Devanagari fonts)
├── web/                           # Dark Showroom Glassmorphism UI + presenter assets
├── knowledge_base/                # Product-isolated starter manuals
├── tests/test_platform.py         # End-to-end automated verification suite
└── Dockerfile                     # Render 512 MB-safe image with Hindi fonts
```

---

## Verification

With the server running:
```powershell
python tests/test_platform.py
```
