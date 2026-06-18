# Architecture

Ultra Second Brain is an **N+1** memory system with two opposite retention rules.

## Layers

- **Unit wikis (N) — keep everything.** One Obsidian-compatible vault per repo/directory.
  Holds the full arc of work: experiments, their iterations (`hypothesis → action → result
  → error → learning`), file changes, commands/tests, commits. Failed iterations are
  first-class — the mistake is the asset. Nothing is pruned.
- **Diary (+1) — keep almost nothing.** A single vault of distilled, groundbreaking findings.
  Each note is a short claim plus **references by stable id** down into the unit wikis. It
  *refers*, it never *copies*.
- **Git** stays the source of truth for code; records link to commit SHAs.

## One store, async projections

The hot write-path goes to **SQLite (WAL)**, not markdown. All capture hooks only ever
`INSERT` — atomic and safe for many concurrent short-lived processes. The markdown vaults
are an **async projection** of the store, written by a single worker, so there are no
concurrent-write races. One unified index spans every vault, which is what makes diary→unit
references and cross-unit retrieval cheap regardless of how many vaults exist.

```
capture (hooks/git/agents) → SQLite ← retrieve (memory MCP)
                               │
                render ───────┼─────── significance gate
            (markdown)        │        (promote → diary)
                          redact (pre-LLM only)
```

## Capture is pure standard library

The hook dispatcher (`usb.hook` → `usb.capture`) imports nothing outside the Python stdlib,
so a missing dependency can never break a session. It reads the event JSON on stdin,
resolves which unit it belongs to (git root, or the directory), inserts a record, and exits
0. Heavy work (rendering, embeddings, LLM distillation) is never on this path.

## The significance gate

Units keep everything; promotion to the diary is deliberately hard:

- **Manual** (`significance:'high'`, `promote`) always wins.
- **Cross-unit recurrence** — a tag seen across ≥ N units becomes a pattern.

A candidate is promoted only if it clears the bar. Promotion is **idempotent**: a diary note
is keyed by a stable slug and re-distilled only when its *source set* changes (the
source-set hash is stored on the note). This is the correct version of the dedup the original
sketch got backwards.

## Worked example (generic)

1. **Capture:** working in the `acme-api` repo, an agent opens experiment `exp-…-authz`.
   Iteration 1 tries a role-confusion bypass → **failure** (error kept). Iteration 2 tries a
   JWT `alg:none` swap → **success**, flagged `significance: high`. All iterations stored;
   the dead-end is preserved. The commit is captured by the git hook.
2. **Gate:** iteration 2 is high *and* "jwt-bypass" recurs across two repos → promoted to
   `diary/patterns/jwt-alg-none-bypass`, with a `ref` to `acme-api/iter-2`. Inputs are
   redacted before the LLM writes the note.
3. **Recall (next repo):** a new task calls `memory.reflect("jwt auth bypass")` → gets the
   diary pattern, follows the ref into `acme-api` for the exact steps, and sees via
   `search(kind=iteration, result=failure)` that role-confusion was a dead-end — so it skips
   it. Both the win and the mistake pay off, at the right layer.

## Data layout

```
~/.ultra-second-brain/
  db.sqlite            system of record (WAL)
  config.json          redaction / gate / distill settings
  secrets.map          local-only placeholder → value map (never leaves the box)
  vaults/
    units/<vault_id>/  per-repo wikis (experiments/ iterations/ changes/ sessions/ decisions/)
    diary/             findings/ patterns/ failures/ index/
```
