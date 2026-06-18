"""``usb`` — the command-line surface.

* ``usb init``            register the current repo/dir as a unit + install its git hook
* ``usb worker``          drain the job queue (``--once`` / ``--watch``)
* ``usb status``          show what's stored
* ``usb chat "<q>"``      query memory from the terminal (door C — no coding session)
* ``usb promote <id>``    force a record into the diary
* ``usb install-launchd`` install a background worker (macOS)
* ``usb commit-hook``     (internal) called by the per-repo git post-commit hook
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import config, registry, render, retrieve, store, worker

POST_COMMIT = """#!/usr/bin/env bash
# ultra-second-brain: record the commit into this repo's wiki
export USB_HOME="${{USB_HOME:-$HOME/.ultra-second-brain}}"
"{python}" -m usb.cli commit-hook --cwd "$(git rev-parse --show-toplevel)" >/dev/null 2>&1 || true
"""

LAUNCHD = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.ultrasecondbrain.worker</string>
  <key>ProgramArguments</key>
  <array><string>{python}</string><string>-m</string><string>usb.worker</string><string>--watch</string></array>
  <key>EnvironmentVariables</key><dict><key>USB_HOME</key><string>{home}</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardErrorPath</key><string>{home}/worker.err</string>
  <key>StandardOutPath</key><string>{home}/worker.out</string>
</dict></plist>
"""


def _git(cwd: str, *args: str) -> str:
    try:
        res = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=15)
        return res.stdout.strip() if res.returncode == 0 else ""
    except Exception:
        return ""


# --------------------------------------------------------------------------- #
def cmd_init(args) -> int:
    store.init_db()
    conn = store.connect()
    cwd = args.path or os.getcwd()
    vault_id = registry.resolve_vault(conn, cwd, create=True)
    vault = store.get_vault(conn, vault_id)
    unit_dir = config.units_dir() / vault_id
    unit_dir.mkdir(parents=True, exist_ok=True)
    render._ensure_obsidian(unit_dir)
    installed = _install_git_hook(Path(vault["path"]))
    conn.close()
    print(f"✓ unit '{vault_id}' registered  →  {vault['path']}")
    print(f"  wiki:       {unit_dir}")
    print(f"  data home:  {config.home()}")
    print(f"  git hook:   {'installed' if installed else 'skipped (not a git repo)'}")
    return 0


def _install_git_hook(repo: Path) -> bool:
    git_dir = repo / ".git"
    if not git_dir.exists():
        return False
    hooks = git_dir / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    target = hooks / "post-commit"
    target.write_text(POST_COMMIT.format(python=sys.executable), encoding="utf-8")
    target.chmod(0o755)
    return True


def cmd_commit_hook(args) -> int:
    cwd = args.cwd or os.getcwd()
    conn = store.connect()
    try:
        vault_id = registry.resolve_vault(conn, cwd)
        sha = _git(cwd, "rev-parse", "--short", "HEAD")
        if not sha:
            return 0
        msg = _git(cwd, "log", "-1", "--pretty=%B")
        files = _git(cwd, "diff-tree", "--no-commit-id", "-r", "--name-only", "HEAD")
        diff = _git(cwd, "show", "--stat", "--patch", "HEAD")
        title = f"commit {sha}: {(msg.splitlines() or [''])[0][:80]}"
        store.insert_record(
            conn, kind="change", vault_id=vault_id, title=title, body=diff,
            status="success", commit_sha=sha, source="git:post-commit",
            meta={"files": files.splitlines(), "message": msg},
        )
        store.enqueue_job(conn, "render", {"vault_id": vault_id})
    finally:
        conn.close()
    return 0


def cmd_worker(args) -> int:
    return worker.main(["--watch"] if args.watch else ["--once"])


def cmd_status(args) -> int:
    conn = store.connect()
    try:
        store.init_db()
        vaults = store.list_vaults(conn)
        kinds = {row["kind"]: row["n"]
                 for row in conn.execute("SELECT kind, COUNT(*) n FROM records GROUP BY kind")}
        print(f"data home : {config.home()}")
        print(f"units     : {len(vaults)}")
        for v in vaults:
            print(f"   - {v['vault_id']:30s} {v['path']}")
        print(f"records   : {kinds}")
        print(f"diary     : {len(store.diary_all(conn))} notes")
        print(f"jobs      : {store.pending_job_count(conn)} pending")
    finally:
        conn.close()
    return 0


def cmd_chat(args) -> int:
    question = " ".join(args.query) if args.query else ""
    conn = store.connect()
    try:
        res = retrieve.recall(conn, question, scope="all", k=6)
        if res["diary"]:
            print("== Diary (findings) ==")
            for d in res["diary"]:
                print(f"• {d['title']}")
                print(f"  {(d['body'] or '').strip().splitlines()[0] if d['body'] else ''}")
                for ref in d["refs"]:
                    print(f"    ↳ {ref['vault_id']}/{ref['record_id']}  {ref.get('obsidian','')}")
        if res["records"]:
            print("\n== Unit records ==")
            for r in res["records"]:
                print(f"• [{r['vault_id']}] {r['title']}  ({r.get('status')})  id={r['id']}")
        if question:
            refl = retrieve.reflect(conn, question)
            if refl["past_failures"]:
                print("\n== Past dead-ends (don't repeat) ==")
                for f in refl["past_failures"]:
                    print(f"• {f['title']}  ({f.get('status')})  id={f['id']}")
        if not (res["diary"] or res["records"]):
            print("(nothing yet — capture some work first)")
    finally:
        conn.close()
    return 0


def cmd_promote(args) -> int:
    conn = store.connect()
    try:
        from . import gate as gate_mod
        conn.execute("UPDATE records SET significance='high' WHERE id=?", (args.record_id,))
        conn.commit()
        slugs = gate_mod.run_gate(conn)
        render.render_diary(conn)
        print(f"promoted; diary slugs touched: {slugs}")
    finally:
        conn.close()
    return 0


def cmd_install_launchd(args) -> int:
    if sys.platform != "darwin":
        print("launchd is macOS-only. On Linux use cron or a systemd unit running:")
        print(f"  USB_HOME={config.home()} {sys.executable} -m usb.worker --watch")
        return 0
    config.ensure_home()
    plist = Path.home() / "Library" / "LaunchAgents" / "com.ultrasecondbrain.worker.plist"
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_text(LAUNCHD.format(python=sys.executable, home=config.home()), encoding="utf-8")
    subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
    subprocess.run(["launchctl", "load", str(plist)], capture_output=True)
    print(f"✓ background worker installed: {plist}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="usb", description="ultra-second-brain")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="register the current repo/dir as a unit + git hook")
    p.add_argument("path", nargs="?", default=None)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("worker", help="drain the job queue")
    p.add_argument("--watch", action="store_true", help="loop forever")
    p.set_defaults(func=cmd_worker)

    p = sub.add_parser("status", help="show what's stored")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("chat", help="query memory from the terminal")
    p.add_argument("query", nargs="*")
    p.set_defaults(func=cmd_chat)

    p = sub.add_parser("promote", help="force a record into the diary")
    p.add_argument("record_id")
    p.set_defaults(func=cmd_promote)

    p = sub.add_parser("install-launchd", help="install a background worker (macOS)")
    p.set_defaults(func=cmd_install_launchd)

    p = sub.add_parser("commit-hook", help=argparse.SUPPRESS)
    p.add_argument("--cwd", default=None)
    p.set_defaults(func=cmd_commit_hook)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
