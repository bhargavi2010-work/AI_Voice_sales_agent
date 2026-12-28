"""Google Gemini concrete implementations for LLM, Embeddings, and Multimodal STT."""

from __future__ import annotations

import json
import re
from typing import Any

from src.config import (
    GEMINI_API_KEY,
    GEMINI_EMBEDDING_MODEL,
    GEMINI_MODEL,
    GEMINI_STT_MODEL,
    can_reach_gemini,
    get_logger,
    has_valid_gemini_key,
)
from src.providers.interfaces import EmbeddingProvider, LLMProvider, STTProvider, STTResult

logger = get_logger("voxdemo.gemini")


def _extract_json_block(text: str) -> dict[str, Any] | None:
    """Safely parse JSON from LLM output, handling markdown fences."""
    raw = (text or "").strip()
    if not raw:
        return None
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    candidate = fence.group(1) if fence else raw
    try:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(candidate[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except Exception:
                return None
    return None


def _get_genai_client(api_key: str):
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=25000,
            retry_options=types.HttpRetryOptions(attempts=2, initial_delay=0.4, max_delay=1.5),
        ),
    )


class GeminiLLMProvider(LLMProvider):
    """Gemini structured JSON LLM provider with automatic model fallback."""

    def __init__(self, api_key: str | None = None, model: str = GEMINI_MODEL) -> None:
        self.api_key = (api_key if api_key is not None else GEMINI_API_KEY).strip()
        self.preferred_model = model
        self.active_model: str = model

    @property
    def is_available(self) -> bool:
        return has_valid_gemini_key(self.api_key) and can_reach_gemini()

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.25,
    ) -> dict[str, Any] | None:
        if not self.is_available:
            return None
        from google.genai import types

        client = _get_genai_client(self.api_key)
        candidates = [
            self.preferred_model,
            "gemini-2.5-flash",
            "gemini-2.5-flash-lite",
            "gemini-2.0-flash",
        ]
        seen: set[str] = set()
        for model_name in candidates:
            if not model_name or model_name in seen:
                continue
            seen.add(model_name)
            try:
                cfg = types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=temperature,
                    response_mime_type="application/json",
                )
                resp = client.models.generate_content(
                    model=model_name,
                    contents=user_prompt,
                    config=cfg,
                )
                if resp and resp.text:
                    parsed = _extract_json_block(resp.text)
                    if parsed is not None:
                        self.active_model = model_name
                        return parsed
            except Exception as exc:
                logger.warning("Gemini LLM model %s failed: %s", model_name, exc)
                continue
        return None


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Dense semantic embeddings via gemini-embedding-001."""

    def __init__(self, api_key: str | None = None, model: str = GEMINI_EMBEDDING_MODEL) -> None:
        self.api_key = (api_key if api_key is not None else GEMINI_API_KEY).strip()
        self.model = model

    @property
    def is_available(self) -> bool:
        return has_valid_gemini_key(self.api_key) and can_reach_gemini()

    def embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        if not texts or not self.is_available:
            return None
        try:
            client = _get_genai_client(self.api_key)
            vectors: list[list[float]] = []
            # Batch in groups of 32 for reliability
            batch_size = 32
            for i in range(0, len(texts), batch_size):
                batch = [t[:2000] if t else " " for t in texts[i : i + batch_size]]
                resp = client.models.embed_content(model=self.model, contents=batch)
                for emb in resp.embeddings:
                    vectors.append([float(x) for x in emb.values])
            return vectors if len(vectors) == len(texts) else None
        except Exception as exc:
            logger.warning("Gemini embedding failed (falling back to BM25): %s", exc)
            return None


class GeminiSTTProvider(STTProvider):
    """Zero-RAM multilingual STT powered by Gemini native audio understanding.

    Accurately transcribes English (en-IN), Hindi (hi-IN), and mixed Hinglish
    while returning per-turn language detection.
    """

    def __init__(self, api_key: str | None = None, model: str = GEMINI_STT_MODEL) -> None:
        self.api_key = (api_key if api_key is not None else GEMINI_API_KEY).strip()
        self.preferred_model = model

    @property
    def is_available(self) -> bool:
        return has_valid_gemini_key(self.api_key) and can_reach_gemini()

    def transcribe(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        language_hint: str = "auto",
    ) -> STTResult:
        if not audio_bytes:
            return STTResult("", "en", "english", "low", "empty")
        if not self.is_available:
            return STTResult("", "en", "english", "low", "unavailable")

        from google.genai import types

        hint_text = (
            "The user may speak English, Hindi, Hinglish, German, French, or Spanish."
            if language_hint == "auto"
            else f"Expected language hint: {language_hint}."
        )
        prompt = (
            "Transcribe this short customer voice query accurately. "
            f"{hint_text} "
            "Rules:\n"
            "1. Keep technical product terms (OLED, 144Hz, HDMI 2.1, VRR, ANC, Inverter, Wi-Fi, 5-Star, battery, warranty) readable.\n"
            "2. If Hindi (Devanagari): detected_language='hi', detected_style='hindi'.\n"
            "3. If mixed Hindi-English (Hinglish): detected_language='hi', detected_style='hinglish'.\n"
            "4. If German: detected_language='de', detected_style='german'.\n"
            "5. If French: detected_language='fr', detected_style='french'.\n"
            "6. If Spanish: detected_language='es', detected_style='spanish'.\n"
            "7. If English: detected_language='en', detected_style='english'.\n"
            "8. If silence/unintelligible, return empty transcript.\n"
            "Return ONLY valid JSON: "
            '{"transcript": "...", "detected_language": "en|hi|de|fr|es", "detected_style": "english|hindi|hinglish|german|french|spanish", "confidence": "high|medium|low"}'
        )

        client = _get_genai_client(self.api_key)
        candidates = [self.preferred_model, "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]
        seen: set[str] = set()
        for model_name in candidates:
            if not model_name or model_name in seen:
                continue
            seen.add(model_name)
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=[
                        types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                        prompt,
                    ],
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        response_mime_type="application/json",
                    ),
                )
                parsed = _extract_json_block(resp.text or "") if resp else None
                if parsed is not None:
                    raw_lang = str(parsed.get("detected_language", "en")).lower()[:2]
                    lang = raw_lang if raw_lang in ("en", "hi", "de", "fr", "es") else "en"
                    style_map = {"en": "english", "hi": "hindi", "de": "german", "fr": "french", "es": "spanish"}
                    style = str(parsed.get("detected_style", style_map[lang])).lower()
                    if style not in ("english", "hindi", "hinglish", "german", "french", "spanish"):
                        style = style_map[lang]
                    conf = str(parsed.get("confidence", "high")).lower()
                    if conf not in ("high", "medium", "low"):
                        conf = "medium"
                    return STTResult(
                        transcript=str(parsed.get("transcript", "")).strip(),
                        detected_language=lang,
                        detected_style=style,
                        confidence=conf,
                        provider=f"gemini-stt ({model_name})",
                    )
            except Exception as exc:
                logger.warning("Gemini STT model %s failed: %s", model_name, exc)
                continue

        return STTResult("", "en", "english", "low", "failed")
