import pytest, store, app, json
from domain import SAMPLE
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setenv("REVIEW_KEY", "testkey")
    monkeypatch.setenv("VIEW_KEY", "readerkey")


def submitted():
    k = store.submit(SAMPLE)
    assert store.work()
    assert store.read(k)["state"] == "review", store.read(k)["error"]
    return k


def test_auth():
    client = TestClient(app.api)
    assert client.get("/api/jobs").status_code == 401
    assert (
        client.post(
            "/api/jobs",
            headers={"X-Workspace": "1"},
            auth=("viewer", "readerkey"),
            json=SAMPLE,
        ).status_code
        == 403
    )


def test_api():
    c = TestClient(
        app.api,
        headers={"X-Workspace": "1"},
    )
    c.auth = ("reviewer", "testkey")
    k = c.post("/api/jobs", json=SAMPLE).json()["id"]
    store.work()
    r = c.get("/api/jobs/" + k).json()
    assert r["state"] == "review"
    assert c.get("/api/jobs/" + k + "/rows.csv").text.startswith("id,issue")
    for artifact in r["result"]["artifacts"]:
        assert c.get("/api/jobs/" + k + "/files/" + artifact).status_code == 200


def test_restore():
    k = submitted()
    j = store.restore(k, "reviewer")
    store.work()
    assert store.read(k)["digest"] == store.read(j)["digest"]
    assert store.read(j)["parent"] == k
    assert not any(app.comparison(k, j).values())


def test_fencing():
    k = store.submit(SAMPLE)
    token = store.claim()[1]
    with store.transaction() as db:
        db.execute("update runs set expires=0")
    assert store.claim()[1] != token
    with pytest.raises(ValueError):
        store.finish(k, token, error=ValueError("stale"))


def test_workflow():
    k = submitted()
    r = store.read(k)
    revision = 0
    for row in r["result"]["rows"]:
        if row["issue"]:
            with pytest.raises(ValueError):
                store.decide(k, "reviewer", revision, "approve")
            store.decide(k, "reviewer", revision, "accept", row["id"], "checked")
            revision += 1
    store.decide(k, "reviewer", revision, "approve")
    with pytest.raises(ValueError):
        store.decide(k, "reviewer", revision, "reopen")
    store.decide(k, "reviewer", revision + 1, "reopen")
    assert store.read(k)["state"] == "review"


def test_bad_input():
    k = store.submit({})
    store.work()
    assert store.read(k)["state"] == "failed"


def test_held_rows_cannot_be_approved():
    k = submitted()
    item = store.read(k)["result"]["rows"][0]["id"]
    store.decide(k, "reviewer", 0, "hold", item, "verify")
    with pytest.raises(ValueError):
        store.decide(k, "reviewer", 1, "approve")


def test_retry_budget():
    k = store.submit(SAMPLE)
    for _ in range(3):
        token = store.claim()[1]
        store.finish(k, token, error=RuntimeError("temporary"))
    assert store.read(k)["state"] == "failed"
    assert store.claim() is None


def test_private_routes():
    c = TestClient(app.api)
    for path in ("/docs", "/openapi.json", "/static/app.js", "/"):
        assert c.get(path).status_code == 401
    assert (
        c.post("/api/jobs", headers={"X-Workspace": "1"}, content="invalid").status_code
        == 401
    )
    r = c.get("/docs", auth=("viewer", "readerkey"))
    assert r.status_code == 200 and "paths" in r.json()
    assert r.headers["cache-control"] == "no-store"
    assert "frame-ancestors" in r.headers["content-security-policy"]


def test_write_guards():
    c = TestClient(app.api)
    assert (
        c.post("/api/jobs", json=SAMPLE, auth=("reviewer", "testkey")).status_code
        == 403
    )
    assert (
        c.post(
            "/api/jobs",
            headers={"X-Workspace": "1", "Content-Length": "50000000"},
            auth=("reviewer", "testkey"),
            content=b"{}",
        ).status_code
        == 413
    )
    assert (
        c.get(
            "/", headers={"Host": "untrusted.invalid"}, auth=("reviewer", "testkey")
        ).status_code
        == 400
    )


def test_no_shared_or_weak_keys(monkeypatch):
    with pytest.raises(SystemExit):
        app.validate_config()
    import secrets

    key = secrets.token_hex(24)
    for role in ("REVIEW_KEY", "VIEW_KEY"):
        monkeypatch.setenv(role, key)
    with pytest.raises(SystemExit):
        app.validate_config()
    monkeypatch.delenv("VIEW_KEY")
    app.validate_config()
