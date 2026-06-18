#!/usr/bin/env bash
# Ensure the plugin's Python deps are installed (once) and the store exists.
# Best-effort: never fail a session. The capture path needs only the stdlib;
# these deps are for the MCP server and optional LLM distillation.

DATA="${CLAUDE_PLUGIN_DATA:-$HOME/.ultra-second-brain/plugin-data}"
SITE="$DATA/site"
REQ="${CLAUDE_PLUGIN_ROOT}/requirements.txt"
STAMP="$DATA/.req.stamp"

mkdir -p "$SITE" 2>/dev/null

if [ -f "$REQ" ] && ! cmp -s "$REQ" "$STAMP" 2>/dev/null; then
  if python3 -m pip install --quiet --target "$SITE" -r "$REQ" >/dev/null 2>&1; then
    cp "$REQ" "$STAMP" 2>/dev/null
  fi
fi

export PYTHONPATH="${CLAUDE_PLUGIN_ROOT}/src:${SITE}${PYTHONPATH:+:$PYTHONPATH}"
python3 -c "import usb.store as s; s.init_db()" >/dev/null 2>&1

exit 0
