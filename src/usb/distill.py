"""Distillation — write a short diary note from a set of source records.

Runs only in the worker, never on the interactive path. If an Anthropic API key
is configured (and the engine is enabled), it produces a tight LLM summary from
**redacted** sources; otherwise it falls back to a deterministic, no-LLM note so
the system is fully functional offline.
"""
from __future__ import annotations

import os

from . import config, redact

_PROMPT = """You maintain a research "diary" of only the biggest, most reusable findings.
Write a SHORT note (<=120 words) capturing the groundbreaking takeaway from the
evidence below — the claim and the key data, nothing else. No preamble. Plain
markdown. Do not invent specifics not present in the evidence.

Topic: {title}

Evidence (already redacted; refer to items by their [vault/id] tag):
{sources}
"""


def have_llm() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def make_note(cand: dict) -> str:
    cfg = config.load_config()
    if cfg.get("distill", {}).get("provider") == "anthropic" \
            and cfg.get("gate", {}).get("use_llm_judge", True) and have_llm():
        try:
            return _llm_note(cand, cfg)
        except Exception as exc:  # noqa: BLE001
            config.log(f"distill: llm failed, using heuristic: {exc}")
    return _heuristic_note(cand)


def _heuristic_note(cand: dict) -> str:
    lines = [f"**{cand['title']}**", ""]
    for s in cand["sources"][:6]:
        body = (s.get("body") or "").strip().splitlines()
        first = body[0][:160] if body else (s.get("title") or "")
        lines.append(f"- ({s['vault_id']}/{s['id']}) {first}")
    return "\n".join(lines)


def _llm_note(cand: dict, cfg: dict) -> str:
    import anthropic

    red = redact.from_config()
    sources = "\n\n".join(
        f"[{s['vault_id']}/{s['id']}] {s.get('title', '')}\n"
        + red.redact((s.get("body") or "")[:2000])
        for s in cand["sources"][:8]
    )
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=cfg["distill"]["model"],
        max_tokens=cfg["distill"]["max_tokens"],
        messages=[{"role": "user", "content": _PROMPT.format(title=cand["title"], sources=sources)}],
    )
    parts = [b.text for b in msg.content if getattr(b, "type", None) == "text"]
    return "\n".join(parts).strip() or _heuristic_note(cand)
