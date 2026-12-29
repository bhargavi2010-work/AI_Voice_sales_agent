"""LiveKit Backend Audio Publisher for D-ID Echo Sessions.

Connects to the LiveKit room using the server-only `echo_token`, waits for the
avatar participant, streams Edge TTS MP3/WAV bytes over `did.audio-stream`, and
issues instant interruptions over `did.interrupt`.

Gracefully detects whether the optional `livekit` Python package is installed
so offline/unit-test environments continue working cleanly.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.config import AUDIO_TMP_DIR, AVATAR_CACHE_DIR, get_logger
from src.providers.did_echo_provider import DIDEchoProvider, EchoSessionCredentials

logger = get_logger("voxdemo.livekit")

try:
    from livekit import rtc as _lk_rtc  # type: ignore
    LIVEKIT_SDK_AVAILABLE = True
except Exception:
    _lk_rtc = None
    LIVEKIT_SDK_AVAILABLE = False


def resolve_safe_audio_path(audio_ref: str) -> Path:
    """Resolve ONLY server-generated audio refs inside `outputs/audio/` or `outputs/avatar_cache/`.

    Rejects arbitrary filesystem paths, path traversal (`..`), and external URLs.
    """
    raw = (audio_ref or "").strip()
    if not raw or "://" in raw or raw.startswith("\\\\") or ".." in raw:
        raise ValueError("Invalid audio reference.")

    # Accept `/outputs/audio/<name>` or bare filename `<name>`
    norm = raw.replace("\\", "/")
    if norm.startswith("/outputs/audio/"):
        rel_name = norm[len("/outputs/audio/"):]
        base = AUDIO_TMP_DIR.resolve()
    elif norm.startswith("/outputs/avatar_cache/"):
        rel_name = norm[len("/outputs/avatar_cache/"):]
        base = AVATAR_CACHE_DIR.resolve()
    elif "/" not in norm:
        rel_name = norm
        base = AUDIO_TMP_DIR.resolve()
    else:
        raise ValueError("Audio reference must point to server-generated /outputs/audio/ files.")

    if not rel_name or "/" in rel_name or "\\" in rel_name:
        raise ValueError("Invalid audio filename.")

    candidate = (base / rel_name).resolve()
    if candidate.parent != base:
        raise ValueError("Path traversal blocked.")
    if candidate.suffix.lower() not in (".mp3", ".wav"):
        raise ValueError("Only server-generated MP3 or WAV audio files can be streamed to Echo.")
    if not candidate.exists() or not candidate.is_file():
        raise FileNotFoundError(f"Audio clip '{rel_name}' not found.")
    return candidate


@dataclass
class _EchoRoomState:
    app_session_id: str
    creds: EchoSessionCredentials
    room: Any = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    connected: bool = False


class LiveKitEchoManager:
    """In-memory registry of active D-ID Echo LiveKit rooms keyed by app `session_id`."""

    def __init__(self) -> None:
        self._rooms: dict[str, _EchoRoomState] = {}

    @property
    def sdk_available(self) -> bool:
        return LIVEKIT_SDK_AVAILABLE

    def has_session(self, app_session_id: str) -> bool:
        return app_session_id in self._rooms

    def get_public_status(self, app_session_id: str | None = None) -> dict[str, Any]:
        provider = DIDEchoProvider()
        info: dict[str, Any] = {
            "sdk_available": LIVEKIT_SDK_AVAILABLE,
            "configured": provider.is_configured,
            "enabled": bool(LIVEKIT_SDK_AVAILABLE and provider.is_configured),
            "active_sessions": len(self._rooms),
        }
        if app_session_id:
            st = self._rooms.get(app_session_id)
            info["session_active"] = bool(st and st.connected)
        return info

    async def start_session(self, app_session_id: str) -> dict[str, Any]:
        """Create a D-ID Echo session and connect backend publisher to LiveKit."""
        if not LIVEKIT_SDK_AVAILABLE:
            raise RuntimeError("Python package 'livekit' is not installed (run `pip install livekit`).")
        provider = DIDEchoProvider()
        if not provider.is_configured:
            raise RuntimeError("D-ID Echo requires both DID_API_KEY and DID_AGENT_ID.")

        # Close any previous session for this app session_id cleanly
        if app_session_id in self._rooms:
            await self.close_session(app_session_id)

        creds = await asyncio.to_thread(provider.create_session)
        livekit_url = creds.session_url.split("/room/")[0]

        room = _lk_rtc.Room()
        try:
            await room.connect(livekit_url, creds.echo_token)
            # Briefly wait for remote avatar participant to join
            for _ in range(30):
                if room.remote_participants:
                    break
                await asyncio.sleep(0.2)
        except Exception:
            try:
                await room.disconnect()
            except Exception:
                pass
            await asyncio.to_thread(provider.delete_session, creds.did_session_id)
            raise

        self._rooms[app_session_id] = _EchoRoomState(
            app_session_id=app_session_id,
            creds=creds,
            room=room,
            connected=True,
        )
        logger.info("Echo LiveKit session connected: app=%s did=%s", app_session_id, creds.did_session_id)
        return creds.public_dict()

    async def stream_audio_ref(self, app_session_id: str, audio_ref: str, interrupt_first: bool = False) -> dict[str, Any]:
        """Publish a validated server-generated MP3/WAV file over `did.audio-stream`."""
        st = self._rooms.get(app_session_id)
        if not st or not st.connected or st.room is None:
            raise RuntimeError("No active Echo session for this session_id.")

        audio_path = resolve_safe_audio_path(audio_ref)
        audio_bytes = await asyncio.to_thread(audio_path.read_bytes)
        fmt = "mp3" if audio_path.suffix.lower() == ".mp3" else "wav"

        async with st.lock:
            if interrupt_first:
                await self._send_interrupt(st)

            avatar_ids = [p.identity for p in st.room.remote_participants.values()]
            if not avatar_ids:
                raise RuntimeError("D-ID avatar participant is not yet connected to LiveKit room.")

            writer = await st.room.local_participant.stream_bytes(
                name=audio_path.name,
                topic="did.audio-stream",
                attributes={"format": fmt},
                destination_identities=avatar_ids,
            )
            chunk_size = 16384
            for i in range(0, len(audio_bytes), chunk_size):
                await writer.write(audio_bytes[i : i + chunk_size])
            await writer.aclose()

        return {"ok": True, "streamed": audio_path.name, "bytes": len(audio_bytes), "format": fmt}

    async def _send_interrupt(self, st: _EchoRoomState) -> None:
        try:
            await st.room.local_participant.send_text("{}", topic="did.interrupt")
        except Exception as exc:
            logger.warning("did.interrupt warning for %s: %s", st.app_session_id, exc)

    async def interrupt(self, app_session_id: str) -> dict[str, Any]:
        """Stop currently playing avatar speech immediately over `did.interrupt`."""
        st = self._rooms.get(app_session_id)
        if not st or not st.connected or st.room is None:
            return {"ok": False, "reason": "no_active_session"}
        await self._send_interrupt(st)
        return {"ok": True, "session_id": app_session_id}

    async def close_session(self, app_session_id: str) -> dict[str, Any]:
        st = self._rooms.pop(app_session_id, None)
        if not st:
            return {"ok": True, "closed": False}
        st.connected = False
        try:
            if st.room is not None:
                await st.room.disconnect()
        except Exception:
            pass
        provider = DIDEchoProvider()
        await asyncio.to_thread(provider.delete_session, st.creds.did_session_id)
        logger.info("Echo LiveKit session closed: app=%s", app_session_id)
        return {"ok": True, "closed": True}


echo_manager = LiveKitEchoManager()
