from usb import capture, store


def test_bash_capture(tmp_path):
    capture.handle({
        "hook_event_name": "PostToolUse", "tool_name": "Bash",
        "cwd": str(tmp_path), "session_id": "s1",
        "tool_input": {"command": "pytest -q"}, "tool_response": "5 passed",
    })
    conn = store.connect()
    hits = store.search(conn, "pytest", kind="iteration")
    assert hits and hits[0]["status"] == "success"
    conn.close()


def test_failure_capture_is_kept(tmp_path):
    capture.handle({
        "hook_event_name": "PostToolUseFailure", "tool_name": "Edit",
        "cwd": str(tmp_path), "session_id": "s1",
        "tool_input": {"file_path": "a.py"}, "tool_error": "old_string not found",
    })
    conn = store.connect()
    errs = store.search(conn, kind="iteration", status="error")
    assert errs and "failed Edit" in (errs[0]["title"] or "")
    conn.close()


def test_session_end_enqueues_jobs(tmp_path):
    capture.handle({
        "hook_event_name": "SessionEnd", "cwd": str(tmp_path),
        "session_id": "s1", "reason": "clear",
    })
    conn = store.connect()
    # render + gate + summarize_session were queued (worker may have drained some)
    total = conn.execute("SELECT COUNT(*) n FROM jobs").fetchone()["n"]
    assert total >= 3
    conn.close()
