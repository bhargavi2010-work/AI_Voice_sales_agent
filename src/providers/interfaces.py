"""Abstract Provider Interfaces for swap-ready AI/ML backends.

Allows future migration from:
- Gemini STT -> Google Cloud STT / Whisper
- edge-tts -> Google Cloud TTS / ElevenLabs
- Gemini LLM -> OpenAI / Anthropic / Local Ollama
- SQLite Hybrid Vector Store -> Qdrant / pgvector
without modifying any of the 3 core platform engines.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class STTResult:
    transcript: str
    detected_language: str   # "en" or "hi"
    detected_style: str      # "english", "hindi", or "hinglish"
    confidence: str          # "high", "medium", "low"
    provider: str


@dataclass
class TTSResult:
    audio_path: Path | None
    engine: str
    voice: str
    language: str


class STTProvider(ABC):
    @abstractmethod
    def transcribe(
        self,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        language_hint: str = "auto",
    ) -> STTResult:
        """Transcribe spoken audio and detect language per turn."""


class TTSProvider(ABC):
    @abstractmethod
    def synthesize(
        self,
        text: str,
        output_path: Path,
        language: str = "en",
        gender: str = "female",
        voice_override: str | None = None,
    ) -> TTSResult:
        """Synthesize natural speech audio in the requested language."""


class LLMProvider(ABC):
    @abstractmethod
    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.25,
    ) -> dict[str, Any] | None:
        """Generate structured JSON response from the LLM."""


class EmbeddingProvider(ABC):
    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        """Return dense semantic vectors for texts, or None if unavailable."""
