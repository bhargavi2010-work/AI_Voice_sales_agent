"""Provider-abstracted SQLite repository for VoxDemo AI.

Clean relational schema covering all platform entities so PostgreSQL can
be swapped in later behind the same repository interface:
- categories, products, product_specs
- product_documents, knowledge_chunks
- demo_scenes, rendered_videos
- voice_sessions, conversations, conversation_sources
- analytics_events
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from src.config import DB_PATH


class VoxDemoRepository:
    """Thread-safe SQLite data access layer for VoxDemo AI."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=20.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self._lock, self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS categories (
                    key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    demo_module TEXT DEFAULT 'interactive_stage',
                    is_active INTEGER DEFAULT 1,
                    sort_order INTEGER DEFAULT 10
                );

                CREATE TABLE IF NOT EXISTS products (
                    key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    brand TEXT DEFAULT '',
                    model_number TEXT DEFAULT '',
                    category_key TEXT NOT NULL,
                    tagline TEXT DEFAULT '',
                    price_display TEXT DEFAULT '',
                    availability TEXT DEFAULT 'In Stock',
                    accent_color TEXT DEFAULT '#22D3EE',
                    visualizer_type TEXT DEFAULT 'generic',
                    image_url TEXT DEFAULT '',
                    showroom_bg_url TEXT DEFAULT '',
                    comparison_json TEXT DEFAULT '{}',
                    suggested_questions_json TEXT DEFAULT '[]',
                    is_starter INTEGER DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY (category_key) REFERENCES categories(key)
                );

                CREATE TABLE IF NOT EXISTS product_specs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_key TEXT NOT NULL,
                    group_name TEXT NOT NULL,
                    spec_label TEXT NOT NULL,
                    spec_value TEXT NOT NULL,
                    compare_value TEXT DEFAULT '',
                    sort_order INTEGER DEFAULT 0,
                    FOREIGN KEY (product_key) REFERENCES products(key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS product_documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_key TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    doc_type TEXT DEFAULT 'manual',
                    sha256_hash TEXT NOT NULL,
                    version INTEGER DEFAULT 1,
                    chunk_count INTEGER DEFAULT 0,
                    size_bytes INTEGER DEFAULT 0,
                    uploaded_at REAL NOT NULL,
                    FOREIGN KEY (product_key) REFERENCES products(key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS knowledge_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chunk_uid TEXT UNIQUE NOT NULL,
                    product_key TEXT NOT NULL,
                    document_id INTEGER NOT NULL,
                    source_name TEXT NOT NULL,
                    section TEXT DEFAULT 'General',
                    page_number INTEGER DEFAULT 1,
                    text TEXT NOT NULL,
                    embedding_json TEXT,
                    embedding_model TEXT DEFAULT '',
                    FOREIGN KEY (product_key) REFERENCES products(key) ON DELETE CASCADE,
                    FOREIGN KEY (document_id) REFERENCES product_documents(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS demo_scenes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_key TEXT NOT NULL,
                    stage_key TEXT NOT NULL,
                    stage_order INTEGER NOT NULL,
                    title_en TEXT NOT NULL,
                    title_hi TEXT NOT NULL,
                    badge TEXT DEFAULT '',
                    metric TEXT DEFAULT '',
                    narration_en TEXT NOT NULL,
                    narration_hi TEXT NOT NULL,
                    highlights_en_json TEXT DEFAULT '[]',
                    highlights_hi_json TEXT DEFAULT '[]',
                    visual_mode TEXT DEFAULT 'overview',
                    hotspot_target TEXT DEFAULT '',
                    image_url TEXT DEFAULT '',
                    UNIQUE(product_key, stage_key),
                    FOREIGN KEY (product_key) REFERENCES products(key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS rendered_videos (
                    job_id TEXT PRIMARY KEY,
                    product_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    language TEXT DEFAULT 'en',
                    voice TEXT DEFAULT '',
                    status TEXT DEFAULT 'queued',
                    progress INTEGER DEFAULT 0,
                    stage_message TEXT DEFAULT 'Queued',
                    filename TEXT,
                    error_message TEXT,
                    created_at REAL NOT NULL,
                    completed_at REAL,
                    FOREIGN KEY (product_key) REFERENCES products(key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS voice_sessions (
                    session_id TEXT PRIMARY KEY,
                    product_key TEXT NOT NULL,
                    preferred_lang TEXT DEFAULT 'auto',
                    presenter_gender TEXT DEFAULT 'female',
                    current_stage_key TEXT DEFAULT 'intro',
                    is_paused INTEGER DEFAULT 0,
                    started_at REAL NOT NULL,
                    last_active_at REAL NOT NULL,
                    FOREIGN KEY (product_key) REFERENCES products(key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    product_key TEXT NOT NULL,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    detected_lang TEXT DEFAULT 'en',
                    detected_style TEXT DEFAULT 'english',
                    intent TEXT DEFAULT 'general',
                    grounded INTEGER DEFAULT 1,
                    confidence TEXT DEFAULT 'high',
                    demo_action_json TEXT DEFAULT '{}',
                    response_time_ms INTEGER DEFAULT 0,
                    audio_filename TEXT,
                    feedback INTEGER DEFAULT 0,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (product_key) REFERENCES products(key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS conversation_sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL,
                    source_name TEXT NOT NULL,
                    section TEXT DEFAULT '',
                    page_number INTEGER DEFAULT 1,
                    score REAL DEFAULT 0.0,
                    excerpt TEXT DEFAULT '',
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS analytics_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    product_key TEXT,
                    session_id TEXT,
                    payload_json TEXT DEFAULT '{}',
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS product_views (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_key TEXT NOT NULL,
                    session_id TEXT,
                    language TEXT DEFAULT 'auto',
                    source TEXT DEFAULT 'kiosk',
                    created_at REAL NOT NULL,
                    FOREIGN KEY (product_key) REFERENCES products(key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_product ON knowledge_chunks(product_key);
                CREATE INDEX IF NOT EXISTS idx_docs_product ON product_documents(product_key);
                CREATE INDEX IF NOT EXISTS idx_conv_product ON conversations(product_key);
                CREATE INDEX IF NOT EXISTS idx_conv_session ON conversations(session_id);
                CREATE INDEX IF NOT EXISTS idx_conv_created ON conversations(created_at);
                CREATE INDEX IF NOT EXISTS idx_views_created ON product_views(created_at);
                CREATE INDEX IF NOT EXISTS idx_sessions_started ON voice_sessions(started_at);
                CREATE INDEX IF NOT EXISTS idx_events_type ON analytics_events(event_type);
                """
            )
            # Safe schema migrations for existing SQLite files
            for tbl, col_def in (
                ("products", "image_url TEXT DEFAULT ''"),
                ("products", "showroom_bg_url TEXT DEFAULT ''"),
                ("demo_scenes", "image_url TEXT DEFAULT ''"),
            ):
                cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                col_name = col_def.split()[0]
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col_def}")

    # ------------------------------------------------------------------
    # Categories
    # ------------------------------------------------------------------
    def upsert_category(
        self,
        key: str,
        name: str,
        description: str = "",
        demo_module: str = "interactive_stage",
        is_active: bool = True,
        sort_order: int = 10,
    ) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO categories (key, name, description, demo_module, is_active, sort_order)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description,
                    demo_module = excluded.demo_module,
                    is_active = excluded.is_active,
                    sort_order = excluded.sort_order
                """,
                (key, name, description, demo_module, 1 if is_active else 0, sort_order),
            )

    def list_categories(self) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM categories ORDER BY sort_order ASC, name ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Products & Specs
    # ------------------------------------------------------------------
    def upsert_product(self, data: dict[str, Any]) -> None:
        now = time.time()
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO products (
                    key, name, brand, model_number, category_key, tagline,
                    price_display, availability, accent_color, visualizer_type, image_url, showroom_bg_url,
                    comparison_json, suggested_questions_json, is_starter, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    name = excluded.name,
                    brand = excluded.brand,
                    model_number = excluded.model_number,
                    category_key = excluded.category_key,
                    tagline = excluded.tagline,
                    price_display = excluded.price_display,
                    availability = excluded.availability,
                    accent_color = excluded.accent_color,
                    visualizer_type = excluded.visualizer_type,
                    image_url = CASE WHEN excluded.image_url != '' THEN excluded.image_url ELSE products.image_url END,
                    showroom_bg_url = CASE WHEN excluded.showroom_bg_url != '' THEN excluded.showroom_bg_url ELSE products.showroom_bg_url END,
                    comparison_json = excluded.comparison_json,
                    suggested_questions_json = excluded.suggested_questions_json,
                    updated_at = excluded.updated_at
                """,
                (
                    data["key"],
                    data["name"],
                    data.get("brand", ""),
                    data.get("model_number", ""),
                    data.get("category_key", "custom"),
                    data.get("tagline", ""),
                    data.get("price_display", ""),
                    data.get("availability", "In Stock"),
                    data.get("accent_color", "#22D3EE"),
                    data.get("visualizer_type", "generic"),
                    data.get("image_url", ""),
                    data.get("showroom_bg_url", ""),
                    json.dumps(data.get("comparison", {}), ensure_ascii=False),
                    json.dumps(data.get("suggested_questions", []), ensure_ascii=False),
                    1 if data.get("is_starter", False) else 0,
                    now,
                    now,
                ),
            )

    def update_product_image(self, product_key: str, image_url: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "UPDATE products SET image_url = ?, updated_at = ? WHERE key = ?",
                (image_url, time.time(), product_key),
            )

    def update_product_background(self, product_key: str, showroom_bg_url: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "UPDATE products SET showroom_bg_url = ?, updated_at = ? WHERE key = ?",
                (showroom_bg_url, time.time(), product_key),
            )

    def update_scene_image(self, product_key: str, stage_key: str, image_url: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "UPDATE demo_scenes SET image_url = ? WHERE product_key = ? AND stage_key = ?",
                (image_url, product_key, stage_key),
            )

    def _hydrate_product(self, row: sqlite3.Row, conn: sqlite3.Connection) -> dict[str, Any]:
        item = dict(row)
        item["comparison"] = json.loads(item.pop("comparison_json") or "{}")
        item["suggested_questions"] = json.loads(item.pop("suggested_questions_json") or "[]")
        item["is_starter"] = bool(item.get("is_starter"))
        doc_count = conn.execute(
            "SELECT COUNT(*) FROM product_documents WHERE product_key = ?", (item["key"],)
        ).fetchone()[0]
        chunk_count = conn.execute(
            "SELECT COUNT(*) FROM knowledge_chunks WHERE product_key = ?", (item["key"],)
        ).fetchone()[0]
        scene_count = conn.execute(
            "SELECT COUNT(*) FROM demo_scenes WHERE product_key = ?", (item["key"],)
        ).fetchone()[0]
        video_row = conn.execute(
            "SELECT job_id, filename, language, completed_at FROM rendered_videos WHERE product_key = ? AND status = 'completed' ORDER BY completed_at DESC LIMIT 1",
            (item["key"],),
        ).fetchone()
        item["doc_count"] = doc_count
        item["chunk_count"] = chunk_count
        item["scene_count"] = scene_count
        item["latest_video"] = dict(video_row) if video_row else None
        return item

    def list_products(self, category_key: str | None = None) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            if category_key and category_key != "all":
                rows = conn.execute(
                    """
                    SELECT p.*, c.name AS category_name, c.demo_module
                    FROM products p JOIN categories c ON p.category_key = c.key
                    WHERE p.category_key = ?
                    ORDER BY p.is_starter DESC, p.created_at ASC
                    """,
                    (category_key,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT p.*, c.name AS category_name, c.demo_module
                    FROM products p JOIN categories c ON p.category_key = c.key
                    ORDER BY p.is_starter DESC, p.created_at ASC
                    """
                ).fetchall()
            return [self._hydrate_product(r, conn) for r in rows]

    def get_product(self, product_key: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            row = conn.execute(
                """
                SELECT p.*, c.name AS category_name, c.demo_module
                FROM products p JOIN categories c ON p.category_key = c.key
                WHERE p.key = ?
                """,
                (product_key,),
            ).fetchone()
            if not row:
                return None
            prod = self._hydrate_product(row, conn)
            prod["specs"] = [
                dict(s)
                for s in conn.execute(
                    "SELECT * FROM product_specs WHERE product_key = ? ORDER BY sort_order ASC, id ASC",
                    (product_key,),
                ).fetchall()
            ]
            prod["scenes"] = self._list_scenes_conn(conn, product_key)
            return prod

    def delete_product(self, product_key: str) -> bool:
        with self._lock, self._conn() as conn:
            cur = conn.execute("DELETE FROM products WHERE key = ?", (product_key,))
            return cur.rowcount > 0

    def replace_specs(self, product_key: str, specs: list[dict[str, Any]]) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM product_specs WHERE product_key = ?", (product_key,))
            for idx, sp in enumerate(specs):
                conn.execute(
                    """
                    INSERT INTO product_specs (product_key, group_name, spec_label, spec_value, compare_value, sort_order)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        product_key,
                        sp.get("group_name", "General"),
                        sp.get("spec_label", ""),
                        sp.get("spec_value", ""),
                        sp.get("compare_value", ""),
                        idx,
                    ),
                )

    def get_specs(self, product_key: str) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM product_specs WHERE product_key = ? ORDER BY sort_order ASC, id ASC",
                (product_key,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Knowledge Documents & Chunks
    # ------------------------------------------------------------------
    def find_document_by_hash(self, product_key: str, sha256_hash: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM product_documents WHERE product_key = ? AND sha256_hash = ? LIMIT 1",
                (product_key, sha256_hash),
            ).fetchone()
            return dict(row) if row else None

    def get_next_doc_version(self, product_key: str, filename: str) -> int:
        with self._lock, self._conn() as conn:
            row = conn.execute(
                "SELECT MAX(version) FROM product_documents WHERE product_key = ? AND filename = ?",
                (product_key, filename),
            ).fetchone()
            return int(row[0] or 0) + 1

    def add_document_with_chunks(
        self,
        product_key: str,
        filename: str,
        sha256_hash: str,
        size_bytes: int,
        chunks: list[dict[str, Any]],
        doc_type: str = "manual",
    ) -> int:
        version = self.get_next_doc_version(product_key, filename)
        now = time.time()
        with self._lock, self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO product_documents (product_key, filename, doc_type, sha256_hash, version, chunk_count, size_bytes, uploaded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (product_key, filename, doc_type, sha256_hash, version, len(chunks), size_bytes, now),
            )
            doc_id = int(cur.lastrowid)
            for ch in chunks:
                emb = ch.get("embedding")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO knowledge_chunks (
                        chunk_uid, product_key, document_id, source_name, section,
                        page_number, text, embedding_json, embedding_model
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ch["chunk_uid"],
                        product_key,
                        doc_id,
                        filename,
                        ch.get("section", "General"),
                        int(ch.get("page_number", 1)),
                        ch["text"],
                        json.dumps(emb) if emb is not None else None,
                        ch.get("embedding_model", ""),
                    ),
                )
            return doc_id

    def list_documents(self, product_key: str) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM product_documents WHERE product_key = ? ORDER BY uploaded_at DESC",
                (product_key,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_document(self, product_key: str, doc_id: int) -> bool:
        with self._lock, self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM product_documents WHERE id = ? AND product_key = ?",
                (doc_id, product_key),
            )
            return cur.rowcount > 0

    def get_chunks_for_product(self, product_key: str) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM knowledge_chunks WHERE product_key = ? ORDER BY id ASC",
                (product_key,),
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["embedding"] = json.loads(d.pop("embedding_json")) if d.get("embedding_json") else None
                result.append(d)
            return result

    def update_chunk_embedding(self, chunk_id: int, embedding: list[float], model_name: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "UPDATE knowledge_chunks SET embedding_json = ?, embedding_model = ? WHERE id = ?",
                (json.dumps(embedding), model_name, chunk_id),
            )

    # ------------------------------------------------------------------
    # Demo Scenes
    # ------------------------------------------------------------------
    def _list_scenes_conn(self, conn: sqlite3.Connection, product_key: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            "SELECT * FROM demo_scenes WHERE product_key = ? ORDER BY stage_order ASC",
            (product_key,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["highlights_en"] = json.loads(d.pop("highlights_en_json") or "[]")
            d["highlights_hi"] = json.loads(d.pop("highlights_hi_json") or "[]")
            out.append(d)
        return out

    def list_scenes(self, product_key: str) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            return self._list_scenes_conn(conn, product_key)

    def replace_scenes(self, product_key: str, scenes: list[dict[str, Any]]) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM demo_scenes WHERE product_key = ?", (product_key,))
            for idx, sc in enumerate(scenes):
                conn.execute(
                    """
                    INSERT INTO demo_scenes (
                        product_key, stage_key, stage_order, title_en, title_hi,
                        badge, metric, narration_en, narration_hi,
                        highlights_en_json, highlights_hi_json, visual_mode, hotspot_target, image_url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        product_key,
                        sc["stage_key"],
                        idx,
                        sc.get("title_en", sc["stage_key"].replace("_", " ").title()),
                        sc.get("title_hi", sc.get("title_en", sc["stage_key"])),
                        sc.get("badge", "FEATURE"),
                        sc.get("metric", ""),
                        sc.get("narration_en", ""),
                        sc.get("narration_hi", sc.get("narration_en", "")),
                        json.dumps(sc.get("highlights_en", []), ensure_ascii=False),
                        json.dumps(sc.get("highlights_hi", sc.get("highlights_en", [])), ensure_ascii=False),
                        sc.get("visual_mode", sc["stage_key"]),
                        sc.get("hotspot_target", sc["stage_key"]),
                        sc.get("image_url", ""),
                    ),
                )

    # ------------------------------------------------------------------
    # Render Jobs & Videos
    # ------------------------------------------------------------------
    def create_render_job(self, job_id: str, product_key: str, title: str, language: str, voice: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO rendered_videos (job_id, product_key, title, language, voice, status, progress, stage_message, created_at)
                VALUES (?, ?, ?, ?, ?, 'queued', 5, 'Queued for rendering...', ?)
                """,
                (job_id, product_key, title, language, voice, time.time()),
            )

    def update_render_job(
        self,
        job_id: str,
        status: str | None = None,
        progress: int | None = None,
        stage_message: str | None = None,
        filename: str | None = None,
        error_message: str | None = None,
    ) -> None:
        fields: list[str] = []
        values: list[Any] = []
        if status is not None:
            fields.append("status = ?")
            values.append(status)
            if status in ("completed", "failed"):
                fields.append("completed_at = ?")
                values.append(time.time())
        if progress is not None:
            fields.append("progress = ?")
            values.append(progress)
        if stage_message is not None:
            fields.append("stage_message = ?")
            values.append(stage_message)
        if filename is not None:
            fields.append("filename = ?")
            values.append(filename)
        if error_message is not None:
            fields.append("error_message = ?")
            values.append(error_message)
        if not fields:
            return
        values.append(job_id)
        with self._lock, self._conn() as conn:
            conn.execute(f"UPDATE rendered_videos SET {', '.join(fields)} WHERE job_id = ?", values)

    def get_render_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            row = conn.execute("SELECT * FROM rendered_videos WHERE job_id = ?", (job_id,)).fetchone()
            return dict(row) if row else None

    def list_videos(self, product_key: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            if product_key and product_key != "all":
                rows = conn.execute(
                    "SELECT * FROM rendered_videos WHERE product_key = ? ORDER BY created_at DESC LIMIT ?",
                    (product_key, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT v.*, p.name AS product_name FROM rendered_videos v LEFT JOIN products p ON v.product_key = p.key ORDER BY v.created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Voice Sessions & Conversations
    # ------------------------------------------------------------------
    def create_session(
        self,
        product_key: str,
        preferred_lang: str = "auto",
        presenter_gender: str = "female",
    ) -> dict[str, Any]:
        session_id = uuid.uuid4().hex[:16]
        now = time.time()
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO voice_sessions (session_id, product_key, preferred_lang, presenter_gender, current_stage_key, is_paused, started_at, last_active_at)
                VALUES (?, ?, ?, ?, 'intro', 0, ?, ?)
                """,
                (session_id, product_key, preferred_lang, presenter_gender, now, now),
            )
            row = conn.execute("SELECT * FROM voice_sessions WHERE session_id = ?", (session_id,)).fetchone()
            return dict(row)

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            row = conn.execute("SELECT * FROM voice_sessions WHERE session_id = ?", (session_id,)).fetchone()
            return dict(row) if row else None

    def touch_session(
        self,
        session_id: str,
        current_stage_key: str | None = None,
        is_paused: bool | None = None,
        preferred_lang: str | None = None,
    ) -> None:
        fields = ["last_active_at = ?"]
        values: list[Any] = [time.time()]
        if current_stage_key is not None:
            fields.append("current_stage_key = ?")
            values.append(current_stage_key)
        if is_paused is not None:
            fields.append("is_paused = ?")
            values.append(1 if is_paused else 0)
        if preferred_lang is not None:
            fields.append("preferred_lang = ?")
            values.append(preferred_lang)
        values.append(session_id)
        with self._lock, self._conn() as conn:
            conn.execute(f"UPDATE voice_sessions SET {', '.join(fields)} WHERE session_id = ?", values)

    def log_conversation(
        self,
        product_key: str,
        question: str,
        answer: str,
        detected_lang: str,
        detected_style: str,
        intent: str,
        grounded: bool,
        confidence: str,
        demo_action: dict[str, Any],
        sources: list[dict[str, Any]],
        response_time_ms: int,
        session_id: str | None = None,
        audio_filename: str | None = None,
    ) -> int:
        now = time.time()
        with self._lock, self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO conversations (
                    session_id, product_key, question, answer, detected_lang, detected_style,
                    intent, grounded, confidence, demo_action_json, response_time_ms,
                    audio_filename, feedback, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    session_id,
                    product_key,
                    question,
                    answer,
                    detected_lang,
                    detected_style,
                    intent,
                    1 if grounded else 0,
                    confidence,
                    json.dumps(demo_action, ensure_ascii=False),
                    int(response_time_ms),
                    audio_filename,
                    now,
                ),
            )
            conv_id = int(cur.lastrowid)
            for s in sources:
                conn.execute(
                    """
                    INSERT INTO conversation_sources (conversation_id, source_name, section, page_number, score, excerpt)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        conv_id,
                        s.get("source", ""),
                        s.get("section", ""),
                        int(s.get("page_number", 1)),
                        float(s.get("score", 0.0)),
                        s.get("excerpt", "")[:320],
                    ),
                )
            return conv_id

    def set_conversation_feedback(self, conversation_id: int, feedback: int) -> bool:
        val = 1 if feedback > 0 else (-1 if feedback < 0 else 0)
        with self._lock, self._conn() as conn:
            cur = conn.execute("UPDATE conversations SET feedback = ? WHERE id = ?", (val, conversation_id))
            return cur.rowcount > 0

    def get_session_history(self, session_id: str, limit: int = 8) -> list[dict[str, str]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT question, answer, detected_lang FROM conversations WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
            history: list[dict[str, str]] = []
            for r in reversed(rows):
                history.append({"role": "user", "text": r["question"]})
                history.append({"role": "assistant", "text": r["answer"]})
            return history

    def list_conversations(self, product_key: str | None = None, limit: int = 60) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            if product_key and product_key != "all":
                rows = conn.execute(
                    """
                    SELECT c.*, p.name AS product_name
                    FROM conversations c LEFT JOIN products p ON c.product_key = p.key
                    WHERE c.product_key = ?
                    ORDER BY c.created_at DESC LIMIT ?
                    """,
                    (product_key, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT c.*, p.name AS product_name
                    FROM conversations c LEFT JOIN products p ON c.product_key = p.key
                    ORDER BY c.created_at DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["demo_action"] = json.loads(d.pop("demo_action_json") or "{}")
                d["grounded"] = bool(d["grounded"])
                d["sources"] = [
                    dict(s)
                    for s in conn.execute(
                        "SELECT source_name AS source, section, page_number, score, excerpt FROM conversation_sources WHERE conversation_id = ?",
                        (d["id"],),
                    ).fetchall()
                ]
                out.append(d)
            return out

    # ------------------------------------------------------------------
    # Analytics & Events
    # ------------------------------------------------------------------
    def log_event(
        self,
        event_type: str,
        product_key: str | None = None,
        session_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT INTO analytics_events (event_type, product_key, session_id, payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (event_type, product_key, session_id, json.dumps(payload or {}, ensure_ascii=False), time.time()),
            )

    def get_analytics_overview(self) -> dict[str, Any]:
        with self._lock, self._conn() as conn:
            total_products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
            total_docs = conn.execute("SELECT COUNT(*) FROM product_documents").fetchone()[0]
            total_chunks = conn.execute("SELECT COUNT(*) FROM knowledge_chunks").fetchone()[0]
            total_sessions = conn.execute("SELECT COUNT(*) FROM voice_sessions").fetchone()[0]
            total_questions = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            unanswered = conn.execute("SELECT COUNT(*) FROM conversations WHERE grounded = 0").fetchone()[0]
            videos_completed = conn.execute(
                "SELECT COUNT(*) FROM rendered_videos WHERE status = 'completed'"
            ).fetchone()[0]
            avg_latency = conn.execute(
                "SELECT COALESCE(AVG(response_time_ms), 0) FROM conversations"
            ).fetchone()[0]
            lang_rows = conn.execute(
                "SELECT detected_style, COUNT(*) AS cnt FROM conversations GROUP BY detected_style"
            ).fetchall()
            lang_breakdown = {r["detected_style"]: r["cnt"] for r in lang_rows}

            intent_rows = conn.execute(
                "SELECT intent, COUNT(*) AS cnt FROM conversations GROUP BY intent ORDER BY cnt DESC LIMIT 6"
            ).fetchall()
            top_intents = [{"intent": r["intent"], "count": r["cnt"]} for r in intent_rows]

            top_products_rows = conn.execute(
                """
                SELECT p.name, p.key, COUNT(c.id) AS questions
                FROM products p LEFT JOIN conversations c ON p.key = c.product_key
                GROUP BY p.key ORDER BY questions DESC LIMIT 5
                """
            ).fetchall()
            top_products = [dict(r) for r in top_products_rows]

            unanswered_rows = conn.execute(
                "SELECT c.question, c.detected_lang, p.name AS product_name, c.created_at FROM conversations c LEFT JOIN products p ON c.product_key = p.key WHERE c.grounded = 0 ORDER BY c.created_at DESC LIMIT 8"
            ).fetchall()
            unanswered_list = [dict(r) for r in unanswered_rows]

            fb_pos = conn.execute("SELECT COUNT(*) FROM conversations WHERE feedback = 1").fetchone()[0]
            fb_neg = conn.execute("SELECT COUNT(*) FROM conversations WHERE feedback = -1").fetchone()[0]

            return {
                "total_products": total_products,
                "total_documents": total_docs,
                "total_chunks": total_chunks,
                "total_sessions": total_sessions,
                "total_questions": total_questions,
                "grounded_questions": max(0, total_questions - unanswered),
                "unanswered_questions": unanswered,
                "videos_completed": videos_completed,
                "avg_latency_ms": int(round(avg_latency)),
                "language_breakdown": lang_breakdown,
                "top_intents": top_intents,
                "top_products": top_products,
                "recent_unanswered": unanswered_list,
                "feedback": {"positive": fb_pos, "negative": fb_neg},
            }

    # ------------------------------------------------------------------
    # Product View Tracking, Settings & Time-Range Analytics (Daily/Monthly/Yearly)
    # ------------------------------------------------------------------
    def log_product_view(
        self,
        product_key: str,
        session_id: str | None = None,
        language: str = "auto",
        source: str = "kiosk",
    ) -> int:
        with self._lock, self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO product_views (product_key, session_id, language, source, created_at) VALUES (?, ?, ?, ?, ?)",
                (product_key, session_id, language, source, time.time()),
            )
            return int(cur.lastrowid)

    def _period_start_ts(self, period: str) -> float:
        import datetime

        now = datetime.datetime.now()
        p = (period or "all").lower()
        if p == "daily":
            return datetime.datetime(now.year, now.month, now.day).timestamp()
        if p == "monthly":
            return datetime.datetime(now.year, now.month, 1).timestamp()
        if p == "yearly":
            return datetime.datetime(now.year, 1, 1).timestamp()
        return 0.0

    def get_analytics_by_period(self, period: str = "daily") -> dict[str, Any]:
        import datetime

        p = (period or "all").lower()
        if p not in ("daily", "monthly", "yearly", "all"):
            p = "all"
        start_ts = self._period_start_ts(p)
        now_dt = datetime.datetime.now()

        with self._lock, self._conn() as conn:
            total_products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
            total_docs = conn.execute("SELECT COUNT(*) FROM product_documents").fetchone()[0]
            total_chunks = conn.execute("SELECT COUNT(*) FROM knowledge_chunks").fetchone()[0]
            last_doc_ts = conn.execute("SELECT COALESCE(MAX(uploaded_at), 0) FROM product_documents").fetchone()[0]

            total_views = conn.execute(
                "SELECT COUNT(*) FROM product_views WHERE created_at >= ?", (start_ts,)
            ).fetchone()[0]
            total_sessions = conn.execute(
                "SELECT COUNT(*) FROM voice_sessions WHERE started_at >= ?", (start_ts,)
            ).fetchone()[0]
            total_questions = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE created_at >= ?", (start_ts,)
            ).fetchone()[0]
            unanswered = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE grounded = 0 AND created_at >= ?", (start_ts,)
            ).fetchone()[0]
            avg_latency = conn.execute(
                "SELECT COALESCE(AVG(response_time_ms), 0) FROM conversations WHERE created_at >= ?", (start_ts,)
            ).fetchone()[0]
            fb_pos = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE feedback = 1 AND created_at >= ?", (start_ts,)
            ).fetchone()[0]
            fb_neg = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE feedback = -1 AND created_at >= ?", (start_ts,)
            ).fetchone()[0]
            fb_total = fb_pos + fb_neg
            rating_out_of_5 = round(3.0 + (fb_pos / fb_total) * 2.0, 1) if fb_total > 0 else 4.8

            # Language breakdown
            lang_rows = conn.execute(
                "SELECT detected_style, COUNT(*) AS cnt FROM conversations WHERE created_at >= ? GROUP BY detected_style",
                (start_ts,),
            ).fetchall()
            lang_breakdown = {r["detected_style"]: r["cnt"] for r in lang_rows}

            # Top intents
            intent_rows = conn.execute(
                "SELECT intent, COUNT(*) AS cnt FROM conversations WHERE created_at >= ? GROUP BY intent ORDER BY cnt DESC LIMIT 6",
                (start_ts,),
            ).fetchall()
            top_intents = [{"intent": r["intent"], "count": r["cnt"]} for r in intent_rows]

            # Top products (by views + questions combined)
            tp_rows = conn.execute(
                """
                SELECT p.key, p.name, p.image_url, p.price_display,
                    (SELECT COUNT(*) FROM product_views v WHERE v.product_key = p.key AND v.created_at >= ?) AS views,
                    (SELECT COUNT(*) FROM conversations c WHERE c.product_key = p.key AND c.created_at >= ?) AS questions
                FROM products p
                ORDER BY (views + questions) DESC, p.created_at ASC
                LIMIT 5
                """,
                (start_ts, start_ts),
            ).fetchall()
            top_products = [dict(r) for r in tp_rows]

            # Recent unanswered
            un_rows = conn.execute(
                """
                SELECT c.question, c.detected_lang, p.name AS product_name, c.created_at
                FROM conversations c LEFT JOIN products p ON c.product_key = p.key
                WHERE c.grounded = 0 AND c.created_at >= ?
                ORDER BY c.created_at DESC LIMIT 8
                """,
                (start_ts,),
            ).fetchall()
            recent_unanswered = [dict(r) for r in un_rows]

            # Usage Trend Series
            view_ts_rows = [
                r[0] for r in conn.execute("SELECT created_at FROM product_views WHERE created_at >= ?", (start_ts,)).fetchall()
            ]
            sess_ts_rows = [
                r[0] for r in conn.execute("SELECT started_at FROM voice_sessions WHERE started_at >= ?", (start_ts,)).fetchall()
            ]

            labels: list[str] = []
            views_series: list[int] = []
            sess_series: list[int] = []

            if p == "daily":
                # 7 buckets across today (every ~3-4 hours)
                buckets = [(0, "12a"), (4, "4a"), (8, "8a"), (12, "12p"), (16, "4p"), (20, "8p"), (23, "11p")]
                labels = [b[1] for b in buckets]
                views_series = [0] * len(buckets)
                sess_series = [0] * len(buckets)
                for ts in view_ts_rows:
                    hr = datetime.datetime.fromtimestamp(ts).hour
                    idx = min(len(buckets) - 1, hr // 4)
                    views_series[idx] += 1
                for ts in sess_ts_rows:
                    hr = datetime.datetime.fromtimestamp(ts).hour
                    idx = min(len(buckets) - 1, hr // 4)
                    sess_series[idx] += 1
            elif p == "monthly":
                # 4 week buckets + current label
                labels = ["Wk 1", "Wk 2", "Wk 3", "Wk 4", "Wk 5"]
                views_series = [0] * 5
                sess_series = [0] * 5
                for ts in view_ts_rows:
                    day = datetime.datetime.fromtimestamp(ts).day
                    idx = min(4, (day - 1) // 7)
                    views_series[idx] += 1
                for ts in sess_ts_rows:
                    day = datetime.datetime.fromtimestamp(ts).day
                    idx = min(4, (day - 1) // 7)
                    sess_series[idx] += 1
            elif p == "yearly":
                labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
                views_series = [0] * 12
                sess_series = [0] * 12
                for ts in view_ts_rows:
                    m = datetime.datetime.fromtimestamp(ts).month - 1
                    views_series[m] += 1
                for ts in sess_ts_rows:
                    m = datetime.datetime.fromtimestamp(ts).month - 1
                    sess_series[m] += 1
            else:
                # All time: last 7 days ending today
                for offset in range(6, -1, -1):
                    d = (now_dt - datetime.timedelta(days=offset)).date()
                    labels.append(d.strftime("%a"))
                    views_series.append(sum(1 for ts in view_ts_rows if datetime.datetime.fromtimestamp(ts).date() == d))
                    sess_series.append(sum(1 for ts in sess_ts_rows if datetime.datetime.fromtimestamp(ts).date() == d))

            return {
                "period": p,
                "total_products": total_products,
                "total_documents": total_docs,
                "total_chunks": total_chunks,
                "last_doc_updated": last_doc_ts,
                "total_views": total_views,
                "total_sessions": total_sessions,
                "total_questions": total_questions,
                "grounded_questions": max(0, total_questions - unanswered),
                "unanswered_questions": unanswered,
                "avg_latency_ms": int(round(avg_latency)),
                "rating": rating_out_of_5,
                "feedback": {"positive": fb_pos, "negative": fb_neg},
                "language_breakdown": lang_breakdown,
                "top_intents": top_intents,
                "top_products": top_products,
                "recent_unanswered": recent_unanswered,
                "trend": {"labels": labels, "views": views_series, "sessions": sess_series},
            }

    def list_conversations_filtered(
        self,
        period: str = "all",
        product_key: str = "all",
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        start_ts = self._period_start_ts(period)
        with self._lock, self._conn() as conn:
            params: list[Any] = [start_ts]
            where = "WHERE c.created_at >= ?"
            if product_key and product_key != "all":
                where += " AND c.product_key = ?"
                params.append(product_key)
            params.append(limit)
            rows = conn.execute(
                f"""
                SELECT c.*, p.name AS product_name
                FROM conversations c LEFT JOIN products p ON c.product_key = p.key
                {where}
                ORDER BY c.created_at DESC LIMIT ?
                """,
                params,
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["demo_action"] = json.loads(d.pop("demo_action_json") or "{}")
                d["grounded"] = bool(d["grounded"])
                d["sources"] = [
                    dict(s)
                    for s in conn.execute(
                        "SELECT source_name AS source, section, page_number, score, excerpt FROM conversation_sources WHERE conversation_id = ?",
                        (d["id"],),
                    ).fetchall()
                ]
                out.append(d)
            return out

    def list_product_views(
        self,
        period: str = "all",
        product_key: str = "all",
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        start_ts = self._period_start_ts(period)
        with self._lock, self._conn() as conn:
            params: list[Any] = [start_ts]
            where = "WHERE v.created_at >= ?"
            if product_key and product_key != "all":
                where += " AND v.product_key = ?"
                params.append(product_key)
            params.append(limit)
            rows = conn.execute(
                f"""
                SELECT v.*, p.name AS product_name, p.category_key
                FROM product_views v LEFT JOIN products p ON v.product_key = p.key
                {where}
                ORDER BY v.created_at DESC LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_settings(self) -> dict[str, Any]:
        defaults: dict[str, Any] = {
            "default_language": "auto",
            "default_tts_voice": "hi-IN-SwaraNeural",
            "default_presenter_gender": "female",
            "enable_live_demo": True,
            "allow_interrupt": True,
            "save_conversation": True,
            "use_did_avatar": True,
            "idle_reset_seconds": 120,
        }
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT key, value_json FROM app_settings").fetchall()
            for r in rows:
                try:
                    defaults[r["key"]] = json.loads(r["value_json"])
                except Exception:
                    pass
        return defaults

    def save_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._conn() as conn:
            for k, v in updates.items():
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                    """,
                    (k, json.dumps(v, ensure_ascii=False), now),
                )
        return self.get_settings()


# Shared repository instance
db = VoxDemoRepository()
