#!/usr/bin/env bash
# Thin wrapper: feed the hook event (stdin JSON) to the capture dispatcher.
# Capture uses only the standard library, so this works even before deps install.

DATA="${CLAUDE_PLUGIN_DATA:-$HOME/.ultra-second-brain/plugin-data}"
export PYTHONPATH="${CLAUDE_PLUGIN_ROOT}/src:${DATA}/site${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m usb.hook
