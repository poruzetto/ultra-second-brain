"""Hook entry point: read the event JSON on stdin, dispatch, always exit 0.

A hook must never break the session. Everything is wrapped; on any error we log
locally and exit cleanly. Capture needs only the standard library, so this works
even before the plugin's optional dependencies are installed.

Invoked as ``python -m usb.hook`` by ``scripts/memory-hook.sh``.
"""
from __future__ import annotations

import json
import sys
import traceback

from . import config


def main() -> None:
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        event = json.loads(raw) if raw.strip() else {}
    except Exception:
        event = {}

    output = None
    try:
        from . import capture  # imported lazily so a bad import can't kill the hook
        output = capture.handle(event)
    except Exception as exc:  # noqa: BLE001 — never propagate out of a hook
        config.log(f"hook error [{event.get('hook_event_name')}]: {exc}\n{traceback.format_exc()}")

    if output:
        try:
            sys.stdout.write(json.dumps(output))
        except Exception:
            pass
    sys.exit(0)


if __name__ == "__main__":
    main()
