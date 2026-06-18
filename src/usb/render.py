"""Render — project the SQLite store into the Obsidian markdown vaults.

The worker is the single writer of markdown, so there are no concurrent-write
races even with many capture hooks inserting in parallel. Notes are written only
when their content actually changes.
"""
from __future__ import annotations

import urllib.parse
from pathlib import Path

from . import config, store


def _scalar(value) -> str:
    return str(value).replace("\n", " ").strip()


def _frontmatter(meta: dict) -> str:
    out = ["---"]
    for key, value in meta.items():
        if value is None or value == "":
            continue
        if isinstance(value, (list, tuple)):
            if not value:
                continue
            out.append(f"{key}:")
            for item in value:
                out.append(f"  - {_scalar(item)}")
        else:
            out.append(f"{key}: {_scalar(value)}")
    out.append("---")
    return "\n".join(out)


def _write_if_changed(path: Path, content: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.write_text(content, encoding="utf-8")
    return True


def _ensure_obsidian(vault_dir: Path) -> None:
    cfg = vault_dir / ".obsidian" / "app.json"
    if not cfg.exists():
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("{}", encoding="utf-8")


def _obsidian_uri(vault_id: str, kind: str, rid: str) -> str:
    return ("obsidian://open?vault=" + urllib.parse.quote(vault_id)
            + "&file=" + urllib.parse.quote(f"{kind}s/{rid}"))


def render_record(conn, rec: dict) -> None:
    vault_dir = config.units_dir() / rec["vault_id"]
    _ensure_obsidian(vault_dir)
    meta = rec.get("meta") or {}
    fm = {
        "id": rec["id"], "kind": rec["kind"], "vault_id": rec["vault_id"],
        "parent_id": rec.get("parent_id"), "status": rec.get("status"),
        "significance": rec.get("significance"), "session_id": rec.get("session_id"),
        "commit_sha": rec.get("commit_sha"), "created": rec.get("created"),
        "tags": meta.get("tags"),
    }
    body = rec.get("body") or ""
    content = f"{_frontmatter(fm)}\n\n# {rec.get('title') or rec['id']}\n\n{body}\n"
    note = vault_dir / f"{rec['kind']}s" / f"{rec['id']}.md"
    _write_if_changed(note, content)


def render_vault(conn, vault_id: str, limit: int = 1000) -> int:
    rows = conn.execute(
        "SELECT * FROM records WHERE vault_id=? ORDER BY created DESC LIMIT ?",
        (vault_id, limit),
    ).fetchall()
    for row in rows:
        render_record(conn, store.row_to_dict(row))
    return len(rows)


def render_diary(conn) -> int:
    diary_dir = config.diary_dir()
    _ensure_obsidian(diary_dir)
    notes = store.diary_all(conn)
    for d in notes:
        refs_md = []
        for ref in store.get_refs(conn, d["slug"]):
            rec = store.get_record(conn, ref["record_id"])
            kind = rec["kind"] if rec else "record"
            uri = _obsidian_uri(ref["vault_id"], kind, ref["record_id"])
            label = rec.get("title") if rec else ref["record_id"]
            refs_md.append(f"- [{ref['vault_id']}/{ref['record_id']}]({uri}) — {label}")
        fm = {
            "slug": d["slug"], "kind": d.get("kind"), "significance": d.get("significance"),
            "updated": d.get("updated"),
            "refs": [f"{r['vault_id']}/{r['record_id']}" for r in store.get_refs(conn, d["slug"])],
        }
        body = d.get("body") or ""
        refs_block = ("\n\n## References\n" + "\n".join(refs_md)) if refs_md else ""
        content = f"{_frontmatter(fm)}\n\n# {d.get('title') or d['slug']}\n\n{body}{refs_block}\n"
        note = diary_dir / f"{d.get('kind', 'finding')}s" / f"{d['slug']}.md"
        _write_if_changed(note, content)
    return len(notes)
