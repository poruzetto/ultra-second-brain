---
name: diary
description: Chat with / check the ultra-second-brain memory. Use when the user asks "what have we tried/learned about X", "have I solved this before", "what failed last time", "check the diary", or wants references that drill into detailed records. Reads the `memory` MCP server provided by this plugin.
---

# Diary — query your second brain

You have a `memory` MCP server (from the ultra-second-brain plugin). Use it to answer
the user's question. `$ARGUMENTS` is the question (may be empty).

## How to answer

1. **Get the headline.** Call `memory.recall(query=<question>, scope="all")`.
   - `diary` hits are the distilled, groundbreaking findings — lead with these.
   - `records` are detailed unit entries (edits, commands, iterations, commits).
2. **If they ask what failed / what was tried**, also call `memory.reflect(task=<question>)`
   to surface past dead-ends and their fixes, so you can tell them what to avoid.
3. **For a specific experiment**, call `memory.iterations(experiment_id=…)` to lay out the
   full arc, including the failed attempts.
4. **To drill in**, call `memory.get(id_or_slug=…)` on any record/finding for the full text
   and its cross-vault references.

## How to present

- Lead with the **headline finding** (one or two lines).
- Then list **references**: for each, show `vault_id/record_id` and the `obsidian://` link so
  the user can jump straight to the full detail in the relevant repo's wiki.
- Keep it tight: short answer first, evidence one click away. Don't dump raw records.

If `$ARGUMENTS` is empty, call `memory.status()` and `memory.recall(scope="diary")`, summarize
the most recent diary findings, and ask what they want to dig into.
