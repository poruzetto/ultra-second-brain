"""The ``memory`` MCP server — the read-path agents call at runtime.

Exposes recall / search / iterations / timeline / get / reflect for reading, and
log_experiment / log_iteration / promote for writing (so agents grow the memory
from autonomous runs). Run as ``python -m usb.mcp_server`` (stdio transport).
"""
from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP

from . import config, gate as gate_mod, render, retrieve, store

mcp = FastMCP("memory")


@mcp.tool()
def recall(query: str = "", scope: str = "all", vault_id: str = "",
           kind: str = "", status: str = "", k: int = 8) -> dict:
    """Search the diary (distilled findings) and unit records. scope = all | diary | units.
    Diary hits include references down into the unit vaults."""
    conn = store.connect()
    try:
        return retrieve.recall(conn, query, scope or "all", vault_id or None,
                               kind or None, status or None, k)
    finally:
        conn.close()


@mcp.tool()
def search(query: str = "", kind: str = "", status: str = "", vault_id: str = "",
           tag: str = "", limit: int = 12) -> list:
    """Structured search over unit records — e.g. failed iterations on a topic."""
    conn = store.connect()
    try:
        recs = store.search(conn, query, kind=kind or None, vault_id=vault_id or None,
                            status=status or None, tag=tag or None, limit=limit)
        return [retrieve.record_brief(r) for r in recs]
    finally:
        conn.close()


@mcp.tool()
def iterations(experiment_id: str) -> list:
    """Every iteration (including failures) of an experiment, in order."""
    conn = store.connect()
    try:
        return [retrieve.record_brief(r) for r in store.iterations(conn, experiment_id)]
    finally:
        conn.close()


@mcp.tool()
def timeline(vault_id: str, limit: int = 50) -> list:
    """Chronological records for one unit — what happened, in order."""
    conn = store.connect()
    try:
        return [retrieve.record_brief(r) for r in store.timeline(conn, vault_id, limit=limit)]
    finally:
        conn.close()


@mcp.tool()
def get(id_or_slug: str) -> dict:
    """Full record or diary note. Diary notes resolve their references across vaults."""
    conn = store.connect()
    try:
        return retrieve.get(conn, id_or_slug) or {"error": "not found"}
    finally:
        conn.close()


@mcp.tool()
def reflect(task: str, vault_id: str = "") -> dict:
    """Past failures+fixes and successes relevant to a task. Call BEFORE acting."""
    conn = store.connect()
    try:
        return retrieve.reflect(conn, task, vault_id or None)
    finally:
        conn.close()


@mcp.tool()
def log_experiment(vault_id: str, title: str, hypothesis: str = "",
                   result: str = "inconclusive", body: str = "",
                   tags: Optional[list] = None, significance: str = "") -> dict:
    """Record a structured experiment. result = success | failure | partial | inconclusive.
    Set significance='high' to force it into the diary."""
    conn = store.connect()
    try:
        rid = store.insert_record(
            conn, kind="experiment", vault_id=vault_id, title=title,
            body=body or hypothesis, status=result, significance=significance or None,
            source="mcp:log_experiment", meta={"hypothesis": hypothesis, "tags": tags or []},
        )
        return {"id": rid}
    finally:
        conn.close()


@mcp.tool()
def log_iteration(experiment_id: str, vault_id: str, hypothesis: str = "", action: str = "",
                  result: str = "inconclusive", error: str = "", learning: str = "",
                  tags: Optional[list] = None) -> dict:
    """Record one attempt in an experiment: hypothesis -> action -> result -> error -> learning."""
    conn = store.connect()
    try:
        body = "\n".join(x for x in [
            f"hypothesis: {hypothesis}" if hypothesis else "",
            f"action: {action}" if action else "",
            f"error: {error}" if error else "",
            f"learning: {learning}" if learning else "",
        ] if x)
        rid = store.insert_record(
            conn, kind="iteration", vault_id=vault_id, parent_id=experiment_id,
            title=(hypothesis or action or "iteration")[:120], body=body, status=result,
            source="mcp:log_iteration",
            meta={"tags": tags or [], "error": error, "learning": learning},
        )
        return {"id": rid}
    finally:
        conn.close()


@mcp.tool()
def promote(record_id: str) -> dict:
    """Force a record into the diary (manual significance override). Runs the gate now."""
    conn = store.connect()
    try:
        conn.execute("UPDATE records SET significance='high' WHERE id=?", (record_id,))
        conn.commit()
        slugs = gate_mod.run_gate(conn)
        render.render_diary(conn)
        return {"ok": True, "record_id": record_id, "promoted": slugs}
    finally:
        conn.close()


@mcp.tool()
def status() -> dict:
    """Overview: vaults, record counts by kind, diary size, pending jobs, data home."""
    conn = store.connect()
    try:
        kinds = {row["kind"]: row["n"]
                 for row in conn.execute("SELECT kind, COUNT(*) n FROM records GROUP BY kind")}
        return {
            "vaults": len(store.list_vaults(conn)),
            "records_by_kind": kinds,
            "diary_notes": len(store.diary_all(conn)),
            "pending_jobs": store.pending_job_count(conn),
            "home": str(config.home()),
        }
    finally:
        conn.close()


def run() -> None:
    store.init_db()
    mcp.run()


if __name__ == "__main__":
    run()
