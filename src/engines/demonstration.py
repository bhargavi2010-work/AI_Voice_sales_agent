"""Engine 3: Interactive Demonstration Engine & Allowlisted Action Controller.

Responsibilities:
- Manage structured product demonstration stages (Intro -> Features -> Summary)
- Validate EVERY LLM-emitted demo_action against a strict allowlist (security)
- Infer safe fallback demo_action from customer intent when running offline
- Maintain pluggable demo module registry (interactive_stage today;
  home_visualizer and smart_home slots ready for future expansion)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.config import ALLOWED_DEMO_ACTION_TYPES
from src.database import VoxDemoRepository, db


# Pluggable module registry for multi-category future expansion
DEMO_MODULE_REGISTRY: dict[str, dict[str, Any]] = {
    "interactive_stage": {
        "name": "Interactive Feature Walkthrough",
        "status": "active",
        "description": "Stage-by-stage visual device walkthrough with live feature hotspots and voice control.",
    },
    "home_visualizer": {
        "name": "Home Design & Surface Visualizer",
        "status": "roadmap",
        "description": "Future module: upload room photo to preview wall paints, tiles, and furniture placement.",
    },
    "smart_home": {
        "name": "Smart Home Live Simulation",
        "status": "roadmap",
        "description": "Future module: interactive smart lock, robot vacuum map, and lighting state simulation.",
    },
}


@dataclass
class ValidatedDemoAction:
    action_type: str
    target: str
    label: str

    def to_dict(self) -> dict[str, str]:
        return {
            "type": self.action_type,
            "target": self.target,
            "label": self.label,
        }


class InteractiveDemoEngine:
    """Engine 3: Safe controller connecting AI answers to visual product demonstrations."""

    def __init__(self, repo: VoxDemoRepository = db) -> None:
        self.repo = repo

    def get_modules(self) -> list[dict[str, Any]]:
        return [{"key": k, **v} for k, v in DEMO_MODULE_REGISTRY.items()]

    def get_scenes(self, product_key: str) -> list[dict[str, Any]]:
        return self.repo.list_scenes(product_key)

    def validate_action(
        self,
        product_key: str,
        raw_action: dict[str, Any] | None,
    ) -> ValidatedDemoAction:
        """Strictly validate LLM demo_action against allowlisted types & product stage keys."""
        if not isinstance(raw_action, dict):
            return ValidatedDemoAction("none", "", "")

        action_type = str(raw_action.get("type", "none")).strip().lower()
        if action_type not in ALLOWED_DEMO_ACTION_TYPES:
            return ValidatedDemoAction("none", "", "")

        target = str(raw_action.get("target", "")).strip().lower()
        label = str(raw_action.get("label", "")).strip()[:64]

        if action_type in ("pause_demo", "resume_demo", "none"):
            return ValidatedDemoAction(action_type, "", label)

        if action_type in ("show_specs", "compare_models"):
            return ValidatedDemoAction(action_type, target or action_type, label)

        # Stage / highlight actions must match a real stage_key or hotspot_target of THIS product
        scenes = self.repo.list_scenes(product_key)
        valid_targets = {s["stage_key"].lower(): s for s in scenes}
        for s in scenes:
            if s.get("hotspot_target"):
                valid_targets[s["hotspot_target"].lower()] = s

        matched = valid_targets.get(target)
        if not matched:
            return ValidatedDemoAction("none", "", "")

        if not label:
            label = matched.get("badge") or matched.get("title_en", "")
        return ValidatedDemoAction(action_type, matched["stage_key"], label[:64])

    def infer_action_from_question(
        self,
        product_key: str,
        question: str,
        intent: str,
        language: str = "en",
    ) -> ValidatedDemoAction:
        """Deterministic fallback action matcher so visual demo switching works even in offline mode."""
        q = (question or "").lower()
        scenes = self.repo.list_scenes(product_key)

        # Explicit comparison intent
        if intent == "comparison" or any(k in q for k in ("compare", "comparison", "difference", "vs", "tulna", "fark", "antar", "तुलना", "फर्क", "अंतर", "better", "lite", "x7", "3-star")):
            return ValidatedDemoAction(
                "compare_models",
                "compare",
                "मॉडल तुलना" if language == "hi" else "Model Comparison",
            )

        # Explicit spec / warranty / price
        if any(k in q for k in ("full spec", "specification", "dimensions", "weight", "watt", "all specs")):
            return ValidatedDemoAction(
                "show_specs",
                "specs",
                "स्पेसिफिकेशन" if language == "hi" else "Full Specifications",
            )

        # Pause / resume voice commands
        if any(k in q for k in ("pause demo", "stop demo", "ruko", "रुको", "roko")):
            return ValidatedDemoAction("pause_demo", "", "Paused" if language == "en" else "रोका गया")
        if any(k in q for k in ("resume demo", "continue demo", "aage badho", "आगे बढ़ो", "chalu karo")):
            return ValidatedDemoAction("resume_demo", "", "Resuming" if language == "en" else "जारी")

        # Match keywords against this product's scenes
        keyword_map: dict[str, tuple[str, ...]] = {
            "display": ("display", "screen", "oled", "brightness", "hdr", "picture", "nits", "स्क्रीन", "डिस्प्ले", "picture mode"),
            "sound": ("sound", "audio", "dolby", "speaker", "bass", "atmos", "awaz", "aawaz", "आवाज़", "आवाज", "साउंड"),
            "gaming_mode": ("game", "gaming", "ps5", "xbox", "144hz", "vrr", "allm", "latency", "fps", "गेमिंग", "गेम", "khel", "khelne"),
            "connectivity": ("port", "hdmi", "usb", "wifi", "wi-fi", "bluetooth", "earc", "connect", "पोर्ट", "कनेक्ट"),
            "cooling": ("cool", "cooling", "inverter", "ton", "heat", "54", "chill", "turbo", "thanda", "ठंडा", "कूलिंग"),
            "eco_mode": ("eco", "energy", "electricity", "bill", "5-star", "star", "convertible", "iseer", "bijli", "बिजली", "power"),
            "filtration": ("filter", "pm2.5", "dust", "air", "quiet", "whisper", "noise", "22 db", "फिल्टर", "clean"),
            "smart_control": ("app", "alexa", "google", "voice", "remote", "stabilizer", "smart", "रिमोट", "ऐप"),
            "anc_mode": ("anc", "noise", "cancel", "transparency", "call", "mic", "नॉइज़", "कॉल", "metro", "traffic"),
            "spatial_audio": ("spatial", "ldac", "driver", "bass", "music", "gaming", "45ms", "multipoint", "ऑडियो", "गाना"),
            "battery": ("battery", "hour", "charge", "charging", "qi", "wireless", "usb-c", "बैटरी", "चार्ज"),
            "fit_ipx": ("water", "sweat", "ip55", "ip68", "rain", "gym", "fit", "ear tip", "weight", "comfort", "पानी", "पसीना"),
            "camera": ("camera", "zoom", "photo", "lens", "48mp", "telephoto", "video", "4k", "कैमरा", "फ़ोटो", "फोटो"),
            "performance": ("chip", "processor", "a19", "speed", "ram", "cooling", "bgmi", "gaming", "5g", "wifi", "प्रोसेसर"),
        }

        scene_by_key = {s["stage_key"]: s for s in scenes}
        for stage_key, words in keyword_map.items():
            if stage_key in scene_by_key and any(w in q for w in words):
                sc = scene_by_key[stage_key]
                lbl = sc["title_hi"] if language == "hi" else (sc.get("badge") or sc["title_en"])
                return ValidatedDemoAction("highlight_feature", stage_key, lbl[:64])

        # Fallback: check title word overlap
        for sc in scenes:
            st = sc["stage_key"]
            if st != "intro" and st != "summary" and st.replace("_", " ") in q:
                lbl = sc["title_hi"] if language == "hi" else (sc.get("badge") or sc["title_en"])
                return ValidatedDemoAction("highlight_feature", st, lbl[:64])

        return ValidatedDemoAction("none", "", "")

    def build_comparison(self, product_key: str) -> dict[str, Any]:
        product = self.repo.get_product(product_key)
        if not product:
            return {}
        comp = product.get("comparison") or {}
        specs = product.get("specs") or []
        return {
            "product_key": product_key,
            "primary_name": product["name"],
            "primary_price": product.get("price_display", ""),
            "compare_name": comp.get("compare_name", "Alternative Model"),
            "compare_price": comp.get("compare_price", ""),
            "verdict_en": comp.get("verdict_en", ""),
            "verdict_hi": comp.get("verdict_hi", ""),
            "rows": [
                {
                    "group": s["group_name"],
                    "label": s["spec_label"],
                    "primary": s["spec_value"],
                    "secondary": s.get("compare_value", "—") or "—",
                }
                for s in specs
                if s.get("compare_value")
            ],
        }
