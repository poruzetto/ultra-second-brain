"""Redaction — scrub secrets before any text can leave the box.

Capture stores raw detail locally; this runs only when text is about to be sent
to an external LLM (the worker's gate/distill step). Matches become stable
placeholders (``⟦LABEL:n⟧``) backed by a local-only map (``USB_HOME/secrets.map``,
never committed) so an agent can still reason about "a credential was found here"
without the literal value leaving the machine.

Standard library only.
"""
from __future__ import annotations

import json
import re
from . import config

# (label, pattern) — ordered; earlier patterns win on overlap.
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("PEM", re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        re.DOTALL)),
    ("JWT", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{6,}")),
    ("AWS_KEY", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GH_TOKEN", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("API_KEY", re.compile(r"sk-[A-Za-z0-9_-]{20,}")),
    ("BEARER", re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{12,}")),
    ("PASSWORD", re.compile(r"(?i)(?:password|passwd|pwd)\s*[:=]\s*\S+")),
    ("HASH", re.compile(r"\b[a-fA-F0-9]{32,64}\b")),
]
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_PLACEHOLDER_RE = re.compile(r"⟦([A-Z_]+):(\d+)⟧")


class Redactor:
    def __init__(self, enabled: bool = True, redact_ip: bool = False):
        self.enabled = enabled
        self.redact_ip = redact_ip
        self._map: dict[str, str] = {}      # value -> placeholder
        self._counts: dict[str, int] = {}   # label -> highest index used
        self._load()

    def _load(self) -> None:
        path = config.secrets_map_path()
        if not path.exists():
            return
        for line in path.read_text().splitlines():
            try:
                rec = json.loads(line)
            except Exception:
                continue
            placeholder, value = rec.get("placeholder"), rec.get("value")
            if not placeholder or value is None:
                continue
            self._map[value] = placeholder
            m = _PLACEHOLDER_RE.match(placeholder)
            if m:
                label, idx = m.group(1), int(m.group(2))
                self._counts[label] = max(self._counts.get(label, 0), idx)

    def _placeholder(self, label: str, value: str) -> str:
        if value in self._map:
            return self._map[value]
        idx = self._counts.get(label, 0) + 1
        self._counts[label] = idx
        placeholder = f"⟦{label}:{idx}⟧"
        self._map[value] = placeholder
        try:
            with open(config.secrets_map_path(), "a") as fh:
                fh.write(json.dumps({"placeholder": placeholder, "value": value}) + "\n")
        except Exception:
            pass
        return placeholder

    def redact(self, text: str) -> str:
        if not self.enabled or not text:
            return text
        patterns = list(_PATTERNS)
        if self.redact_ip:
            patterns.append(("HOST", _IPV4))
        out = text
        for label, rx in patterns:
            out = rx.sub(lambda m, _l=label: self._placeholder(_l, m.group(0)), out)
        return out


def from_config() -> Redactor:
    cfg = config.load_config().get("redaction", {})
    return Redactor(enabled=cfg.get("enabled", True), redact_ip=cfg.get("redact_ip", False))
