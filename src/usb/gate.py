"""The significance gate — what (rarely) gets promoted into the diary.

Units keep everything; the diary keeps almost nothing. A record is promoted only
if it clears the bar:

* **manual** — ``significance='high'`` (set via ``promote`` or a logged experiment)
  always wins;
* **cross-unit recurrence** — a tag seen in >= ``cross_unit_min`` distinct units is
  a pattern worth recording.

Promotion is idempotent: a diary note is keyed by a stable slug and re-distilled
only when its *source set* changes (the source-set hash is stored in the note).
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Optional

from . import config, distill, store


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (s or "finding")[:60]


def _source_set_hash(sources: list[dict]) -> str:
    h = hashlib.sha256()
    for cid in sorted(s.get("content_hash") or s["id"] for s in sources):
        h.update(cid.encode())
        h.update(b"\x00")
    return h.hexdigest()


def _candidates(conn, vault_id: Optional[str], cross_min: int) -> list[dict]:
    cands: list[dict] = []

    # 1) Manual promotions — anything flagged high significance.
    rows = conn.execute(
        "SELECT * FROM records WHERE significance='high' ORDER BY created DESC LIMIT 200"
    ).fetchall()
    for row in rows:
        rec = store.row_to_dict(row)
        kind = "failure" if rec.get("status") in ("failure", "error") else "pattern"
        cands.append({
            "slug": _slug(rec.get("title") or rec["id"]),
            "kind": kind,
            "title": rec.get("title") or rec["id"],
            "sources": [rec],
            "score": 1.0,
            "manual": True,
        })

    # 2) Cross-unit tag recurrence — a tag appearing across >= cross_min units.
    by_tag: dict[str, list[dict]] = defaultdict(list)
    rows = conn.execute(
        "SELECT * FROM records WHERE meta LIKE '%\"tags\"%' ORDER BY created DESC LIMIT 1000"
    ).fetchall()
    for row in rows:
        rec = store.row_to_dict(row)
        for tag in (rec.get("meta") or {}).get("tags", []) or []:
            by_tag[str(tag)].append(rec)
    for tag, recs in by_tag.items():
        units = {r["vault_id"] for r in recs}
        if len(units) >= cross_min:
            cands.append({
                "slug": _slug("pattern-" + tag),
                "kind": "pattern",
                "title": f"Pattern: {tag}",
                "sources": recs[:12],
                "score": min(1.0, 0.6 + 0.1 * len(units)),
                "manual": False,
            })
    return cands


def run_gate(conn, vault_id: Optional[str] = None) -> list[str]:
    cfg = config.load_config()["gate"]
    threshold = cfg.get("threshold", 0.7)
    cross_min = cfg.get("cross_unit_min", 2)

    promoted: list[str] = []
    for cand in _candidates(conn, vault_id, cross_min):
        ssh = _source_set_hash(cand["sources"])
        existing = store.diary_get(conn, cand["slug"])
        if existing and existing.get("source_set_hash") == ssh:
            continue  # nothing changed — no LLM call
        if cand["score"] < threshold and not cand["manual"]:
            continue  # stays in its unit, not the diary
        note = distill.make_note(cand)
        store.diary_upsert(
            conn, slug=cand["slug"], kind=cand["kind"], title=cand["title"],
            body=note, significance=cand["score"], source_set_hash=ssh,
        )
        store.set_refs(conn, cand["slug"], [(s["vault_id"], s["id"]) for s in cand["sources"]])
        promoted.append(cand["slug"])
    return promoted
