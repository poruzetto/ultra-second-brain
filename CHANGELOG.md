# Changelog

## 0.1.0

Initial release.

- N+1 model: per-repo unit wikis (keep everything) + a sparse diary (keep only breakthroughs).
- SQLite (WAL) system of record; markdown vaults as async projections.
- Pure-stdlib capture path wired to Claude Code hooks: `SessionStart`, `UserPromptSubmit`,
  `PostToolUse`, `PostToolUseFailure`, `SubagentStop`, `CwdChanged`, `PreCompact`, `Stop`,
  `SessionEnd`.
- `memory` MCP server: recall / search / iterations / timeline / get / reflect /
  log_experiment / log_iteration / promote / status.
- Significance gate (manual + cross-unit recurrence), idempotent promotion via source-set hash.
- Redaction before any LLM call; LLM distillation optional (Anthropic), heuristic fallback.
- `usb` CLI: init, worker, status, chat, promote, install-launchd; per-repo git post-commit hook.
- Packaged as a Claude Code plugin + marketplace; standalone `pip`/`uv` install too.
