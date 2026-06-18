"""Worker — drain the async job queue. The only place the LLM is ever called.

Run modes:
* ``python -m usb.worker --once``  — drain the queue and exit (used by the
  SessionEnd hook, which spawns it detached so it never blocks the session).
* ``python -m usb.worker --watch`` — loop forever (used by the launchd/cron job).
"""
from __future__ import annotations

import argparse
import time
from typing import Optional

from . import config, gate, render, store


def run_once(conn=None) -> int:
    own = conn is None
    conn = conn or store.connect()
    processed = 0
    try:
        while True:
            job = store.claim_job(conn)
            if not job:
                break
            try:
                _handle(conn, job)
                store.finish_job(conn, job["id"], ok=True)
            except Exception as exc:  # noqa: BLE001
                config.log(f"job {job['id']} ({job['type']}) failed: {exc}")
                store.finish_job(conn, job["id"], ok=False)
            processed += 1
    finally:
        if own:
            conn.close()
    return processed


def _handle(conn, job: dict) -> None:
    jtype = job["type"]
    payload = job.get("payload") or {}
    if jtype == "render":
        if payload.get("vault_id"):
            render.render_vault(conn, payload["vault_id"])
        render.render_diary(conn)
    elif jtype == "gate":
        if gate.run_gate(conn, payload.get("vault_id")):
            render.render_diary(conn)
    elif jtype == "summarize_session":
        _summarize_session(conn, payload)
    # unknown job types are ignored on purpose


def _summarize_session(conn, payload: dict) -> None:
    vault_id, sid = payload.get("vault_id"), payload.get("session_id")
    if not vault_id or not sid:
        return
    recs = [r for r in store.timeline(conn, vault_id, limit=500) if r.get("session_id") == sid]
    if not recs:
        return
    iters = [r for r in recs if r["kind"] == "iteration"]
    fails = [r for r in iters if r.get("status") in ("failure", "error")]
    changes = [r for r in recs if r["kind"] == "change"]
    files = sorted({(r.get("meta") or {}).get("file_path", "") for r in changes
                    if (r.get("meta") or {}).get("file_path")})
    summary = (f"{len(changes)} edits, {len(iters)} commands ({len(fails)} failed)."
               + (("  Files: " + ", ".join(files)[:300]) if files else ""))
    store.insert_record(
        conn, kind="session", vault_id=vault_id, session_id=sid,
        record_id=f"sess-sum-{sid}", title=f"session summary {sid[:8]}",
        body=summary, status="success", source="summary", dedup=False,
    )


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="usb-worker", description="ultra-second-brain worker")
    ap.add_argument("--once", action="store_true", help="drain the queue and exit")
    ap.add_argument("--watch", action="store_true", help="loop forever")
    ap.add_argument("--interval", type=int, default=10, help="seconds between drains in --watch")
    args = ap.parse_args(argv)
    if args.watch:
        config.log("worker: watch mode started")
        while True:
            try:
                run_once()
            except Exception as exc:  # noqa: BLE001
                config.log(f"worker watch error: {exc}")
            time.sleep(args.interval)
    n = run_once()
    print(f"processed {n} job(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
