"""Real-Human Talking Avatar Provider powered by D-ID Talks API.

Features:
- Uses D-ID HTTP Basic Auth (auto-encodes `user:pass` -> Base64)
- Uploads our studio presenter portrait ONCE and caches D-ID image URL
- Uses native Microsoft Neural TTS voices across all 5 languages
  (English, Hindi, German, French, Spanish) for natural lip-sync + blinks + head motion
- Caches rendered `.mp4` clips locally inside `outputs/avatar_cache/`
  so replaying demos costs ZERO extra free-trial credits!
- Graceful fallback whenever credits run out, offline, or unconfigured.
"""

from __future__ import annotations

import base64
import hashlib
import time
from pathlib import Path
from typing import Any

import httpx

from src.config import (
    ASSETS_DIR,
    AVATAR_CACHE_DIR,
    DID_API_KEY,
    get_logger,
    has_valid_did_key,
    resolve_tts_voice,
)

logger = get_logger("voxdemo.did")

DID_BASE = "https://api.d-id.com"
_UPLOADED_IMAGE_CACHE: dict[str, str] = {}
_DID_EXHAUSTED = False


def _auth_header(api_key: str) -> str:
    raw = api_key.strip()
    # D-ID Studio issues "username:password"; HTTP Basic requires base64 encoding.
    encoded = base64.b64encode(raw.encode("utf-8")).decode("ascii")
    return f"Basic {encoded}"


class DIDAvatarProvider:
    """Plug-and-play D-ID Talks lip-sync avatar provider with local caching."""

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = (api_key if api_key is not None else DID_API_KEY).strip()

    @property
    def is_configured(self) -> bool:
        return has_valid_did_key(self.api_key)

    def _headers(self, json_body: bool = False) -> dict[str, str]:
        h = {
            "accept": "application/json",
            "authorization": _auth_header(self.api_key),
        }
        if json_body:
            h["content-type"] = "application/json"
        return h

    def get_credits(self) -> dict[str, Any]:
        """Fetch remaining D-ID trial/plan credits for diagnostics & Admin status."""
        if not self.is_configured:
            return {"configured": False, "remaining": 0, "total": 0, "error": "No DID_API_KEY configured"}
        try:
            with httpx.Client(timeout=12.0) as client:
                r = client.get(f"{DID_BASE}/credits", headers=self._headers())
            if r.status_code == 200:
                data = r.json()
                return {
                    "configured": True,
                    "remaining": data.get("remaining", 0),
                    "total": data.get("total", 0),
                    "plan": data.get("credits", [{}])[0].get("plan_group", "") if data.get("credits") else "",
                    "raw_status": "ok",
                }
            return {"configured": True, "remaining": 0, "total": 0, "error": f"HTTP {r.status_code}: {r.text[:160]}"}
        except Exception as exc:
            return {"configured": True, "remaining": 0, "total": 0, "error": str(exc)[:160]}

    def _ensure_source_url(self, image_path: Path) -> str:
        cache_file = AVATAR_CACHE_DIR / f"src_{image_path.name}.url"
        mem = _UPLOADED_IMAGE_CACHE.get(str(image_path))
        if mem:
            return mem
        if cache_file.exists():
            saved = cache_file.read_text(encoding="utf-8").strip()
            if saved.startswith("s3://") or saved.startswith("https://"):
                _UPLOADED_IMAGE_CACHE[str(image_path)] = saved
                return saved

        mime = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
        with httpx.Client(timeout=30.0) as client:
            with image_path.open("rb") as fh:
                r = client.post(
                    f"{DID_BASE}/images",
                    headers=self._headers(json_body=False),
                    files={"image": (image_path.name, fh, mime)},
                )
        if r.status_code not in (200, 201):
            raise RuntimeError(f"D-ID image upload failed ({r.status_code}): {r.text[:220]}")
        url = r.json().get("url", "")
        if not url:
            raise RuntimeError("D-ID image upload returned empty url.")
        _UPLOADED_IMAGE_CACHE[str(image_path)] = url
        try:
            cache_file.write_text(url, encoding="utf-8")
        except Exception:
            pass
        return url

    def generate_talk(
        self,
        text: str,
        language: str = "en",
        gender: str = "female",
        presenter_image: str = "presenter_showroom_waist.jpg",
        timeout_sec: float = 35.0,
    ) -> dict[str, Any]:
        """Generate (or return cached) D-ID talking-head MP4 of the waist-up blue-blazer presenter."""
        clean_text = " ".join((text or "").strip().split())
        if not clean_text:
            return {"ok": False, "error": "Empty text"}

        voice_id = resolve_tts_voice(language=language, gender=gender)
        img_path = ASSETS_DIR / Path(presenter_image).name
        if not img_path.exists():
            img_path = ASSETS_DIR / "presenter_showroom_waist.jpg"

        # Check requested image cache first, then fallback to already-cached presenter MP4s
        # so pre-rendered jury demo videos play INSTANTLY with ZERO extra D-ID credits!
        candidate_imgs = [img_path.name]
        for alt in ("presenter_female.jpg", "presenter_showroom_waist.jpg", "showroom_living_room.jpg"):
            if alt not in candidate_imgs:
                candidate_imgs.append(alt)

        for cname in candidate_imgs:
            digest = hashlib.sha1(f"{cname}:{voice_id}:{clean_text}".encode("utf-8")).hexdigest()[:16]
            local_mp4 = AVATAR_CACHE_DIR / f"did_{digest}.mp4"
            if local_mp4.exists() and local_mp4.stat().st_size > 10_000:
                return {
                    "ok": True,
                    "video_url": f"/outputs/avatar_cache/{local_mp4.name}",
                    "cached": True,
                    "voice": voice_id,
                    "provider": "d-id-cached",
                }

        digest = hashlib.sha1(f"{img_path.name}:{voice_id}:{clean_text}".encode("utf-8")).hexdigest()[:16]
        local_mp4 = AVATAR_CACHE_DIR / f"did_{digest}.mp4"

        global _DID_EXHAUSTED
        if not self.is_configured:
            return {"ok": False, "error": "DID_API_KEY not configured"}
        if _DID_EXHAUSTED:
            return {"ok": False, "error": "D-ID free trial credits exhausted", "status_code": 402}

        try:
            source_url = self._ensure_source_url(img_path)
            payload = {
                "source_url": source_url,
                "script": {
                    "type": "text",
                    "input": clean_text[:650],
                    "provider": {
                        "type": "microsoft",
                        "voice_id": voice_id,
                    },
                },
                "config": {
                    "fluent": True,
                    "stitch": True,
                },
            }
            with httpx.Client(timeout=25.0) as client:
                create_res = client.post(f"{DID_BASE}/talks", headers=self._headers(json_body=True), json=payload)
            if create_res.status_code == 402:
                _DID_EXHAUSTED = True
                return {"ok": False, "error": "D-ID free trial credits exhausted", "status_code": 402}
            if create_res.status_code not in (200, 201):
                logger.warning("D-ID create failed (%s): %s", create_res.status_code, create_res.text[:240])
                return {"ok": False, "error": f"D-ID create error ({create_res.status_code})"}

            talk_id = create_res.json().get("id")
            if not talk_id:
                return {"ok": False, "error": "D-ID did not return a talk id"}

            deadline = time.time() + timeout_sec
            result_url = ""
            with httpx.Client(timeout=20.0) as client:
                while time.time() < deadline:
                    time.sleep(0.9)
                    poll = client.get(f"{DID_BASE}/talks/{talk_id}", headers=self._headers())
                    if poll.status_code != 200:
                        continue
                    data = poll.json()
                    status = data.get("status", "")
                    if status == "done":
                        result_url = data.get("result_url", "")
                        break
                    if status in ("error", "rejected"):
                        return {"ok": False, "error": data.get("error", {}).get("description", f"D-ID status={status}")}

            if not result_url:
                return {"ok": False, "error": "D-ID generation timed out"}

            # Download and cache MP4 locally so future replays cost ZERO credits!
            with httpx.Client(timeout=45.0, follow_redirects=True) as client:
                vid_res = client.get(result_url)
            if vid_res.status_code == 200 and len(vid_res.content) > 10_000:
                local_mp4.write_bytes(vid_res.content)
                return {
                    "ok": True,
                    "video_url": f"/outputs/avatar_cache/{local_mp4.name}",
                    "cached": False,
                    "voice": voice_id,
                    "provider": "d-id-live",
                }
            return {"ok": True, "video_url": result_url, "cached": False, "voice": voice_id, "provider": "d-id-remote"}
        except Exception as exc:
            logger.warning("D-ID avatar generation failed (falling back to fast presenter): %s", exc)
            return {"ok": False, "error": str(exc)[:200]}
