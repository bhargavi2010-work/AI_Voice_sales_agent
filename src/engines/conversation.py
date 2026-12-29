"""Engine 2: Live Conversation Engine (Multilingual Voice Turn + Grounded LLM).

Responsibilities:
- Per-turn language & style detection (English, Hindi Devanagari, Hinglish)
- Intent detection (feature_query, pricing, comparison, warranty, specs, objection, demo_control)
- Strict evidence-grounded bilingual LLM response generation
- Parallel allowlisted demo_action emission for Engine 3
- Safe same-language abstention when product KB lacks evidence
- Fast Neural TTS voice reply synthesis (edge-tts EN/HI Male/Female)
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.config import AUDIO_TMP_DIR, TEMP_AUDIO_MAX_AGE_SEC, get_logger
from src.database import VoxDemoRepository, db
from src.engines.demonstration import InteractiveDemoEngine, ValidatedDemoAction
from src.engines.intelligence import ProductIntelligenceEngine, RetrievalResult, RetrievedEvidence
from src.providers.gemini_providers import GeminiLLMProvider
from src.providers.tts_providers import EdgeTTSProvider

logger = get_logger("voxdemo.conversation")

HINGLISH_MARKERS = {
    "kya", "hai", "hain", "kaise", "kitna", "kitni", "kitne", "keemat", "kimat", "daam",
    "batao", "bataiye", "iska", "iske", "iski", "isme", "ismein", "mein", "kaunsa", "konsa",
    "kaunsi", "milega", "milta", "chalta", "chalti", "hota", "hoti", "nahi", "kaha", "kab",
    "kyu", "kyun", "samjhao", "dikhao", "khareed", "khareedna", "aapka", "humara", "hamare",
    "wala", "wali", "bijli", "thanda", "awaz", "aawaz", "paani", "pasina", "fark", "antar",
    "tulna", "kamra", "kamre", "khel", "khelne", "behtar", "accha", "acha", "ruko", "roko",
    "chahiye", "kitne", "kar", "sakta", "sakti", "aage", "badho",
}


def detect_language_and_style(text: str, hint: str = "auto") -> tuple[str, str]:
    """Detect response language ('en','hi','de','fr','es') and style per turn."""
    raw = (text or "").strip()
    style_map = {"en": "english", "hi": "hindi", "de": "german", "fr": "french", "es": "spanish"}
    if not raw:
        lang = hint if hint in style_map else "en"
        return lang, style_map[lang]

    # Explicit customer dropdown selection (when non-auto and not Devanagari override)
    dev_chars = len(re.findall(r"[\u0900-\u097f]", raw))
    latin_chars = len(re.findall(r"[a-zA-Z]", raw))
    if dev_chars >= 2:
        style = "hinglish" if latin_chars > dev_chars else "hindi"
        return "hi", style

    if hint in ("de", "fr", "es", "hi"):
        return hint, style_map[hint]

    # Romanized Hinglish marker check
    tokens = set(re.findall(r"[a-z]+", raw.lower()))
    marker_hits = len(tokens & HINGLISH_MARKERS)
    if marker_hits >= 2 or (marker_hits == 1 and any(w in tokens for w in ("hai", "kya", "kitna", "kitni", "batao", "iska", "isme", "ismein", "kaunsa", "konsa", "ruko"))):
        return "hi", "hinglish"

    # Quick DE / FR / ES keyword hints in auto mode
    if tokens & {"preis", "kosten", "garantie", "akku", "wie", "welche", "hat", "ist", "das", "die", "vergleich"}:
        return "de", "german"
    if tokens & {"prix", "garantie", "autonomie", "quel", "quelle", "est", "avec", "pour", "comparer"}:
        return "fr", "french"
    if tokens & {"precio", "garantía", "garantia", "batería", "bateria", "cuál", "cual", "tiene", "como", "comparar"}:
        return "es", "spanish"

    return "en", "english"


def detect_greeting(question: str) -> str | None:
    """Return a greeting category for pure/short greetings & small talk, else None."""
    raw = re.sub(r"[^\w\s\u0900-\u097f']", " ", (question or "").lower())
    cleaned = " ".join(raw.split())
    if not cleaned:
        return None
    words = cleaned.split()
    # Mixed questions like "good morning, what is the price?" should still go to RAG!
    has_product_q = bool(re.search(
        r"\b(price|cost|rate|warranty|spec|feature|compare|vs|hdmi|gaming|watt|ton|battery|camera|anc|cooling|inverter|wifi|install|discount|emi|stock|size|display|sound|audio|resolution|preis|garantie|prix|precio|garant)\b|कीमत|वारंटी|फीचर|तुलना|कितना|कैसा",
        cleaned,
    ))
    if has_product_q or len(words) > 7:
        return None

    if re.search(r"\b(good\s+morning|gm|morning|shubh\s+prabhat|guten\s+morgen|bonjour|buenos\s+d[ií]as)\b|सुप्रभात|गुड\s*मॉर्निंग", cleaned):
        return "good_morning"
    if re.search(r"\b(good\s+afternoon|afternoon|buenas\s+tardes|bon\s+apr[eè]s[\s-]?midi)\b|गुड\s*आफ्टरनून", cleaned):
        return "good_afternoon"
    if re.search(r"\b(good\s+evening|evening|shubh\s+sandhya|guten\s+abend|bonsoir|buenas\s+noches)\b|शुभ\s*संध्या|गुड\s*इवनिंग", cleaned):
        return "good_evening"
    if re.search(r"\b(how\s+are\s+you|how\s+r\s+u|kaise\s+ho|kaise\s+hain|kya\s+haal|wie\s+geht|ca\s+va|ça\s+va|c[oó]mo\s+est[aá]s)\b|कैसे\s*हो|कैसे\s*हैं|क्या\s*हाल", cleaned):
        return "how_are_you"
    if re.search(r"\b(thank\s+you|thanks|thanku|thx|dhanyawad|dhanyavaad|shukriya|danke|merci|gracias)\b|धन्यवाद|शुक्रिया|थैंक", cleaned):
        return "thanks"
    if re.search(r"\b(bye|goodbye|good\s+bye|see\s+you|alvida|tsch[uü]ss|au\s+revoir|adi[oó]s)\b|अलविदा|बाय", cleaned):
        return "goodbye"
    if re.search(r"\b(who\s+are\s+you|what\s+is\s+your\s+name|your\s+name|what\s+can\s+you\s+do|aap\s+kaun|tum\s+kaun|wer\s+bist\s+du|qui\s+es[\s-]?tu|qui[eé]n\s+eres)\b|आप\s*कौन", cleaned):
        return "identity"
    if re.search(r"\b(hi+|hello+|hey+|hlo+|namaste|namaskar|hallo|salut|hola)\b|नमस्ते|नमस्कार|हैलो|हेलो", cleaned):
        return "hello"
    return None


def _greeting_reply(kind: str, product_name: str, lang: str, style: str) -> str:
    """Warm multilingual greeting / small-talk response referencing the active product."""
    if lang == "de":
        return {
            "good_morning": f"Guten Morgen! Willkommen zu unserer Live-Demo von {product_name}. Wie kann ich Ihnen heute helfen?",
            "good_afternoon": f"Guten Tag! Schön, dass Sie da sind. Fragen Sie mich gerne alles zu {product_name}.",
            "good_evening": f"Guten Abend! Willkommen bei der Live-Demo von {product_name}. Was möchten Sie wissen?",
            "how_are_you": f"Mir geht es großartig, danke der Nachfrage! Ich bin bereit, Ihnen {product_name} vorzustellen. Haben Sie eine Frage?",
            "thanks": f"Sehr gerne! Wenn Sie noch Fragen zu {product_name} haben, sagen Sie einfach Bescheid.",
            "goodbye": f"Auf Wiedersehen und vielen Dank für Ihren Besuch bei der {product_name} Demo!",
            "identity": f"Ich bin Ihre KI-Produktberaterin für {product_name}. Fragen Sie mich gerne zu Funktionen, Preis, Vergleich oder Garantie.",
            "hello": f"Hallo! Willkommen zur Live-Demo von {product_name}. Wie kann ich Ihnen helfen?",
        }.get(kind, f"Hallo! Fragen Sie mich gerne etwas über {product_name}.")
    if lang == "fr":
        return {
            "good_morning": f"Bonjour ! Bienvenue dans la démonstration en direct de {product_name}. Comment puis-je vous aider ?",
            "good_afternoon": f"Bon après-midi ! Je suis ravie de vous présenter {product_name}. Posez-moi vos questions.",
            "good_evening": f"Bonsoir ! Bienvenue dans la démo de {product_name}. Que souhaitez-vous découvrir ?",
            "how_are_you": f"Je vais très bien, merci ! Je suis prête à vous faire découvrir {product_name}. Une question ?",
            "thanks": f"Avec plaisir ! N'hésitez pas si vous avez d'autres questions sur {product_name}.",
            "goodbye": f"Au revoir et merci d'avoir exploré {product_name} avec moi !",
            "identity": f"Je suis votre experte produit IA pour {product_name}. Je peux vous expliquer les fonctionnalités, le prix et la garantie.",
            "hello": f"Bonjour ! Bienvenue sur la démo de {product_name}. Que voulez-vous savoir ?",
        }.get(kind, f"Bonjour ! Posez-moi vos questions sur {product_name}.")
    if lang == "es":
        return {
            "good_morning": f"¡Buenos días! Bienvenido a la demostración en vivo de {product_name}. ¿Cómo puedo ayudarte hoy?",
            "good_afternoon": f"¡Buenas tardes! Qué gusto saludarte. Pregúntame lo que quieras sobre {product_name}.",
            "good_evening": f"¡Buenas noches! Bienvenido a la demo en vivo de {product_name}. ¿Qué te gustaría saber?",
            "how_are_you": f"¡Estoy muy bien, gracias por preguntar! Lista para mostrarte {product_name}. ¿Tienes alguna duda?",
            "thanks": f"¡Con mucho gusto! Avísame si tienes otra pregunta sobre {product_name}.",
            "goodbye": f"¡Hasta luego y gracias por conocer {product_name}!",
            "identity": f"Soy tu presentadora virtual de {product_name}. Puedo responder sobre características, precio, comparación y garantía.",
            "hello": f"¡Hola! Bienvenido a la demo de {product_name}. ¿En qué te ayudo?",
        }.get(kind, f"¡Hola! Pregúntame lo que quieras sobre {product_name}.")
    if lang == "hi":
        if style == "hinglish":
            return {
                "good_morning": f"Good morning! {product_name} ke live demo mein aapka swagat hai. Bataiye, main aapki kaise madad kar sakti hoon?",
                "good_afternoon": f"Good afternoon! {product_name} ke baare mein aap jo chahein pooch sakte hain.",
                "good_evening": f"Good evening! {product_name} ke live showroom demo mein swagat hai. Kya jaanna chahenge?",
                "how_are_you": f"Main bilkul theek hoon, shukriya! Aap kaise hain? {product_name} ke baare mein koi bhi sawal pooch sakte hain.",
                "thanks": f"Aapka bahut shukriya! {product_name} ke baare mein aur kuch jaanna ho to zaroor poochiye.",
                "goodbye": f"Alvida! {product_name} demo dekhne ke liye dhanyawad, aapka din shubh ho!",
                "identity": f"Main aapki AI product expert hoon aur aapko {product_name} ka live demo dikha rahi hoon. Price, features ya warranty kuch bhi poochiye!",
                "hello": f"Namaste! {product_name} ke live demo mein aapka swagat hai. Bataiye kya jaanna chahenge?",
            }.get(kind, f"Namaste! {product_name} ke baare mein kuch bhi poochiye.")
        return {
            "good_morning": f"सुप्रभात! {product_name} के लाइव डेमो में आपका स्वागत है। बताइए, मैं आपकी कैसे मदद कर सकती हूँ?",
            "good_afternoon": f"नमस्कार! {product_name} के लाइव डेमो में आपका स्वागत है। आप कोई भी सवाल पूछ सकते हैं।",
            "good_evening": f"शुभ संध्या! {product_name} के लाइव डेमो में स्वागत है। आप क्या जानना चाहेंगे?",
            "how_are_you": f"मैं बिल्कुल ठीक हूँ, धन्यवाद! आप कैसे हैं? मैं आपको {product_name} की पूरी जानकारी देने के लिए तैयार हूँ।",
            "thanks": f"आपका स्वागत है! यदि {product_name} के बारे में कोई और सवाल हो तो ज़रूर पूछिए।",
            "goodbye": f"धन्यवाद! {product_name} का लाइव डेमो देखने के लिए आपका बहुत-बहुत शुक्रिया।",
            "identity": f"मैं आपकी AI प्रोडक्ट विशेषज्ञ हूँ और {product_name} का लाइव डेमो दे रही हूँ। आप कीमत, फीचर्स या वारंटी पूछ सकते हैं।",
            "hello": f"नमस्ते! {product_name} के लाइव डेमो में आपका स्वागत है। बताइए मैं आपकी कैसे सहायता कर सकती हूँ?",
        }.get(kind, f"नमस्ते! {product_name} के बारे में कोई भी सवाल पूछिए।")

    return {
        "good_morning": f"Good morning! Welcome to the live demo of {product_name}. How can I help you today?",
        "good_afternoon": f"Good afternoon! Welcome to the {product_name} experience. Feel free to ask me anything about it.",
        "good_evening": f"Good evening! Welcome to the live demo of {product_name}. What would you like to explore?",
        "how_are_you": f"I'm doing great, thank you for asking! I'm right here to walk you through {product_name}. What would you like to know?",
        "thanks": f"You're very welcome! Let me know if you have any other questions about {product_name}.",
        "goodbye": f"Thank you for visiting the {product_name} live demo! Have a wonderful day.",
        "identity": f"I'm your AI product presenter here to demonstrate {product_name}. Ask me about features, pricing, specs, warranty, or comparisons!",
        "hello": f"Hello! Welcome to the live demo of {product_name}. What would you like to ask me?",
    }.get(kind, f"Hello! Welcome to the live demo of {product_name}. How can I help you?")


def detect_intent(question: str) -> str:
    if detect_greeting(question):
        return "greeting"
    q = (question or "").lower()
    if any(k in q for k in ("compare", "comparison", "difference", "vs", "tulna", "fark", "antar", "तुलना", "फर्क", "अंतर", "lite", "x7", "3-star")):
        return "comparison"
    if any(k in q for k in ("price", "cost", "rate", "mrp", "budget", "₹", "rupee", "expensive", "kitna", "keemat", "kimat", "daam", "कीमत", "दाम", "कितना")):
        return "pricing"
    if any(k in q for k in ("warranty", "guarantee", "service", "repair", "support", "return", "वारंटी", "गारंटी", "सर्विस")):
        return "warranty"
    if any(k in q for k in ("install", "delivery", "setup", "mount", "ship", "इंस्टॉलेशन", "डिलीवरी")):
        return "installation"
    if any(k in q for k in ("spec", "dimension", "weight", "size", "port", "hdmi", "watt", "साइज़", "पोर्ट")):
        return "specs"
    if any(k in q for k in ("pause", "stop", "resume", "continue", "ruko", "roko", "रुको", "आगे")):
        return "demo_control"
    return "feature_query"


def _cleanup_old_audio() -> None:
    now = time.time()
    try:
        for p in AUDIO_TMP_DIR.iterdir():
            if p.is_file() and (now - p.stat().st_mtime) > TEMP_AUDIO_MAX_AGE_SEC:
                p.unlink(missing_ok=True)
    except Exception:
        pass


@dataclass
class TurnResponse:
    conversation_id: int | None
    question: str
    answer: str
    detected_lang: str
    detected_style: str
    intent: str
    grounded: bool
    confidence: str
    demo_action: dict[str, str]
    follow_up_prompt: str
    sources: list[dict[str, Any]]
    mode: str
    rag_mode: str
    response_time_ms: int
    audio_url: str | None
    audio_engine: str | None
    voice_used: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "question": self.question,
            "answer": self.answer,
            "detected_lang": self.detected_lang,
            "detected_style": self.detected_style,
            "intent": self.intent,
            "grounded": self.grounded,
            "confidence": self.confidence,
            "demo_action": self.demo_action,
            "follow_up_prompt": self.follow_up_prompt,
            "sources": self.sources,
            "mode": self.mode,
            "rag_mode": self.rag_mode,
            "response_time_ms": self.response_time_ms,
            "audio_url": self.audio_url,
            "audio_engine": self.audio_engine,
            "voice_used": self.voice_used,
        }


def _format_evidence(chunks: list[RetrievedEvidence]) -> str:
    blocks = []
    for i, c in enumerate(chunks, start=1):
        blocks.append(
            f"[Evidence {i} | Source: {c.source} | Section: {c.section} | Page: {c.page_number} | Score: {c.score:.2f}]\n"
            f"{c.text}"
        )
    return "\n\n".join(blocks)


def _summarize_offline(top_chunk: RetrievedEvidence, product_name: str, lang: str, style: str, intent: str) -> str:
    lines = [
        re.sub(r"\*\*|\*|`|#", "", ln).strip("-• ").strip()
        for ln in top_chunk.text.splitlines()[1:]
        if ln.strip()
    ]
    picked = [ln for ln in lines[:3] if len(ln) > 4]
    fact_summary = " ".join(picked[:2]) if picked else top_chunk.text.replace("\n", " ")[:220]
    if lang == "hi":
        if style == "hinglish":
            return f"{product_name} ke baare mein ({top_chunk.section}): {fact_summary}"
        return f"{product_name} के {top_chunk.section} की जानकारी के अनुसार: {fact_summary}"
    return f"According to the {product_name} guide ({top_chunk.section}): {fact_summary}"


def _abstain_message(product_name: str, lang: str, style: str) -> str:
    if lang == "de":
        return (
            f"Zu dieser Frage liegen in den verifizierten Unterlagen für {product_name} keine Informationen vor. "
            "Um falsche Angaben zu Preisen oder Spezifikationen zu vermeiden, rate ich nicht."
        )
    if lang == "fr":
        return (
            f"Je n'ai pas trouvé d'information vérifiée à ce sujet dans le guide de {product_name}. "
            "Pour éviter d'inventer des prix ou caractéristiques, je préfère ne pas deviner."
        )
    if lang == "es":
        return (
            f"No encontré información verificada sobre eso en la guía de {product_name}. "
            "Para evitar inventar precios o especificaciones, prefiero no adivinar."
        )
    if lang == "hi":
        if style == "hinglish":
            return (
                f"Is sawal ke liye {product_name} ke verified Knowledge Base mein exact jaankari nahi mili. "
                "Galat price ya specs batane se bachne ke liye main andaza nahi laga raha hoon. "
                "Aap Admin Studio mein manual upload kar sakte hain ya kisi aur feature ke baare mein pooch sakte hain."
            )
        return (
            f"इस प्रश्न के लिए {product_name} के सत्यापित नॉलेज बेस में जानकारी उपलब्ध नहीं है। "
            "गलत कीमत या फीचर बताने से बचने के लिए मैं अनुमान नहीं लगाऊंगा। "
            "कृपया किसी अन्य फीचर के बारे में पूछें या Admin Studio में नया दस्तावेज़ जोड़ें।"
        )
    return (
        f"I could not find verified information about that in the {product_name} knowledge base. "
        "To avoid guessing prices or specifications, please ask about a documented feature or upload the relevant guide in Admin Studio."
    )


class LiveConversationEngine:
    """Engine 2: Handles per-turn multilingual voice/text Q&A synchronized with Engine 3."""

    def __init__(
        self,
        repo: VoxDemoRepository = db,
        api_key: str | None = None,
    ) -> None:
        self.repo = repo
        self.api_key = api_key
        self.intelligence = ProductIntelligenceEngine(repo=repo, api_key=api_key)
        self.demo_engine = InteractiveDemoEngine(repo=repo)
        self.llm = GeminiLLMProvider(api_key=api_key)
        self.tts = EdgeTTSProvider()

    def process_turn(
        self,
        product_key: str,
        question: str,
        session_id: str | None = None,
        language_hint: str = "auto",
        detected_style_hint: str | None = None,
        presenter_gender: str = "female",
        generate_audio: bool = True,
        voice_override: str | None = None,
    ) -> TurnResponse:
        t0 = time.time()
        product = self.repo.get_product(product_key)
        if not product:
            raise ValueError(f"Unknown product '{product_key}'.")

        product_name = product["name"]
        det_lang, det_style = detect_language_and_style(question, hint=language_hint)
        if detected_style_hint in ("hindi", "hinglish", "english", "german", "french", "spanish"):
            if not re.search(r"[\u0900-\u097f]", question):
                if language_hint not in ("de", "fr", "es", "hi", "en"):
                    det_style = detected_style_hint
                    style_to_lang = {"english": "en", "hindi": "hi", "hinglish": "hi", "german": "de", "french": "fr", "spanish": "es"}
                    det_lang = style_to_lang[detected_style_hint]

        # Warm conversational greetings / small talk (Good morning, Hello, Thanks, etc.)
        greeting_kind = detect_greeting(question)
        if greeting_kind:
            ans = _greeting_reply(greeting_kind, product_name, det_lang, det_style)
            return self._finalize_turn(
                t0=t0,
                session_id=session_id,
                product_key=product_key,
                question=question,
                answer=ans,
                det_lang=det_lang,
                det_style=det_style,
                intent="greeting",
                grounded=True,
                confidence="high",
                action=ValidatedDemoAction("none", "", ""),
                follow_up="",
                sources=[],
                mode="greeting",
                rag_mode="skipped",
                presenter_gender=presenter_gender,
                generate_audio=generate_audio,
                voice_override=voice_override,
            )

        intent = detect_intent(question)
        retrieval: RetrievalResult = self.intelligence.retrieve(product_key, question, top_k=4)
        scenes = self.demo_engine.get_scenes(product_key)
        stage_menu = ", ".join(f"{s['stage_key']} ({s['title_en']})" for s in scenes)

        # Direct voice control shortcuts (pause/resume) work immediately even without KB match
        if intent == "demo_control":
            action = self.demo_engine.infer_action_from_question(product_key, question, intent, det_lang)
            if action.action_type == "pause_demo":
                ans = "डेमो रोक दिया गया है। जब चाहें पूछें या जारी करें।" if det_lang == "hi" else "Demo paused. Ask me anything or click Resume whenever you are ready."
            else:
                ans = "डेमो फिर से जारी कर रहे हैं!" if det_lang == "hi" else "Resuming the live product demonstration!"
            return self._finalize_turn(
                t0=t0,
                session_id=session_id,
                product_key=product_key,
                question=question,
                answer=ans,
                det_lang=det_lang,
                det_style=det_style,
                intent=intent,
                grounded=True,
                confidence="high",
                action=action,
                follow_up="",
                sources=[],
                mode="direct_control",
                rag_mode=retrieval.mode,
                presenter_gender=presenter_gender,
                generate_audio=generate_audio,
                voice_override=voice_override,
            )

        # Strict Abstention Guardrail when KB lacks verified evidence
        if not retrieval.has_evidence:
            ans = _abstain_message(product_name, det_lang, det_style)
            action = ValidatedDemoAction("none", "", "")
            follow_up = (
                "आप कीमत, फीचर्स, वारंटी या मॉडल तुलना पूछ सकते हैं।"
                if det_lang == "hi"
                else "You can ask about price, key features, warranty, or model comparison."
            )
            serialized = [
                {
                    "source": r.source,
                    "section": r.section,
                    "page_number": r.page_number,
                    "score": r.score,
                    "excerpt": r.text[:220],
                }
                for r in retrieval.chunks[:2]
            ]
            return self._finalize_turn(
                t0=t0,
                session_id=session_id,
                product_key=product_key,
                question=question,
                answer=ans,
                det_lang=det_lang,
                det_style=det_style,
                intent=intent,
                grounded=False,
                confidence="low",
                action=action,
                follow_up=follow_up,
                sources=serialized,
                mode="strict_abstention",
                rag_mode=retrieval.mode,
                presenter_gender=presenter_gender,
                generate_audio=generate_audio,
                voice_override=voice_override,
            )

        # Build conversation memory from session
        history_text = ""
        if session_id:
            hist = self.repo.get_session_history(session_id, limit=6)
            if hist:
                history_text = "\n".join(f"{h['role'].upper()}: {h['text'][:200]}" for h in hist[-6:])

        evidence_block = _format_evidence(retrieval.chunks)
        serialized_sources = [
            {
                "source": r.source,
                "section": r.section,
                "page_number": r.page_number,
                "score": r.score,
                "excerpt": r.text[:240],
            }
            for r in retrieval.chunks
        ]

        lang_rules_map = {
            ("hi", "hindi"): "Respond naturally in conversational Hindi (Devanagari script), keeping technical terms (OLED, 144Hz, HDMI 2.1, VRR, ANC, Wi-Fi, 5-Star) clear.",
            ("hi", "hinglish"): "Respond naturally in friendly Hinglish (easy Romanized Hindi + English technical words, matching the customer's style).",
            ("de", "german"): "Respond naturally in clear, polite, concise spoken German (Deutsch), keeping product names and technical specs (OLED, 144Hz, HDMI 2.1, ANC) accurate.",
            ("fr", "french"): "Respond naturally in clear, polite, concise spoken French (Français), keeping product names and technical specs accurate.",
            ("es", "spanish"): "Respond naturally in clear, polite, concise spoken Spanish (Español), keeping product names and technical specs accurate.",
        }
        lang_rule = lang_rules_map.get(
            (det_lang, det_style),
            "Respond in clear, friendly, concise spoken English suitable for a live showroom presenter.",
        )

        system_prompt = (
            f"You are VoxDemo AI, a friendly live product demonstration specialist presenting '{product_name}'.\n"
            "STRICT RULES:\n"
            "1. Use ONLY facts inside <verified_evidence>. Never invent prices, discounts, stock, specs, or warranties.\n"
            f"2. {lang_rule}\n"
            "3. Keep spoken answer crisp and natural (2-3 sentences, max 55 words, no markdown symbols like ** or #).\n"
            "4. Choose the BEST allowlisted demo_action so the interactive screen highlights what the customer asked about!\n"
            f"   Valid demo_action.type values: none, go_to_stage, highlight_feature, show_specs, compare_models, pause_demo, resume_demo.\n"
            f"   Valid stage targets for '{product_name}': {stage_menu}\n"
            "   If the customer compares models, set type='compare_models', target='compare'.\n"
            "   If the customer asks about a feature (gaming, display, sound, cooling, eco, battery, ANC, ports, etc.), set type='highlight_feature' with the matching stage key.\n"
            "5. Output ONLY valid JSON matching the schema."
        )

        user_prompt = f"""<recent_conversation>
{history_text or 'None (first question)'}
</recent_conversation>

<verified_evidence>
{evidence_block}
</verified_evidence>

Customer question: {question}

Return JSON:
{{
  "answer": "Concise spoken reply in the exact required language",
  "language": "{det_lang}",
  "detected_style": "{det_style}",
  "intent": "{intent}",
  "confidence": "high|medium",
  "demo_action": {{
    "type": "highlight_feature|go_to_stage|show_specs|compare_models|pause_demo|resume_demo|none",
    "target": "valid stage key or compare or specs",
    "label": "Short 2-4 word HUD highlight label"
  }},
  "follow_up_prompt": "One short helpful follow-up question in the same language"
}}"""

        llm_data = self.llm.generate_json(system_prompt, user_prompt, temperature=0.2)
        if llm_data and llm_data.get("answer"):
            answer_text = re.sub(r"\*\*|\*|`|#", "", str(llm_data["answer"])).strip()
            follow_up = re.sub(r"\*\*|\*|`|#", "", str(llm_data.get("follow_up_prompt", ""))).strip()
            conf = str(llm_data.get("confidence", "high")).lower()
            if conf not in ("high", "medium", "low"):
                conf = "medium"
            action = self.demo_engine.validate_action(product_key, llm_data.get("demo_action"))
            if action.action_type == "none":
                action = self.demo_engine.infer_action_from_question(product_key, question, intent, det_lang)
            mode_label = f"gemini ({self.llm.active_model})"
        else:
            answer_text = _summarize_offline(retrieval.chunks[0], product_name, det_lang, det_style, intent)
            follow_up = (
                "Kya aap iska comparison ya warranty dekhna chahenge?"
                if det_lang == "hi" and det_style == "hinglish"
                else (
                    "क्या आप मॉडल तुलना या वारंटी देखना चाहेंगे?"
                    if det_lang == "hi"
                    else "Would you like to see the model comparison or warranty details?"
                )
            )
            conf = "medium"
            action = self.demo_engine.infer_action_from_question(product_key, question, intent, det_lang)
            mode_label = "offline_rag_fallback"

        return self._finalize_turn(
            t0=t0,
            session_id=session_id,
            product_key=product_key,
            question=question,
            answer=answer_text,
            det_lang=det_lang,
            det_style=det_style,
            intent=intent,
            grounded=True,
            confidence=conf,
            action=action,
            follow_up=follow_up,
            sources=serialized_sources,
            mode=mode_label,
            rag_mode=retrieval.mode,
            presenter_gender=presenter_gender,
            generate_audio=generate_audio,
            voice_override=voice_override,
        )

    def _finalize_turn(
        self,
        t0: float,
        session_id: str | None,
        product_key: str,
        question: str,
        answer: str,
        det_lang: str,
        det_style: str,
        intent: str,
        grounded: bool,
        confidence: str,
        action: ValidatedDemoAction,
        follow_up: str,
        sources: list[dict[str, Any]],
        mode: str,
        rag_mode: str,
        presenter_gender: str,
        generate_audio: bool,
        voice_override: str | None,
    ) -> TurnResponse:
        audio_url: str | None = None
        audio_filename: str | None = None
        audio_engine: str | None = None
        voice_used: str | None = None

        if generate_audio:
            _cleanup_old_audio()
            clip_id = f"vox_{int(time.time())}_{uuid.uuid4().hex[:6]}"
            res = self.tts.synthesize(
                text=answer,
                output_path=AUDIO_TMP_DIR / clip_id,
                language=det_lang,
                gender=presenter_gender,
                voice_override=voice_override,
            )
            if res.audio_path is not None:
                audio_filename = res.audio_path.name
                audio_url = f"/outputs/audio/{audio_filename}"
            audio_engine = res.engine
            voice_used = res.voice

        elapsed_ms = int((time.time() - t0) * 1000)
        action_dict = action.to_dict()

        conv_id = self.repo.log_conversation(
            product_key=product_key,
            question=question,
            answer=answer,
            detected_lang=det_lang,
            detected_style=det_style,
            intent=intent,
            grounded=grounded,
            confidence=confidence,
            demo_action=action_dict,
            sources=sources,
            response_time_ms=elapsed_ms,
            session_id=session_id,
            audio_filename=audio_filename,
        )
        if session_id:
            stage_update = action.target if action.action_type in ("go_to_stage", "highlight_feature") and action.target else None
            paused_update = True if action.action_type == "pause_demo" else (False if action.action_type == "resume_demo" else None)
            self.repo.touch_session(session_id, current_stage_key=stage_update, is_paused=paused_update)

        self.repo.log_event(
            "voice_turn" if generate_audio else "text_turn",
            product_key=product_key,
            session_id=session_id,
            payload={"lang": det_style, "intent": intent, "grounded": grounded, "action": action.action_type},
        )

        return TurnResponse(
            conversation_id=conv_id,
            question=question,
            answer=answer,
            detected_lang=det_lang,
            detected_style=det_style,
            intent=intent,
            grounded=grounded,
            confidence=confidence,
            demo_action=action_dict,
            follow_up_prompt=follow_up,
            sources=sources,
            mode=mode,
            rag_mode=rag_mode,
            response_time_ms=elapsed_ms,
            audio_url=audio_url,
            audio_engine=audio_engine,
            voice_used=voice_used,
        )
