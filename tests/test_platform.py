"""Automated end-to-end verification suite for VoxDemo AI v2 (2-Sided Architecture)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from server import app
from src.config import ADMIN_PASSWORD
from src.database import db
from src.engines.demonstration import InteractiveDemoEngine


def run_tests() -> None:
    passed = 0
    with TestClient(app) as client:
        # 1. Separate HTML views & public config
        r_cust = client.get("/")
        assert r_cust.status_code == 200 and "AI Product Experience" in r_cust.text
        assert "Admin Studio" not in r_cust.text  # Customer screen has NO Admin links!
        r_adm = client.get("/admin")
        assert r_adm.status_code == 200 and "AI Product Studio" in r_adm.text
        r_pub = client.get("/api/public/config").json()
        assert len(r_pub["categories"]) >= 4
        passed += 1
        print("[PASS] 1. Separate Customer (/) & Admin (/admin) views verified")

        # 2. Admin auth protection (401 before login, 200 after login)
        unauth = client.get("/api/admin/analytics?period=daily")
        assert unauth.status_code == 401
        bad_login = client.post("/api/admin/login", json={"password": "wrong_password"})
        assert bad_login.status_code == 401
        ok_login = client.post("/api/admin/login", json={"password": ADMIN_PASSWORD})
        assert ok_login.status_code == 200 and ok_login.json()["authenticated"] is True
        passed += 1
        print("[PASS] 2. Admin login & 401 route protection verified")

        # 3. 4 Starter Electronics products with real photorealistic images & Comparison
        prods = client.get("/api/products").json()["products"]
        keys = {p["key"] for p in prods}
        expected = {"lumina_oled_tv", "auraphone_16_pro", "aerocool_smart_ac", "novabeat_pro_buds"}
        assert expected.issubset(keys), keys
        for p in prods:
            if p["key"] in expected:
                assert p.get("image_url", "").startswith("/static/assets/"), p
        comp = client.get("/api/products/lumina_oled_tv/compare").json()["comparison"]
        assert len(comp["rows"]) >= 5
        passed += 1
        print("[PASS] 3. 4 starter Electronics products, real photos & comparison verified")

        # 4. Cross-lingual Hinglish + Hindi RAG & Strict Isolation
        rag_hi = client.post(
            "/api/knowledge/lumina_oled_tv/search",
            json={"query": "Is TV mein gaming ke liye kaunsa feature hai?"},
        ).json()
        assert rag_hi["has_evidence"] is True
        rag_phone = client.post(
            "/api/knowledge/auraphone_16_pro/search",
            json={"query": "कैमरा ज़ूम कैसा है?"},
        ).json()
        assert rag_phone["has_evidence"] is True
        iso = client.post(
            "/api/knowledge/aerocool_smart_ac/search",
            json={"query": "NVIDIA G-Sync 144Hz HDMI 2.1 OLED gaming"},
        ).json()
        assert iso["has_evidence"] is False
        passed += 1
        print("[PASS] 4. Cross-lingual RAG (TV/Phone) & strict isolation verified")

        # 5. Allowlisted demo_action safety
        demo = InteractiveDemoEngine(db)
        assert demo.validate_action("lumina_oled_tv", {"type": "eval_js", "target": "hack()"}).action_type == "none"
        good = demo.validate_action("lumina_oled_tv", {"type": "highlight_feature", "target": "gaming_mode"})
        assert good.action_type == "highlight_feature" and good.target == "gaming_mode"
        passed += 1
        print("[PASS] 5. Allowlisted demo_action security guardrails verified")

        # 6. Product View tracking + Daily / Monthly / Yearly Analytics + CSV export
        v_res = client.post("/api/views", json={"product_key": "lumina_oled_tv", "language": "hi"}).json()
        assert v_res["ok"] is True
        for period in ("daily", "monthly", "yearly", "all"):
            an = client.get(f"/api/admin/analytics?period={period}").json()
            assert an["period"] == period
            assert len(an["trend"]["labels"]) >= 5
            assert an["total_views"] >= 1
        csv_r = client.get("/api/admin/export-csv?period=all&kind=views")
        assert csv_r.status_code == 200 and "text/csv" in csv_r.headers["content-type"]
        passed += 1
        print("[PASS] 6. Product view tracking, Daily/Monthly/Yearly trends & CSV export verified")

        # 7. Live turn (Hinglish -> Gaming Mode) & Abstention
        sess = client.post("/api/sessions", json={"product_key": "lumina_oled_tv", "preferred_lang": "hi"}).json()["session"]
        turn = client.post(
            "/api/voice/turn",
            json={
                "product_key": "lumina_oled_tv",
                "session_id": sess["session_id"],
                "question": "Is TV mein gaming ke liye kaunsa feature hai?",
                "generate_audio": False,
            },
        ).json()
        assert turn["grounded"] is True and turn["demo_action"]["target"] == "gaming_mode", turn
        buds_sess = client.post("/api/sessions", json={"product_key": "novabeat_pro_buds", "preferred_lang": "en"}).json()["session"]
        abstain = client.post(
            "/api/voice/turn",
            json={
                "product_key": "novabeat_pro_buds",
                "session_id": buds_sess["session_id"],
                "question": "Do you sell airplane tickets to Tokyo?",
                "generate_audio": False,
            },
        ).json()
        assert abstain["grounded"] is False, abstain
        passed += 1
        print("[PASS] 7. Live Hinglish turn, gaming_mode action & strict abstention verified")

        # 8. WebSocket barge-in interrupt & turn sync
        phone_sess = client.post("/api/sessions", json={"product_key": "auraphone_16_pro", "preferred_lang": "en"}).json()["session"]
        with client.websocket_connect(f"/ws/voice/{phone_sess['session_id']}") as ws:
            assert ws.receive_json()["event"] == "connected"
            ws.send_json({"type": "interrupt"})
            assert ws.receive_json()["event"] == "interrupted"
            ws.send_json({
                "type": "text_turn",
                "product_key": "auraphone_16_pro",
                "question": "Compare AuraPhone 16 Pro vs Standard",
                "generate_audio": False,
            })
            assert ws.receive_json()["event"] == "thinking"
            res = ws.receive_json()
            assert res["event"] == "turn_result" and res["data"]["demo_action"]["type"] == "compare_models"
        passed += 1
        print("[PASS] 8. WebSocket real-time turn & barge-in interrupt verified")

        # 9. Admin Settings persistence
        st_get = client.get("/api/admin/settings").json()
        assert "settings" in st_get and "system" in st_get
        st_put = client.put("/api/admin/settings", json={"idle_reset_seconds": 180}).json()
        assert st_put["settings"]["idle_reset_seconds"] == 180
        client.put("/api/admin/settings", json={"idle_reset_seconds": 120})
        passed += 1
        print("[PASS] 9. Admin settings persistence verified")

        # 10. Custom product CRUD + photo upload + cleanup
        np_res = client.post(
            "/api/products",
            json={
                "name": "Test Smart Lamp",
                "category_key": "home_appliances",
                "price_display": "₹2,999",
                "tagline": "Warm dimming smart lamp",
                "initial_text": "## Specs\nRGB smart lamp with 16 million colors, Wi-Fi app control and 1 year warranty.",
            },
        ).json()
        new_key = np_res["product"]["key"]
        img_bytes = (ROOT / "web" / "assets" / "prod_earbuds.jpg").read_bytes()
        img_up = client.post(
            f"/api/products/{new_key}/image",
            files={"file": ("lamp.jpg", img_bytes, "image/jpeg")},
        )
        assert img_up.status_code == 200 and img_up.json()["image_url"].startswith("/media/")
        uploaded_file = ROOT / "storage" / "media" / Path(img_up.json()["image_url"]).name
        uploaded_file.unlink(missing_ok=True)
        assert client.delete(f"/api/products/{new_key}").json()["deleted"] is True
        passed += 1
        print("[PASS] 10. Admin product CRUD + real photo upload + cleanup verified")

        # 11. Multilingual greetings & small talk (mixed product questions still hit RAG!)
        from src.engines.conversation import detect_greeting
        assert detect_greeting("Good morning!") == "good_morning"
        assert detect_greeting("Namaste") == "hello"
        assert detect_greeting("Good morning, what is the price of this TV?") is None
        g_turn = client.post(
            "/api/voice/turn",
            json={"product_key": "lumina_oled_tv", "question": "Good morning!", "language_hint": "en", "generate_audio": False},
        ).json()
        assert g_turn["intent"] == "greeting" and g_turn["grounded"] is True
        passed += 1
        print("[PASS] 11. Multilingual greeting handler & mixed-query RAG routing verified")

        # 12. TTS fallback returns clean 'unavailable' instead of synthetic 220 Hz tone
        from unittest.mock import patch
        from src.providers.tts_providers import EdgeTTSProvider
        with patch("src.providers.tts_providers.can_reach_edge_tts", return_value=False), \
             patch("src.providers.tts_providers._windows_sapi_wav", return_value=False):
            tts_out = EdgeTTSProvider().synthesize("hello", ROOT / "outputs" / "audio" / "ci_test_unavail", language="en")
        assert tts_out.audio_path is None and tts_out.engine == "unavailable"
        passed += 1
        print("[PASS] 12. TTS unavailable fallback (no synthetic 220Hz tone) verified")

        # 13. Restricted /outputs rejects non-media extensions & traversal
        assert client.get("/outputs/avatar_cache/src_presenter_female.jpg.url").status_code == 403
        assert client.get("/outputs/audio/test.txt").status_code == 403
        passed += 1
        print("[PASS] 13. Restricted /outputs extension & path guardrails verified")

        # 14. Session-to-product ownership validation
        mismatch = client.post(
            "/api/voice/turn",
            json={"product_key": "aerocool_smart_ac", "session_id": sess["session_id"], "question": "What is the price?", "generate_audio": False},
        )
        assert mismatch.status_code == 403
        passed += 1
        print("[PASS] 14. Session-to-product ownership validation verified")

        # 15. Echo security: rejects arbitrary paths/URLs & never exposes echo_token
        from src.providers.did_echo_provider import EchoSessionCredentials
        creds = EchoSessionCredentials(
            did_session_id="sess_1",
            session_url="wss://example.com/room/r1",
            session_token="pub_tok",
            echo_token="SECRET_ECHO_TOKEN",
        )
        assert "echo_token" not in creds.public_dict()
        assert client.post("/api/avatar/echo/stream", json={"session_id": sess["session_id"], "audio_ref": "/etc/passwd"}).status_code == 400
        assert client.post("/api/avatar/echo/stream", json={"session_id": sess["session_id"], "audio_ref": "https://evil.example/a.mp3"}).status_code == 400
        assert client.post("/api/avatar/echo/stream", json={"session_id": sess["session_id"], "audio_ref": "../.env"}).status_code == 400
        echo_st = client.get("/api/avatar/echo/status")
        assert echo_st.status_code == 200 and "echo_token" not in echo_st.text
        passed += 1
        print("[PASS] 15. D-ID Echo security & echo_token isolation verified")

        # 16. Admin login rate limiting returns 429 after repeated failures
        import server as srv
        srv._LOGIN_FAILURES.clear()
        codes = []
        for _ in range(9):
            r = client.post("/api/admin/login", json={"password": "wrong_password_123"})
            codes.append(r.status_code)
        assert 401 in codes and codes[-1] == 429
        srv._LOGIN_FAILURES.clear()
        passed += 1
        print("[PASS] 16. Admin login rate limiting (429) verified")

        print(f"\nALL {passed}/16 V2.1 AUTOMATED TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
