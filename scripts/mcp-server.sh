#!/usr/bin/env bash
# Launch the `memory` MCP server. Ensures deps are present first, then execs the
# server so stdio passes straight through.

"${CLAUDE_PLUGIN_ROOT}/scripts/bootstrap.sh" >/dev/null 2>&1

DATA="${CLAUDE_PLUGIN_DATA:-$HOME/.ultra-second-brain/plugin-data}"
export PYTHONPATH="${CLAUDE_PLUGIN_ROOT}/src:${DATA}/site${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m usb.mcp_server
