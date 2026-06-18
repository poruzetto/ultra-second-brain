---
name: usb-status
description: Show ultra-second-brain memory status — units, record counts, diary size, pending jobs.
---

Call the `memory` MCP server's `status` tool and present the result clearly:
number of units (per-repo wikis), records by kind, diary note count, pending worker
jobs, and the data home path. If it errors, the MCP server may not be enabled yet —
tell the user to check `/plugin` and approve the `memory` server.
