"""Real-Time D-ID Echo Sessions Provider (API v2).

Architecture:
- Your own STT (Gemini Audio STT), RAG/LLM (Gemini + SQLite Hybrid RAG), and
  TTS (Microsoft Edge Neural TTS MP3) stay 100% independent.
- Backend creates an Echo Session via `POST /agents/v2/sessions` with
  `{"agent_id": DID_AGENT_ID, "session_type": "echo"}`.
- Returns frontend LiveKit credentials (`session_id`, `session_url`, `session_token`)
  while keeping `echo_token` STRICTLY server-side for publishing audio.
- Existing `DIDAvatarProvider` (Talks MP4 cache) stays intact as fallback!
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any

import httpx

from src.config import DID_AGENT_ID, DID_API_KEY, get_logger, has_valid_echo_config

logger = get_logger("voxdemo.did_echo")

DID_BASE = "https://api.d-id.com"


def _auth_header(api_key: str) -> str:
    encoded = base64.b64encode(api_key.strip().encode("utf-8")).decode("ascii")
    return f"Basic {encoded}"


@dataclass
class EchoSessionCredentials:
    did_session_id: str
    session_url: str
    session_token: str
    echo_token: str
    interrupt_enabled: bool = True

    def public_dict(self) -> dict[str, Any]:
        """Safe subset returned to browser — NEVER exposes `echo_token`!"""
        return {
            "did_session_id": self.did_session_id,
            "session_url": self.session_url,
            "session_token": self.session_token,
            "interrupt_enabled": self.interrupt_enabled,
        }


class DIDEchoProvider:
    """Creates and closes real-time D-ID Echo Sessions."""

    def __init__(self, api_key: str | None = None, agent_id: str | None = None) -> None:
        self.api_key = (api_key if api_key is not None else DID_API_KEY).strip()
        self.agent_id = (agent_id if agent_id is not None else DID_AGENT_ID).strip()

    @property
    def is_configured(self) -> bool:
        return has_valid_echo_config(self.api_key, self.agent_id)

    def _headers(self) -> dict[str, str]:
        return {
            "accept": "application/json",
            "content-type": "application/json",
            "authorization": _auth_header(self.api_key),
        }

    def create_session(self) -> EchoSessionCredentials:
        if not self.is_configured:
            raise RuntimeError("D-ID Echo is not configured (set DID_API_KEY and DID_AGENT_ID).")

        payload = {
            "agent_id": self.agent_id,
            "session_type": "echo",
        }
        with httpx.Client(timeout=20.0) as client:
            res = client.post(f"{DID_BASE}/agents/v2/sessions", headers=self._headers(), json=payload)

        if res.status_code == 402:
            raise RuntimeError("D-ID Echo credits exhausted (HTTP 402).")
        if res.status_code not in (200, 201):
            logger.warning("D-ID Echo session create failed (%s): %s", res.status_code, res.text[:240])
            raise RuntimeError(f"D-ID Echo session error (HTTP {res.status_code}).")

        data = res.json()
        did_session_id = str(data.get("id") or data.get("session_id") or "")
        session_url = str(data.get("session_url") or "")
        session_token = str(data.get("session_token") or "")
        echo_token = str(data.get("echo_token") or "")
        if not (did_session_id and session_url and session_token and echo_token):
            raise RuntimeError("D-ID Echo response missing required LiveKit credentials.")

        return EchoSessionCredentials(
            did_session_id=did_session_id,
            session_url=session_url,
            session_token=session_token,
            echo_token=echo_token,
            interrupt_enabled=bool(data.get("interrupt_enabled", True)),
        )

    def delete_session(self, did_session_id: str) -> bool:
        if not self.is_configured or not did_session_id:
            return False
        try:
            with httpx.Client(timeout=12.0) as client:
                r = client.delete(f"{DID_BASE}/agents/v2/sessions/{did_session_id}", headers=self._headers())
            return r.status_code in (200, 202, 204)
        except Exception as exc:
            logger.warning("D-ID Echo delete warning for %s: %s", did_session_id, exc)
            return False
