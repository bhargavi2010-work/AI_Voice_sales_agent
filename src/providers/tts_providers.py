"""Text-to-Speech providers: Free Microsoft Neural TTS (edge-tts) + offline Windows SAPI5 fallback."""

from __future__ import annotations

import asyncio
import concurrent.futures
import math
import struct
import subprocess
import wave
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


def _silent_wave_fallback(text: str, wav_path: Path) -> None:
    """Last-resort clean WAV tone/silence so offline CI never crashes."""
    sr = 16000
    dur = max(1.5, min(6.0, len(text.split()) * 0.28))
    n = int(sr * dur)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            env = 0.04 * math.sin(2.0 * math.pi * 4.0 * i / sr)
            sample = int(max(-32767, min(32767, env * math.sin(2.0 * math.pi * 220.0 * i / sr) * 32767)))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))


class EdgeTTSProvider(TTSProvider):
    """High-quality free Neural TTS supporting Hindi (Swara/Madhur) and English (Neerja/Prabhat/Aria/Guy)."""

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
                logger.warning("edge-tts failed (%s), using offline fallback", exc)

        wav_path = output_path.with_suffix(".wav")
        if _windows_sapi_wav(clean, wav_path):
            return TTSResult(audio_path=wav_path, engine="windows-sapi5", voice="system-sapi5", language=language)
        _silent_wave_fallback(clean, wav_path)
        return TTSResult(audio_path=wav_path, engine="synthetic-offline", voice="offline", language=language)
