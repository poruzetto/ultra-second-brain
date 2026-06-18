from usb import store


def test_insert_and_search():
    conn = store.connect()
    rid = store.insert_record(conn, kind="iteration", vault_id="u1",
                              title="nmap scan", body="ran nmap -sV", status="success")
    assert rid
    assert store.get_record(conn, rid)["title"] == "nmap scan"
    assert any(h["id"] == rid for h in store.search(conn, "nmap"))
    conn.close()


def test_dedup_returns_same_id():
    conn = store.connect()
    a = store.insert_record(conn, kind="change", vault_id="u1", title="x", body="same body")
    b = store.insert_record(conn, kind="change", vault_id="u1", title="x", body="same body")
    assert a == b
    conn.close()


def test_filters_and_iterations():
    conn = store.connect()
    exp = store.insert_record(conn, kind="experiment", vault_id="u1", title="root the box")
    store.insert_record(conn, kind="iteration", vault_id="u1", parent_id=exp,
                        title="sudo path", body="failed", status="failure")
    store.insert_record(conn, kind="iteration", vault_id="u1", parent_id=exp,
                        title="caps path", body="worked", status="success")
    its = store.iterations(conn, exp)
    assert len(its) == 2
    fails = store.search(conn, kind="iteration", status="failure")
    assert len(fails) == 1 and fails[0]["status"] == "failure"
    conn.close()


def test_jobs_and_diary():
    conn = store.connect()
    store.enqueue_job(conn, "render", {"vault_id": "u1"})
    job = store.claim_job(conn)
    assert job and job["type"] == "render" and job["payload"]["vault_id"] == "u1"
    store.finish_job(conn, job["id"], ok=True)
    assert store.pending_job_count(conn) == 0
    store.diary_upsert(conn, slug="p1", kind="pattern", title="T", body="B",
                       significance=0.9, source_set_hash="h1")
    store.set_refs(conn, "p1", [("u1", "iter-1")])
    assert store.diary_get(conn, "p1")["title"] == "T"
    assert store.get_refs(conn, "p1")[0]["record_id"] == "iter-1"
    conn.close()
