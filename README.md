# Ultra Second Brain

**An LLM-readable development memory for Claude Code.** One wiki per repo that keeps
*everything* — every iteration, hypothesis, mistake and error — plus a single **diary**
that keeps *almost nothing*: only the biggest, groundbreaking findings, each pointing
back down to the detail. Set it up once per repo; the rest is automatic; ask it anything
whenever you like.

```
DIARY  (+1)   only breakthroughs + groundbreaking data → refers down by stable id
   ▲ promote (significance gate)        ▼ refer
UNIT WIKIS (N)  one per repo/dir — every edit, command, test, mistake, commit
   ▲ capture (Claude Code hooks · git hook · agents)
GIT           the code as it ended up
```

It is **machine-first**: agents read and write it at runtime through a `memory` MCP
server. Obsidian is a free, browsable projection of the same store.

---

## Install

### As a Claude Code plugin (recommended)

```text
/plugin marketplace add poruzetto/ultra-second-brain
/plugin install ultra-second-brain@ultra-second-brain
```

That wires the capture **hooks** and the `memory` **MCP server** automatically (approve
the server once when prompted). Python dependencies install themselves on first run into
the plugin's data dir — the capture path itself needs only the Python standard library, so
it works immediately.

### Standalone CLI (for the background worker + git hooks)

```bash
uv tool install git+https://github.com/poruzetto/ultra-second-brain
# or: pipx install git+https://github.com/poruzetto/ultra-second-brain
```

Both share one data home (`~/.ultra-second-brain`).

---

## Use it

**Once per repo:**

```bash
cd ~/work/my-project
usb init                 # registers this repo as a unit wiki + installs its git post-commit hook
usb install-launchd      # (macOS) background worker that distills + renders; or run `usb worker --watch`
```

**While you work — nothing.** Every edit, command, test run, failed tool call, subagent run
and commit is captured into that repo's wiki. Sessions are summarized. Only genuine
breakthroughs are promoted to the diary.

**When you want to know something — just ask:**

- *In Claude Code:* "what have we already tried for X here?" — Claude queries the `memory`
  MCP and answers with references you can expand. Or run the bundled `/diary` skill.
- *In the terminal:* `usb chat "have I solved a JWT auth bypass before?"`
- *In Obsidian:* open `~/.ultra-second-brain/vaults/diary`, skim findings, click a reference
  to jump into the detailed note in the relevant repo's wiki.

You always get **headline + evidence**: the diary answer is short; every claim links down to
the exact iteration/commit where the full detail lives.

---

## What gets captured (triggers)

The plugin installs one dispatcher wired to these Claude Code hooks:

| Event | Hook |
|---|---|
| File edited | `PostToolUse (Write\|Edit)` |
| **Failed edit/command — a mistake** | `PostToolUseFailure` |
| Command / test run → iteration | `PostToolUse (Bash)` |
| Goal / hypothesis | `UserPromptSubmit` |
| `cd` → switch active unit | `CwdChanged` |
| Subagent finished | `SubagentStop` |
| Session ended → distill | `SessionEnd` |
| Relevant memory injected at start | `SessionStart` |

Commits are captured by the per-repo git `post-commit` hook (`usb init`). Autonomous agents
(e.g. your own frameworks) write directly via the MCP `log_experiment` / `log_iteration`.

## The `memory` MCP tools

`recall` · `search` · `iterations` · `timeline` · `get` · `reflect` ·
`log_experiment` · `log_iteration` · `promote` · `status`

`reflect(task)` returns past failures + their fixes for a task — call it before acting.
`promote(record_id)` forces a record into the diary (manual significance override).

---

## Configuration

`~/.ultra-second-brain/config.json` (all optional):

```json
{
  "redaction": { "enabled": true, "redact_ip": false },
  "gate": { "threshold": 0.7, "use_llm_judge": true, "cross_unit_min": 2 },
  "distill": { "provider": "anthropic", "model": "claude-sonnet-4-6", "max_tokens": 1200 }
}
```

Distillation/judging only runs in the background worker and only when `ANTHROPIC_API_KEY`
is set; without it the system still works (manual + heuristic promotion, full retrieval).

## Privacy / opsec

Raw detail is stored **locally and never redacted** — capture keeps everything on your
machine. Redaction runs **only** in the worker, on the rare candidate about to be sent to
an LLM: secrets (keys, tokens, hashes, PEM blocks, optionally IPs) become stable
placeholders (`⟦API_KEY:1⟧`) backed by a local-only map. So the overwhelming majority of
detail never leaves the box, and what does is scrubbed first.

## Development

```bash
git clone https://github.com/poruzetto/ultra-second-brain
cd ultra-second-brain
uv run pytest          # or: pip install -e ".[dev,llm]" && pytest
```

Data home defaults to `~/.ultra-second-brain`; override with `USB_HOME`.

## License

MIT © Paul Zabalegui
