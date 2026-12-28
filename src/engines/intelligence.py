"""Engine 1: Product Intelligence Engine (Knowledge Base + Cross-Lingual Hybrid RAG).

Responsibilities:
- Parse .pdf, .txt, .md, and direct pasted text
- Section-aware overlapping chunking with page/section metadata
- SHA-256 deduplication and document versioning
- Product-isolated storage (zero cross-product leakage)
- Multilingual tokenization (English + Hindi Devanagari)
- Okapi BM25 + Gemini Dense Embeddings hybrid retrieval + reranking
- Cross-lingual query expansion (Hindi/Hinglish -> English spec keywords)
- Calibrated evidence verification to support strict abstention
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from src.config import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    DEFAULT_TOP_K,
    GEMINI_EMBEDDING_MODEL,
    RAG_RELEVANCE_THRESHOLD,
    get_logger,
)
from src.database import VoxDemoRepository, db
from src.providers.gemini_providers import GeminiEmbeddingProvider

logger = get_logger("voxdemo.intelligence")

STOPWORDS = {
    "the", "a", "an", "and", "or", "is", "are", "was", "were", "be", "to",
    "of", "in", "for", "on", "with", "at", "by", "from", "as", "it", "this",
    "that", "can", "will", "your", "our", "we", "you", "their", "they", "what",
    "does", "do", "how", "have", "has", "ka", "ki", "ke", "mein", "me", "hai",
    "hain", "se", "ko", "par", "aur", "ye", "yeh", "wo", "is", "kya", "mein",
}

# Cross-lingual glossary mapping common Hindi & Hinglish product terms to English spec terms
CROSS_LINGUAL_HINTS: dict[str, str] = {
    # Hindi (Devanagari)
    "कीमत": "price cost ₹",
    "दाम": "price cost ₹",
    "रेट": "price cost",
    "कितना": "price cost how much",
    "कितने": "price battery hours capacity warranty",
    "गेमिंग": "gaming 144hz vrr allm hdmi latency fps",
    "गेम": "gaming 144hz vrr allm latency",
    "डिस्प्ले": "display oled screen brightness hdr picture panel",
    "स्क्रीन": "display screen panel oled size",
    "साउंड": "sound audio dolby atmos speakers watt subwoofer",
    "आवाज़": "sound audio noise db voice",
    "आवाज": "sound audio noise db voice",
    "बैटरी": "battery hours playback charging fast qi",
    "कैमरा": "camera telephoto zoom megapixels 48mp photo video",
    "फ़ोटो": "camera photo lens portrait zoom",
    "फोटो": "camera photo lens portrait zoom",
    "चार्जिंग": "charging fast usb qi battery",
    "चार्ज": "charging battery quick",
    "वारंटी": "warranty protection guarantee service",
    "गारंटी": "warranty protection",
    "बिजली": "energy electricity power star iseer eco watt",
    "कूलिंग": "cooling inverter ton heat capacity ambient",
    "ठंडा": "cooling chill inverter temperature",
    "फिल्टर": "filter filtration pm2.5 air quality dust",
    "तुलना": "comparison compare difference vs",
    "फर्क": "comparison difference vs",
    "अंतर": "comparison difference vs",
    "कनेक्ट": "connectivity hdmi usb wifi bluetooth ports",
    "पोर्ट": "ports hdmi usb earc lan",
    "पानी": "water sweat ip55 rating resistance",
    "पसीना": "sweat water ip55 gym",
    "नॉइज़": "noise anc cancellation db whisper",
    "कॉल": "call microphone mic voice",
    "रिमोट": "remote voice app control wifi",
    "इंस्टॉलेशन": "installation setup mount piping free",
    "सर्विस": "service maintenance wash warranty",
    "कक्ष": "room size sq ft",
    "कमरे": "room size sq ft capacity",
    "साइज़": "size inch room capacity fit",
    "साइज": "size inch room capacity fit",
    # Hinglish (Romanized Hindi)
    "keemat": "price cost",
    "kimat": "price cost",
    "daam": "price cost",
    "kitna": "price cost how much",
    "kitni": "price battery warranty capacity",
    "kitne": "hours ports years battery",
    "bijli": "energy electricity star eco watt iseer",
    "batti": "power electricity",
    "thanda": "cooling chill inverter capacity",
    "awaz": "sound audio noise db",
    "aawaz": "sound audio noise db",
    "fark": "comparison difference vs",
    "antar": "comparison difference vs",
    "tulna": "comparison vs difference",
    "kamra": "room size sq ft",
    "kamre": "room size sq ft",
    "paani": "water sweat ip55 resistance",
    "pasina": "sweat water ip55 gym",
    "khel": "gaming 144hz vrr allm latency",
    "khelne": "gaming 144hz vrr allm latency",
    "chalta": "battery hours playback run",
    "chalti": "battery hours playback run",
    "behtar": "comparison vs better",
    "accha": "feature best overview",
    "acha": "feature best overview",
    "khas": "feature overview highlights",
    "khaas": "feature overview highlights",
    "kaunsa": "feature which mode",
    "konsa": "feature which mode",
    "kaunsi": "feature which mode",
    "suvidha": "feature mode support",
    "batao": "overview explain feature",
    "bataiye": "overview explain feature",
    # German (DE)
    "preis": "price cost ₹",
    "kosten": "price cost",
    "batterie": "battery hours playback charging",
    "akku": "battery hours playback charging",
    "garantie": "warranty protection support",
    "spiele": "gaming 144hz vrr allm latency",
    "spiel": "gaming 144hz vrr allm latency",
    "kamera": "camera telephoto zoom 48mp photo",
    "ton": "sound audio dolby atmos speakers",
    "klang": "sound audio dolby atmos speakers",
    "vergleich": "comparison compare vs difference",
    "kühlung": "cooling inverter ton capacity",
    "strom": "energy electricity star eco",
    # French (FR)
    "prix": "price cost ₹",
    "coût": "price cost",
    "autonomie": "battery hours playback",
    "jeu": "gaming 144hz vrr allm latency",
    "jeux": "gaming 144hz vrr allm latency",
    "caméra": "camera telephoto zoom 48mp",
    "écran": "display screen oled hdr",
    "son": "sound audio dolby atmos",
    "comparer": "comparison compare vs difference",
    "climatisation": "cooling inverter ton capacity",
    # Spanish (ES)
    "precio": "price cost ₹",
    "costo": "price cost",
    "batería": "battery hours playback charging",
    "garantía": "warranty protection support",
    "juego": "gaming 144hz vrr allm latency",
    "juegos": "gaming 144hz vrr allm latency",
    "cámara": "camera telephoto zoom 48mp",
    "pantalla": "display screen oled hdr",
    "sonido": "sound audio dolby atmos",
    "comparar": "comparison compare vs difference",
    "enfriamiento": "cooling inverter ton capacity",
}


def tokenize_multilingual(text: str) -> list[str]:
    """Tokenize English alphanumeric words + Hindi Devanagari tokens."""
    words = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?|[\u0900-\u097f]+", (text or "").lower())
    return [w for w in words if w not in STOPWORDS and len(w) > 1]


def expand_cross_lingual_query(query: str) -> str:
    """Append English technical hints for Hindi/Hinglish terms so BM25 & embeddings match English manuals."""
    q_low = (query or "").lower()
    extras: list[str] = []
    for term, hint in CROSS_LINGUAL_HINTS.items():
        if term in q_low:
            extras.append(hint)
    if not extras:
        return query
    return f"{query} " + " ".join(extras)


@dataclass
class RetrievedEvidence:
    chunk_uid: str
    source: str
    section: str
    page_number: int
    text: str
    score: float
    bm25_score: float
    dense_score: float


@dataclass
class RetrievalResult:
    chunks: list[RetrievedEvidence]
    has_evidence: bool
    mode: str
    expanded_query: str
    top_score: float


def _parse_pdf_pages(file_bytes: bytes) -> list[tuple[int, str]]:
    from io import BytesIO
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(file_bytes))
    pages: list[tuple[int, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if txt:
            pages.append((idx, txt))
    return pages


def _split_sections(text: str, page_number: int = 1) -> list[tuple[str, int, str]]:
    """Split markdown/plain text into logical (section, page_number, content) blocks."""
    lines = text.splitlines()
    blocks: list[tuple[str, int, list[str]]] = []
    current_section = "Overview"
    buf: list[str] = []
    for ln in lines:
        m = re.match(r"^\s{0,2}#{1,4}\s+(.+)$", ln)
        if m:
            if buf:
                joined = "\n".join(buf).strip()
                if joined:
                    blocks.append((current_section, page_number, [joined]))
                buf = []
            current_section = m.group(1).strip()[:80]
        else:
            buf.append(ln)
    if buf:
        joined = "\n".join(buf).strip()
        if joined:
            blocks.append((current_section, page_number, [joined]))
    return [(sec, pg, "\n".join(parts)) for sec, pg, parts in blocks]


def chunk_document(
    source_name: str,
    product_key: str,
    pages: list[tuple[int, str]],
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[dict[str, Any]]:
    """Produce overlapping, section-aware chunks ready for SQLite + embeddings."""
    raw_chunks: list[dict[str, Any]] = []
    for page_num, page_text in pages:
        sections = _split_sections(page_text, page_num)
        for sec, pg, content in sections:
            if len(content) <= chunk_size:
                text_body = f"{sec}\n{content}".strip()
                uid = hashlib.sha1(f"{product_key}:{source_name}:{pg}:{sec}:{len(raw_chunks)}".encode()).hexdigest()[:16]
                raw_chunks.append({
                    "chunk_uid": uid,
                    "section": sec,
                    "page_number": pg,
                    "text": text_body,
                })
            else:
                start = 0
                part = 1
                while start < len(content):
                    end = min(len(content), start + chunk_size)
                    snippet = content[start:end].strip()
                    if snippet:
                        label = f"{sec} (Part {part})" if part > 1 else sec
                        uid = hashlib.sha1(f"{product_key}:{source_name}:{pg}:{label}:{start}".encode()).hexdigest()[:16]
                        raw_chunks.append({
                            "chunk_uid": uid,
                            "section": label,
                            "page_number": pg,
                            "text": f"{sec}\n{snippet}",
                        })
                    if end >= len(content):
                        break
                    start = max(0, end - overlap)
                    part += 1
    return raw_chunks


def _compute_bm25_scores(query_tokens: list[str], doc_tokens_list: list[list[str]]) -> list[float]:
    n_docs = len(doc_tokens_list)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs
    avgdl = sum(len(d) for d in doc_tokens_list) / max(1, n_docs)
    df: Counter[str] = Counter()
    for tokens in doc_tokens_list:
        for t in set(tokens):
            df[t] += 1

    k1 = 1.4
    b = 0.72
    scores: list[float] = []
    q_unique = list(dict.fromkeys(query_tokens))
    for tokens in doc_tokens_list:
        dl = len(tokens)
        tf = Counter(tokens)
        s = 0.0
        for t in q_unique:
            if t not in tf:
                continue
            f = tf[t]
            idf = math.log(1.0 + (n_docs - df[t] + 0.5) / (df[t] + 0.5))
            denom = f + k1 * (1.0 - b + b * dl / max(1.0, avgdl))
            s += idf * (f * (k1 + 1.0)) / max(1e-6, denom)
        scores.append(s)

    max_s = max(scores) if scores else 0.0
    if max_s > 0:
        return [round(s / max_s, 4) for s in scores]
    return [0.0] * n_docs


def _cosine(a: list[float], b: list[float]) -> float:
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(max(0.0, np.dot(va, vb) / (na * nb)))


class ProductIntelligenceEngine:
    """Engine 1: Product-isolated Knowledge Base ingestion & Hybrid RAG."""

    def __init__(self, repo: VoxDemoRepository = db, api_key: str | None = None) -> None:
        self.repo = repo
        self.embedder = GeminiEmbeddingProvider(api_key=api_key, model=GEMINI_EMBEDDING_MODEL)

    def ingest_bytes(
        self,
        product_key: str,
        filename: str,
        file_bytes: bytes,
        doc_type: str = "manual",
    ) -> dict[str, Any]:
        """Validate, deduplicate, chunk, embed, and store a document for one product."""
        digest = hashlib.sha256(file_bytes).hexdigest()
        existing = self.repo.find_document_by_hash(product_key, digest)
        if existing:
            return {"status": "duplicate", "document": existing, "message": "Identical document already indexed."}

        ext = Path(filename).suffix.lower()
        if ext == ".pdf":
            pages = _parse_pdf_pages(file_bytes)
        else:
            decoded = file_bytes.decode("utf-8", errors="ignore").strip()
            pages = [(1, decoded)] if decoded else []

        if not pages:
            raise ValueError("No readable text found in document.")

        chunks = chunk_document(filename, product_key, pages)
        if not chunks:
            raise ValueError("Document produced zero indexable chunks.")

        emb_model = ""
        vectors = self.embedder.embed_texts([c["text"] for c in chunks])
        if vectors:
            emb_model = self.embedder.model
            for ch, vec in zip(chunks, vectors):
                ch["embedding"] = vec
                ch["embedding_model"] = emb_model

        doc_id = self.repo.add_document_with_chunks(
            product_key=product_key,
            filename=filename,
            sha256_hash=digest,
            size_bytes=len(file_bytes),
            chunks=chunks,
            doc_type=doc_type,
        )
        return {
            "status": "indexed",
            "document_id": doc_id,
            "filename": filename,
            "chunk_count": len(chunks),
            "embedding_mode": f"dense ({emb_model})" if emb_model else "bm25_offline",
        }

    def ingest_text(self, product_key: str, title: str, text: str) -> dict[str, Any]:
        clean_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", title.strip()).strip("_") or "product_notes"
        if not clean_title.endswith(".md"):
            clean_title += ".md"
        return self.ingest_bytes(product_key, clean_title, text.encode("utf-8"), doc_type="pasted_text")

    def retrieve(self, product_key: str, query: str, top_k: int = DEFAULT_TOP_K) -> RetrievalResult:
        """Product-isolated cross-lingual Hybrid RAG (BM25 + Gemini Embeddings + metadata rerank)."""
        chunks = self.repo.get_chunks_for_product(product_key)
        if not chunks:
            return RetrievalResult([], False, "empty_kb", query, 0.0)

        expanded = expand_cross_lingual_query(query)
        q_tokens = tokenize_multilingual(expanded)
        doc_tokens = [tokenize_multilingual(c["text"]) for c in chunks]
        bm25_scores = _compute_bm25_scores(q_tokens, doc_tokens)

        # Backfill missing embeddings opportunistically only if online & small set
        dense_scores = [0.0] * len(chunks)
        using_dense = False
        if self.embedder.is_available:
            have_embeddings = any(c.get("embedding") for c in chunks)
            if not have_embeddings and len(chunks) <= 48:
                vecs = self.embedder.embed_texts([c["text"] for c in chunks])
                if vecs:
                    for ch, vec in zip(chunks, vecs):
                        ch["embedding"] = vec
                        self.repo.update_chunk_embedding(ch["id"], vec, self.embedder.model)
                    have_embeddings = True

            if have_embeddings:
                q_vecs = self.embedder.embed_texts([expanded])
                if q_vecs and q_vecs[0]:
                    qv = q_vecs[0]
                    for i, ch in enumerate(chunks):
                        if ch.get("embedding"):
                            dense_scores[i] = round(_cosine(qv, ch["embedding"]), 4)
                    using_dense = True

        # Hybrid score + subtle section-heading lexical boost
        q_set = set(q_tokens)
        ranked: list[RetrievedEvidence] = []
        for i, ch in enumerate(chunks):
            bm = bm25_scores[i]
            dn = dense_scores[i]
            sec_tokens = set(tokenize_multilingual(ch.get("section", "")))
            sec_boost = 0.08 if (q_set & sec_tokens) else 0.0
            if using_dense:
                hybrid = (0.55 * dn) + (0.45 * bm) + sec_boost
            else:
                hybrid = bm + sec_boost
            # Guard against zero-overlap pure noise
            raw_overlap = len(q_set & set(doc_tokens[i]))
            if not using_dense and raw_overlap == 0:
                hybrid = 0.0
            ranked.append(
                RetrievedEvidence(
                    chunk_uid=ch["chunk_uid"],
                    source=ch["source_name"],
                    section=ch["section"],
                    page_number=int(ch.get("page_number", 1)),
                    text=ch["text"],
                    score=round(min(1.0, hybrid), 4),
                    bm25_score=bm,
                    dense_score=dn,
                )
            )

        ranked.sort(key=lambda r: r.score, reverse=True)
        top_chunks = ranked[: max(1, top_k)]
        top = top_chunks[0] if top_chunks else None

        # Calibrated evidence check to trigger strict abstention on out-of-scope questions
        has_evidence = False
        if top:
            # Ensure actual term relevance for BM25 mode, or strong cosine similarity for dense mode
            if using_dense:
                has_evidence = top.score >= RAG_RELEVANCE_THRESHOLD and (
                    top.bm25_score >= 0.12 or top.dense_score >= 0.56
                )
            else:
                # In offline BM25 mode, prevent a single stray keyword (e.g., "airplane") from
                # falsely matching an unrelated multi-word query ("sell airplane tickets to Tokyo").
                generic = {
                    "price", "cost", "feature", "features", "what", "tell", "give",
                    "please", "product", "explain", "show", "about", "does", "with",
                    "mein", "liye", "kaunsa", "konsa", "kitna", "kitne", "kitni", "kya",
                    "hai", "hain", "batao", "iska", "iske", "iski", "isme", "ismein",
                }
                orig_meaningful = set(tokenize_multilingual(query)) - generic
                meaningful_q = q_set - generic
                top_tokens = set(tokenize_multilingual(top.text))
                matched_all = meaningful_q & top_tokens
                matched_orig = orig_meaningful & top_tokens
                if len(orig_meaningful) >= 3 and len(matched_orig) <= 1 and len(matched_all) <= 1:
                    has_evidence = False
                else:
                    has_evidence = bool(matched_all) and top.score >= RAG_RELEVANCE_THRESHOLD

        mode = f"hybrid (bm25 + {self.embedder.model})" if using_dense else "bm25_local"
        return RetrievalResult(
            chunks=top_chunks,
            has_evidence=has_evidence,
            mode=mode,
            expanded_query=expanded,
            top_score=top.score if top else 0.0,
        )
