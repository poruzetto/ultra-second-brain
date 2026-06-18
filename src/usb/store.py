"""SQLite store — the single system of record. Standard library only.

The hot write-path (capture hooks) only ever ``INSERT``s here; WAL mode plus a
busy timeout makes that safe for many short-lived hook processes and the worker
running concurrently. Markdown vaults are an *async projection* of this store,
never the source of truth.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from . import config

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS records (
  id            TEXT PRIMARY KEY,
  kind          TEXT NOT NULL,          -- experiment | iteration | change | session | decision
  parent_id     TEXT,                   -- iteration -> its experiment
  vault_id      TEXT NOT NULL,          -- which unit (repo/dir) this belongs to
  title         TEXT,
  body          TEXT,                   -- already redacted
  meta          TEXT,                   -- JSON: hypothesis, action, error, fix, metrics...
  status        TEXT,                   -- success | failure | error | partial | inconclusive
  significance  TEXT,                   -- null | low | high  (high/manual => diary candidate)
  content_hash  TEXT,
  commit_sha    TEXT,
  session_id    TEXT,
  source        TEXT,                   -- hook event / origin
  created       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_records_vault   ON records(vault_id, created);
CREATE INDEX IF NOT EXISTS idx_records_kind    ON records(kind);
CREATE INDEX IF NOT EXISTS idx_records_parent  ON records(parent_id);
CREATE INDEX IF NOT EXISTS idx_records_status  ON records(status);
CREATE INDEX IF NOT EXISTS idx_records_hash    ON records(content_hash);

CREATE VIRTUAL TABLE IF NOT EXISTS records_fts USING fts5(id UNINDEXED, title, body);

CREATE TABLE IF NOT EXISTS diary (
  slug            TEXT PRIMARY KEY,
  kind            TEXT,                 -- finding | pattern | failure | concept | moc
  title           TEXT,
  body            TEXT,
  meta            TEXT,
  significance    REAL,
  source_set_hash TEXT,                 -- re-distill only when the source set changes
  updated         TEXT
);

CREATE TABLE IF NOT EXISTS refs (
  diary_slug TEXT,
  vault_id   TEXT,
  record_id  TEXT,
  PRIMARY KEY (diary_slug, vault_id, record_id)
);

CREATE TABLE IF NOT EXISTS jobs (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  type     TEXT NOT NULL,
  payload  TEXT,
  state    TEXT NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0,
  created  TEXT NOT NULL,
  updated  TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state);

CREATE TABLE IF NOT EXISTS vaults (
  vault_id TEXT PRIMARY KEY,
  name     TEXT,
  path     TEXT,
  status   TEXT DEFAULT 'active',       -- active | archived
  created  TEXT
);
"""

_ID_PREFIX = {
    "experiment": "exp",
    "iteration": "iter",
    "change": "chg",
    "session": "sess",
    "decision": "dec",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    config.ensure_home()
    conn = sqlite3.connect(str(config.db_path()), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db() -> None:
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def content_hash(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update((part or "").encode("utf-8", "replace"))
        digest.update(b"\x00")
    return digest.hexdigest()


def gen_id(kind: str) -> str:
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"{_ID_PREFIX.get(kind, 'rec')}-{day}-{uuid.uuid4().hex[:8]}"


def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[dict]:
    if row is None:
        return None
    out = dict(row)
    if out.get("meta"):
        try:
            out["meta"] = json.loads(out["meta"])
        except Exception:
            pass
    return out


# --------------------------------------------------------------------------- #
# Records
# --------------------------------------------------------------------------- #
def insert_record(
    conn: sqlite3.Connection,
    *,
    kind: str,
    vault_id: str,
    title: str = "",
    body: str = "",
    meta: Optional[dict] = None,
    status: Optional[str] = None,
    significance: Optional[str] = None,
    parent_id: Optional[str] = None,
    commit_sha: Optional[str] = None,
    session_id: Optional[str] = None,
    source: Optional[str] = None,
    record_id: Optional[str] = None,
    created: Optional[str] = None,
    dedup: bool = True,
) -> str:
    """Insert a record (idempotent on identical content within a vault)."""
    meta_json = json.dumps(meta or {}, ensure_ascii=False)
    chash = content_hash(kind, vault_id, title, body, meta_json)
    if dedup:
        existing = conn.execute(
            "SELECT id FROM records WHERE content_hash=? AND vault_id=?",
            (chash, vault_id),
        ).fetchone()
        if existing:
            return existing["id"]
    rid = record_id or gen_id(kind)
    created = created or now_iso()
    conn.execute(
        """INSERT OR IGNORE INTO records
             (id, kind, parent_id, vault_id, title, body, meta, status,
              significance, content_hash, commit_sha, session_id, source, created)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (rid, kind, parent_id, vault_id, title, body, meta_json, status,
         significance, chash, commit_sha, session_id, source, created),
    )
    conn.execute(
        "INSERT INTO records_fts (id, title, body) VALUES (?,?,?)",
        (rid, title or "", body or ""),
    )
    conn.commit()
    return rid


def get_record(conn: sqlite3.Connection, record_id: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM records WHERE id=?", (record_id,)).fetchone()
    return row_to_dict(row)


def search(
    conn: sqlite3.Connection,
    query: str = "",
    *,
    kind: Optional[str] = None,
    vault_id: Optional[str] = None,
    status: Optional[str] = None,
    parent_id: Optional[str] = None,
    tag: Optional[str] = None,
    limit: int = 12,
) -> list[dict]:
    """Hybrid-ish retrieval: FTS5 when a query is given, else recency, with
    structured filters applied either way."""
    params: list[Any] = []
    if query.strip():
        sql = (
            "SELECT r.* FROM records r "
            "JOIN records_fts f ON f.id = r.id "
            "WHERE records_fts MATCH ? "
        )
        params.append(_fts_query(query))
    else:
        sql = "SELECT r.* FROM records r WHERE 1=1 "
    if kind:
        sql += "AND r.kind=? "
        params.append(kind)
    if vault_id:
        sql += "AND r.vault_id=? "
        params.append(vault_id)
    if status:
        sql += "AND r.status=? "
        params.append(status)
    if parent_id:
        sql += "AND r.parent_id=? "
        params.append(parent_id)
    if tag:
        sql += "AND r.meta LIKE ? "
        params.append(f'%"{tag}"%')
    sql += "ORDER BY r.created DESC LIMIT ?"
    params.append(int(limit))
    rows = conn.execute(sql, params).fetchall()
    return [row_to_dict(r) for r in rows]


def _fts_query(query: str) -> str:
    # Make a safe FTS5 query: OR the bare terms, quote each to avoid syntax errors.
    terms = [t for t in (w.strip() for w in query.split()) if t]
    if not terms:
        return '""'
    return " OR ".join('"' + t.replace('"', "") + '"' for t in terms)


def timeline(conn, vault_id: str, *, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM records WHERE vault_id=? ORDER BY created DESC LIMIT ?",
        (vault_id, int(limit)),
    ).fetchall()
    return [row_to_dict(r) for r in rows]


def iterations(conn, experiment_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM records WHERE parent_id=? ORDER BY created ASC", (experiment_id,)
    ).fetchall()
    return [row_to_dict(r) for r in rows]


def open_experiment(conn, vault_id: str, session_id: Optional[str]) -> Optional[str]:
    """Most recent experiment for a vault/session, to attach iterations to."""
    row = conn.execute(
        "SELECT id FROM records WHERE kind='experiment' AND vault_id=? "
        "ORDER BY created DESC LIMIT 1",
        (vault_id,),
    ).fetchone()
    return row["id"] if row else None


# --------------------------------------------------------------------------- #
# Jobs (async queue)
# --------------------------------------------------------------------------- #
def enqueue_job(conn, job_type: str, payload: Optional[dict] = None) -> None:
    conn.execute(
        "INSERT INTO jobs (type, payload, created) VALUES (?,?,?)",
        (job_type, json.dumps(payload or {}, ensure_ascii=False), now_iso()),
    )
    conn.commit()


def claim_job(conn) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM jobs WHERE state='pending' ORDER BY id ASC LIMIT 1"
    ).fetchone()
    if not row:
        return None
    conn.execute(
        "UPDATE jobs SET state='running', attempts=attempts+1, updated=? WHERE id=?",
        (now_iso(), row["id"]),
    )
    conn.commit()
    out = dict(row)
    try:
        out["payload"] = json.loads(out["payload"] or "{}")
    except Exception:
        out["payload"] = {}
    return out


def finish_job(conn, job_id: int, ok: bool = True) -> None:
    conn.execute(
        "UPDATE jobs SET state=?, updated=? WHERE id=?",
        ("done" if ok else "failed", now_iso(), job_id),
    )
    conn.commit()


def pending_job_count(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) AS n FROM jobs WHERE state='pending'"
    ).fetchone()["n"]


# --------------------------------------------------------------------------- #
# Diary + refs
# --------------------------------------------------------------------------- #
def diary_get(conn, slug: str) -> Optional[dict]:
    return row_to_dict(conn.execute("SELECT * FROM diary WHERE slug=?", (slug,)).fetchone())


def diary_upsert(conn, *, slug, kind, title, body, significance, source_set_hash, meta=None) -> None:
    conn.execute(
        """INSERT INTO diary (slug, kind, title, body, meta, significance, source_set_hash, updated)
           VALUES (?,?,?,?,?,?,?,?)
           ON CONFLICT(slug) DO UPDATE SET
             kind=excluded.kind, title=excluded.title, body=excluded.body,
             meta=excluded.meta, significance=excluded.significance,
             source_set_hash=excluded.source_set_hash, updated=excluded.updated""",
        (slug, kind, title, body, json.dumps(meta or {}, ensure_ascii=False),
         significance, source_set_hash, now_iso()),
    )
    conn.commit()


def diary_all(conn) -> list[dict]:
    rows = conn.execute("SELECT * FROM diary ORDER BY updated DESC").fetchall()
    return [row_to_dict(r) for r in rows]


def set_refs(conn, slug: str, refs: list[tuple[str, str]]) -> None:
    conn.execute("DELETE FROM refs WHERE diary_slug=?", (slug,))
    conn.executemany(
        "INSERT OR IGNORE INTO refs (diary_slug, vault_id, record_id) VALUES (?,?,?)",
        [(slug, v, r) for (v, r) in refs],
    )
    conn.commit()


def get_refs(conn, slug: str) -> list[dict]:
    rows = conn.execute(
        "SELECT vault_id, record_id FROM refs WHERE diary_slug=?", (slug,)
    ).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- #
# Vault registry
# --------------------------------------------------------------------------- #
def register_vault(conn, vault_id: str, name: str, path: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO vaults (vault_id, name, path, status, created) "
        "VALUES (?,?,?, 'active', ?)",
        (vault_id, name, path, now_iso()),
    )
    conn.commit()


def get_vault(conn, vault_id: str) -> Optional[dict]:
    return row_to_dict(conn.execute("SELECT * FROM vaults WHERE vault_id=?", (vault_id,)).fetchone())


def list_vaults(conn) -> list[dict]:
    rows = conn.execute("SELECT * FROM vaults ORDER BY created ASC").fetchall()
    return [row_to_dict(r) for r in rows]
