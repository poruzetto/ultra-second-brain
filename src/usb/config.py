"""Configuration and path resolution for ultra-second-brain (``usb``).

All data lives under ``USB_HOME`` (default ``~/.ultra-second-brain``) and is shared
by every entry point — capture hooks, the MCP server, the worker and the CLI — so
they all read and write a single store. Third-party Python dependencies, when the
tool runs as a Claude Code plugin, are installed separately under
``$CLAUDE_PLUGIN_DATA/site``; this module only deals with the *data* home.

Pure standard library on purpose: the capture path must never fail because of a
missing dependency.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path


def home() -> Path:
    """Root data directory. Override with the ``USB_HOME`` environment variable."""
    override = os.environ.get("USB_HOME")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".ultra-second-brain"


def db_path() -> Path:
    return home() / "db.sqlite"


def vaults_dir() -> Path:
    return home() / "vaults"


def units_dir() -> Path:
    return vaults_dir() / "units"


def diary_dir() -> Path:
    return vaults_dir() / "diary"


def secrets_map_path() -> Path:
    return home() / "secrets.map"


def log_path() -> Path:
    return home() / "usb.log"


def config_path() -> Path:
    return home() / "config.json"


DEFAULT_CONFIG = {
    # Scrub secrets before any text is sent to an external LLM.
    "redaction": {"enabled": True, "redact_ip": False},
    # Promotion to the diary: how high "groundbreaking" is, and whether to use
    # an LLM judge (only fires when an API key is configured).
    "gate": {"threshold": 0.7, "use_llm_judge": True, "cross_unit_min": 2},
    # Distillation engine used by the worker (never on the interactive path).
    "distill": {
        "provider": "anthropic",
        "model": "claude-sonnet-4-6",
        "max_tokens": 1200,
    },
    # "all" captures every command; "flagged" only classifier-tied attempts.
    "capture": {"bash": "all"},
}


def _deep_update(base: dict, over: dict) -> None:
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_update(base[key], value)
        else:
            base[key] = value


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy of defaults
    path = config_path()
    if path.exists():
        try:
            _deep_update(cfg, json.loads(path.read_text()))
        except Exception:
            pass
    return cfg


def ensure_home() -> Path:
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    units_dir().mkdir(parents=True, exist_ok=True)
    diary_dir().mkdir(parents=True, exist_ok=True)
    return h


def log(msg: str) -> None:
    """Best-effort append to the local log. Never raises."""
    try:
        ensure_home()
        ts = datetime.now(timezone.utc).isoformat()
        with open(log_path(), "a") as fh:
            fh.write(f"{ts} {msg}\n")
    except Exception:
        pass
