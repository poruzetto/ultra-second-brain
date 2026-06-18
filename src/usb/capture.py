"""Capture — turn a Claude Code hook event into a record (or a queued job).

Pure standard library. This runs in the hot path (every edit/command/session),
so it must be fast and never raise. Raw detail is stored *locally* and is never
redacted here — redaction happens only in the worker, right before text is sent
to an external LLM. That means the overwhelming majority of detail never leaves
the box at all.
"""
from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
from typing import Optional

from . import config, store, registry

_MAX_BODY = 64 * 1024  # keep everything, but cap a single blob; mark truncation

# Conservative failure markers for Bash output (PostToolUse fires on tool success,
# but a command can still have failed). Body keeps the full truth regardless.
_FAIL_MARKERS = (
    "command not found",
    "Traceback (most recent call last)",
    "Permission denied",
    "No such file or directory",
    "Segmentation fault",
    "AssertionError",
    "FAILED",
    "fatal:",
)
_FAIL_EXIT = re.compile(r"exit (?:code|status) [1-9]")


def handle(event: dict) -> Optional[dict]:
    name = event.get("hook_event_name") or ""
    conn = _connect_ready()
    try:
        fn = _DISPATCH.get(name)
        if fn is None:
            return None
        return fn(conn, event)
    finally:
        conn.close()


def _connect_ready() -> sqlite3.Connection:
    conn = store.connect()
    try:
        conn.execute("SELECT 1 FROM records LIMIT 1")
    except sqlite3.OperationalError:
        conn.close()
        store.init_db()
        conn = store.connect()
    return conn


def _truncate(text: str) -> str:
    if text is None:
        return ""
    if len(text) <= _MAX_BODY:
        return text
    return text[:_MAX_BODY] + f"\n…[truncated {len(text) - _MAX_BODY} chars]"


def _first_line(text: str, n: int = 140) -> str:
    line = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    return line[:n]


def _bash_status(output: str) -> str:
    low = output or ""
    if _FAIL_EXIT.search(low) or any(m in low for m in _FAIL_MARKERS):
        return "failure"
    return "success"


# --------------------------------------------------------------------------- #
# Handlers
# --------------------------------------------------------------------------- #
def _on_session_start(conn, event) -> Optional[dict]:
    vault_id = registry.resolve_vault(conn, event.get("cwd") or os.getcwd())
    sid = event.get("session_id")
    if sid:
        _upsert_session(conn, vault_id, sid)
    ctx = _session_context(conn, vault_id)
    if not ctx:
        return None
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ctx}}


def _on_user_prompt(conn, event) -> Optional[dict]:
    vault_id = registry.resolve_vault(conn, event.get("cwd") or os.getcwd())
    sid = event.get("session_id")
    prompt = (event.get("prompt") or "").strip()
    if sid and prompt:
        _upsert_session(conn, vault_id, sid, add_goal=prompt)
    return None


def _on_post_tool(conn, event) -> Optional[dict]:
    vault_id = registry.resolve_vault(conn, event.get("cwd") or os.getcwd())
    tool = event.get("tool_name") or ""
    tin = event.get("tool_input") or {}
    sid = event.get("session_id")
    if tool == "Bash":
        cmd = tin.get("command", "")
        out = _truncate(str(event.get("tool_response") or ""))
        status = _bash_status(out)
        store.insert_record(
            conn, kind="iteration", vault_id=vault_id, session_id=sid,
            title=_first_line(cmd, 120) or "command",
            body=f"$ {cmd}\n\n{out}",
            status=status, source="PostToolUse:Bash",
            parent_id=store.open_experiment(conn, vault_id, sid),
            meta={"command": cmd, "tool": "Bash", "cwd": event.get("cwd")},
        )
    elif tool in ("Write", "Edit", "MultiEdit"):
        path = tin.get("file_path") or tin.get("path") or "?"
        store.insert_record(
            conn, kind="change", vault_id=vault_id, session_id=sid,
            title=os.path.basename(path), body=f"{tool} {path}",
            status="success", source=f"PostToolUse:{tool}",
            meta={"file_path": path, "tool": tool},
        )
    return None


def _on_post_tool_failure(conn, event) -> Optional[dict]:
    """A failed tool call is a first-class mistake — keep it."""
    vault_id = registry.resolve_vault(conn, event.get("cwd") or os.getcwd())
    tool = event.get("tool_name") or ""
    tin = event.get("tool_input") or {}
    err = _truncate(str(event.get("tool_error") or ""))
    sid = event.get("session_id")
    detail = ""
    if tool == "Bash":
        detail = f"$ {tin.get('command', '')}\n\n"
    elif tool in ("Write", "Edit", "MultiEdit"):
        detail = f"{tool} {tin.get('file_path', '?')}\n\n"
    store.insert_record(
        conn, kind="iteration", vault_id=vault_id, session_id=sid,
        title=f"failed {tool}: {_first_line(err, 100)}",
        body=detail + err, status="error", source="PostToolUseFailure",
        parent_id=store.open_experiment(conn, vault_id, sid),
        meta={"tool": tool, "error": err, "tool_input": tin},
    )
    return None


def _on_subagent_stop(conn, event) -> Optional[dict]:
    vault_id = registry.resolve_vault(conn, event.get("cwd") or os.getcwd())
    atype = event.get("agent_type") or "subagent"
    msg = _truncate(str(event.get("message") or ""))
    store.insert_record(
        conn, kind="session", vault_id=vault_id, session_id=event.get("session_id"),
        title=f"subagent: {atype}", body=msg, status="success",
        source="SubagentStop", meta={"agent_type": atype, "agent_id": event.get("agent_id")},
    )
    return None


def _on_cwd_changed(conn, event) -> Optional[dict]:
    # Re-resolve (auto-registers) the unit for the new directory.
    registry.resolve_vault(conn, event.get("cwd") or os.getcwd())
    return None


def _on_session_end(conn, event) -> Optional[dict]:
    vault_id = registry.resolve_vault(conn, event.get("cwd") or os.getcwd())
    store.enqueue_job(conn, "summarize_session",
                      {"vault_id": vault_id, "session_id": event.get("session_id")})
    store.enqueue_job(conn, "gate", {"vault_id": vault_id})
    store.enqueue_job(conn, "render", {"vault_id": vault_id})
    _spawn_worker()  # drain in the background even without launchd; never blocks
    return None


def _noop(conn, event) -> Optional[dict]:
    # Stop / PreCompact: detail is already persisted continuously, so there is
    # nothing to flush. Wired for completeness; intentionally cheap.
    return None


_DISPATCH = {
    "SessionStart": _on_session_start,
    "UserPromptSubmit": _on_user_prompt,
    "PostToolUse": _on_post_tool,
    "PostToolUseFailure": _on_post_tool_failure,
    "SubagentStop": _on_subagent_stop,
    "CwdChanged": _on_cwd_changed,
    "SessionEnd": _on_session_end,
    "Stop": _noop,
    "PreCompact": _noop,
}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _upsert_session(conn, vault_id: str, session_id: str, add_goal: Optional[str] = None) -> None:
    rid = f"sess-{session_id}"
    row = conn.execute("SELECT id, body FROM records WHERE id=?", (rid,)).fetchone()
    if row is None:
        store.insert_record(
            conn, kind="session", vault_id=vault_id, session_id=session_id,
            record_id=rid, title="session", body=(add_goal or ""),
            source="session", dedup=False,
        )
        return
    if add_goal:
        new_body = (row["body"] or "") + ("\n\n" if row["body"] else "") + f"- goal: {add_goal}"
        conn.execute("UPDATE records SET body=? WHERE id=?", (new_body, rid))
        conn.execute("DELETE FROM records_fts WHERE id=?", (rid,))
        conn.execute("INSERT INTO records_fts (id, title, body) VALUES (?,?,?)",
                     (rid, "session", new_body))
        conn.commit()


def _session_context(conn, vault_id: str) -> Optional[str]:
    parts: list[str] = []
    diary = store.diary_all(conn)[:5]
    if diary:
        parts.append("## Prior findings from your diary")
        for d in diary:
            parts.append(f"- **{d['title']}** — {_first_line(d['body'])}")
    fails = (store.search(conn, kind="iteration", status="failure", vault_id=vault_id, limit=4)
             + store.search(conn, kind="iteration", status="error", vault_id=vault_id, limit=4))
    if fails:
        parts.append("\n## Recent dead-ends in this unit (don't repeat)")
        for f in fails[:6]:
            parts.append(f"- {f['title']}")
    if not parts:
        return None
    return (f"Ultra-Second-Brain memory for this unit (`{vault_id}`). "
            "Query the `memory` MCP for full detail and references.\n\n" + "\n".join(parts))


def _spawn_worker() -> None:
    try:
        subprocess.Popen(
            [sys.executable, "-m", "usb.worker", "--once"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL, start_new_session=True, env=os.environ.copy(),
        )
    except Exception:
        pass
