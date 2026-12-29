"""Text-to-Speech providers: Free Microsoft Neural TTS (edge-tts) + Windows SAPI5 fallback.

When server-side TTS is unavailable (e.g., offline Linux container), returns
`engine='unavailable'` with `audio_path=None` so the browser can use Web Speech
Synthesis instead of playing a synthetic beep tone.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import subprocess
from pathlib import Path

from src.config import can_reach_edge_tts, get_logger, resolve_tts_voice
from src.providers.interfaces import TTSProvider, TTSResult

logger = get_logger("voxdemo.tts")


def _run_async(coro) -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)
        return
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(lambda: asyncio.run(coro)).result()


async def _edge_save(text: str, voice: str, output_path: Path) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice)
    await comm.save(str(output_path))


def _windows_sapi_wav(text: str, wav_path: Path) -> bool:
    """Offline fallback using built-in Windows .NET SpeechSynthesizer."""
    safe = text.replace("'", "''").replace("\n", " ").replace("\r", " ")
    safe_path = str(wav_path).replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = 1; "
        f"$s.SetOutputToWaveFile('{safe_path}'); "
        f"$s.Speak('{safe}'); "
        "$s.Dispose();"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            timeout=25,
        )
        return res.returncode == 0 and wav_path.exists() and wav_path.stat().st_size > 800
    except Exception:
        return False


class EdgeTTSProvider(TTSProvider):
    """High-quality free Neural TTS supporting EN/HI/DE/FR/ES Male & Female voices."""

    def synthesize(
        self,
        text: str,
        output_path: Path,
        language: str = "en",
        gender: str = "female",
        voice_override: str | None = None,
    ) -> TTSResult:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        clean = " ".join((text or "").strip().split())
        if not clean:
            clean = "मैं आपकी क्या मदद कर सकता हूँ?" if language == "hi" else "How can I help you with this product?"
        voice = resolve_tts_voice(language=language, gender=gender, override=voice_override)

        mp3_path = output_path.with_suffix(".mp3")
        if can_reach_edge_tts():
            try:
                _run_async(_edge_save(clean, voice, mp3_path))
                if mp3_path.exists() and mp3_path.stat().st_size >= 400:
                    return TTSResult(audio_path=mp3_path, engine="edge-tts", voice=voice, language=language)
            except Exception as exc:
                logger.warning("edge-tts failed (%s), trying OS fallback", exc)

        wav_path = output_path.with_suffix(".wav")
        if _windows_sapi_wav(clean, wav_path):
            return TTSResult(audio_path=wav_path, engine="windows-sapi5", voice="system-sapi5", language=language)

        logger.warning("Server TTS unavailable for lang=%s; signaling browser speech synthesis fallback.", language)
        return TTSResult(audio_path=None, engine="unavailable", voice="browser-speech", language=language)
