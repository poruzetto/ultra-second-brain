"""Retrieval — shape store rows into answer-shaped results for the MCP.

Diary hits carry their references down into the unit vaults (resolved by stable
id, plus a clickable ``obsidian://`` URI for humans).
"""
from __future__ import annotations

import urllib.parse
from typing import Optional

from . import store


def _match(query: str, text: str) -> bool:
    if not query:
        return True
    text = (text or "").lower()
    return any(term in text for term in query.lower().split())


def _obsidian_uri(vault_id: str, record: Optional[dict]) -> Optional[str]:
    if not record:
        return None
    note = f"{record['kind']}s/{record['id']}"
    return ("obsidian://open?vault=" + urllib.parse.quote(vault_id)
            + "&file=" + urllib.parse.quote(note))


def record_brief(record: dict) -> dict:
    body = record.get("body") or ""
    return {
        "id": record["id"],
        "kind": record["kind"],
        "vault_id": record["vault_id"],
        "title": record.get("title"),
        "status": record.get("status"),
        "snippet": body[:400],
        "created": record.get("created"),
    }


def diary_brief(conn, d: dict) -> dict:
    refs = []
    for ref in store.get_refs(conn, d["slug"]):
        rec = store.get_record(conn, ref["record_id"])
        refs.append({
            "vault_id": ref["vault_id"],
            "record_id": ref["record_id"],
            "title": rec.get("title") if rec else None,
            "obsidian": _obsidian_uri(ref["vault_id"], rec),
        })
    return {
        "slug": d["slug"],
        "kind": d["kind"],
        "title": d.get("title"),
        "body": d.get("body"),
        "significance": d.get("significance"),
        "refs": refs,
    }


def recall(conn, query="", scope="all", vault_id=None, kind=None, status=None, k=8) -> dict:
    out = {"diary": [], "records": []}
    if scope in ("all", "diary"):
        hits = [d for d in store.diary_all(conn)
                if _match(query, (d.get("title") or "") + " " + (d.get("body") or ""))]
        out["diary"] = [diary_brief(conn, d) for d in hits[:k]]
    if scope in ("all", "units"):
        recs = store.search(conn, query, kind=kind, vault_id=vault_id, status=status, limit=k)
        out["records"] = [record_brief(r) for r in recs]
    return out


def get(conn, id_or_slug: str) -> Optional[dict]:
    rec = store.get_record(conn, id_or_slug)
    if rec:
        rec["obsidian"] = _obsidian_uri(rec["vault_id"], rec)
        if rec.get("parent_id"):
            rec["siblings"] = [record_brief(r) for r in store.iterations(conn, rec["parent_id"])]
        return rec
    d = store.diary_get(conn, id_or_slug)
    if d:
        return diary_brief(conn, d)
    return None


def reflect(conn, task: str, vault_id=None) -> dict:
    fails = store.search(conn, task, kind="iteration", status="failure", vault_id=vault_id, limit=6)
    errs = store.search(conn, task, kind="iteration", status="error", vault_id=vault_id, limit=6)
    diary_fail = [diary_brief(conn, d) for d in store.diary_all(conn)
                  if d.get("kind") == "failure"
                  and _match(task, (d.get("title") or "") + " " + (d.get("body") or ""))]
    wins = store.search(conn, task, kind="experiment", status="success", vault_id=vault_id, limit=4)
    return {
        "past_failures": [record_brief(r) for r in (fails + errs)][:8],
        "diary_failures": diary_fail[:4],
        "past_successes": [record_brief(r) for r in wins],
    }
