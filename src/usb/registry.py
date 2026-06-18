"""Resolve a working directory to a unit vault id — "one wiki per repo/dir".

A unit = the git repository root containing ``cwd`` (or ``cwd`` itself when it is
not a git repo). The mapping is stable and stored in the ``vaults`` table so a
repo can be renamed/moved without breaking diary references (which key off the
vault id, not the path).
"""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

from . import store


def slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", (name or "").strip()).strip("-").lower()
    return s or "unit"


def repo_root(cwd: str) -> Path:
    try:
        res = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            return Path(res.stdout.strip())
    except Exception:
        pass
    return Path(cwd)


def resolve_vault(conn, cwd: str, *, create: bool = True) -> str:
    """Return the vault id for ``cwd``, registering it on first sight."""
    root = repo_root(cwd)
    vault_id = slug(root.name)
    existing = store.get_vault(conn, vault_id)
    if existing and existing["path"] != str(root):
        # Name collision between two different paths — disambiguate deterministically.
        suffix = hashlib.sha1(str(root).encode()).hexdigest()[:6]
        vault_id = slug(f"{root.name}-{suffix}")
        existing = store.get_vault(conn, vault_id)
    if not existing and create:
        store.register_vault(conn, vault_id, root.name, str(root))
    return vault_id
