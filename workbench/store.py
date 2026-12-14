"""Durable job queue and review ledger. SQLite transactions fence stale workers."""

import json, os, secrets, sqlite3, time, hashlib, contextlib
from pathlib import Path
from domain import process, NAME

ROOT = Path(os.getenv("WORKSPACE", "var")).resolve()


def now():
    return int(time.time())


@contextlib.contextmanager
def transaction():
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(ROOT / "runs.db", timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("pragma journal_mode=wal")
        db.execute("pragma foreign_keys=on")
        db.execute("begin immediate")
        for sql in Path(__file__).with_name("schema.sql").read_text().split(";"):
            if sql.strip():
                db.execute(sql)
        yield db
        db.commit()
    finally:
        db.close()


def log(db, key, who, kind, detail):
    db.execute(
        "insert into events(run_id,at,actor,kind,detail) values(?,?,?,?,?)",
        (key, now(), who, kind, json.dumps(detail, ensure_ascii=False)),
    )


def get(db, k):
    row = db.execute("select * from runs where id=?", (k,)).fetchone()
    if row is None:
        raise KeyError(k)
    return dict(row)


def submit(data, who="cli", parent=None, file=None):
    k = secrets.token_hex(8)
    raw = json.dumps(data, sort_keys=True, allow_nan=False, ensure_ascii=False)
    if len(raw) > 10_000_000:
        raise ValueError("Input exceeds 10 million characters")
    digest = hashlib.sha256(raw.encode())
    folder = ROOT / k
    folder.mkdir(parents=True, mode=0o700)
    if file:
        with (folder / "media").open("wb") as out:
            while chunk := file.read(1024 * 1024):
                if out.tell() + len(chunk) > 250 * 1024**2:
                    (folder / "media").unlink()
                    raise ValueError("Media limit is 250 MB")
                digest.update(chunk)
                out.write(chunk)
    with transaction() as db:
        if parent:
            get(db, parent)
        db.execute(
            "insert into runs(id,created,state,source,digest,parent) values(?,?,'queued',?,?,?)",
            (k, now(), raw, digest.hexdigest(), parent),
        )
        log(db, k, who, "submitted", {"sha256": digest.hexdigest(), "parent": parent})
    return k


def listing():
    with transaction() as db:
        return [
            dict(r)
            for r in db.execute(
                "select id,created,state,parent,attempts,revision,digest from runs order by rowid desc limit 100"
            )
        ]


def read(k, include=False):
    with transaction() as db:
        r = get(db, k)
        r.pop("lease")
        raw = r.pop("source")
        if include:
            r["source"] = json.loads(raw)
        r["result"] = json.loads(r["result"]) if r["result"] else None
        r["events"] = [
            dict(e) | {"detail": json.loads(e["detail"])}
            for e in db.execute(
                "select at,actor,kind,detail from events where run_id=? order by id",
                (k,),
            )
        ]
        r["reviews"] = {
            x["item"]: dict(x)
            for x in db.execute(
                "select item,decision,note,actor from decisions where run_id=?", (k,)
            )
        }
        return r


def claim():
    with transaction() as db:
        for row in db.execute(
            "select id,attempts from runs where state='running' and expires<?", (now(),)
        ).fetchall():
            state = "failed" if row["attempts"] >= 3 else "queued"
            db.execute(
                "update runs set state=?,error='Worker lease expired',lease=null where id=?",
                (state, row["id"]),
            )
            log(db, row["id"], "worker", "lease expired", {"next": state})
        r = db.execute(
            "select * from runs where state='queued' order by rowid limit 1"
        ).fetchone()
        if not r:
            return
        token = secrets.token_hex(16)
        db.execute(
            "update runs set state='running',attempts=attempts+1,lease=?,expires=?,error=null where id=?",
            (token, now() + 180, r["id"]),
        )
        log(db, r["id"], "worker", "started", {"attempt": r["attempts"] + 1})
        return r["id"], token, json.loads(r["source"])


def safe_error(error):
    if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError):
        return str(error)[:240]
    if isinstance(error, KeyError):
        return "Missing a required field. Check the sample schema."
    return "Processing failed. Check the input format and worker configuration."


def finish(k, token, result=None, error=None):
    with transaction() as db:
        r = get(db, k)
        if r["lease"] != token or r["state"] != "running":
            raise ValueError("Lease lost")
        state = (
            (
                "failed"
                if r["attempts"] >= 3
                or isinstance(error, (ValueError, TypeError, KeyError))
                else "queued"
            )
            if error
            else "review"
        )
        db.execute(
            "update runs set state=?,lease=null,result=?,error=? where id=?",
            (
                state,
                json.dumps(result, allow_nan=False),
                safe_error(error) if error else None,
                k,
            ),
        )
        log(
            db,
            k,
            "worker",
            state,
            {"error": safe_error(error)} if error else result["metrics"],
        )


def work():
    import threading

    job = claim()
    if not job:
        return False
    k, token, source = job
    stop = threading.Event()

    def beat():
        while not stop.wait(40):
            with transaction() as db:
                db.execute(
                    "update runs set expires=? where id=? and lease=?",
                    (now() + 180, k, token),
                )

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        out = ROOT / k / token
        out.mkdir()
        result = process(source, out)
        ids = [str(x["id"]) for x in result["rows"]]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate row identifiers")
        result["artifacts"] = {
            p.name: p.stat().st_size
            for p in out.iterdir()
            if p.is_file() and p.name not in ("audio.wav",)
        }
        result["snapshot"] = token
        finish(k, token, result)
    except Exception as exc:
        finish(k, token, error=exc)
    finally:
        stop.set()
    return True


def decide(k, who, revision, action, item="", note=""):
    with transaction() as db:
        r = get(db, k)
        if r["revision"] != revision:
            raise ValueError("Revision conflict. Reload before saving.")
        if action == "reopen":
            if r["state"] != "approved":
                raise ValueError("Only approved snapshots can be reopened")
            state = "review"
        elif r["state"] != "review":
            raise ValueError("Run is not in review")
        else:
            rows = {str(x["id"]): x for x in json.loads(r["result"])["rows"]}
            state = "review"
            if action == "approve":
                reviewed = {
                    x[0]
                    for x in db.execute(
                        "select item from decisions where run_id=? and decision='accept'",
                        (k,),
                    )
                }
                if db.execute(
                    "select 1 from decisions where run_id=? and decision='hold'", (k,)
                ).fetchone():
                    raise ValueError("Resolve held items")
                if any(x.get("issue") and i not in reviewed for i, x in rows.items()):
                    raise ValueError(
                        "Resolve or explicitly accept every flagged row before approval"
                    )
                state = "approved"
            elif item in rows and action in ["accept", "hold", "clear"]:
                if action != "clear" and not note.strip():
                    raise ValueError("Record the reason for this decision")
                db.execute("delete from decisions where run_id=? and item=?", (k, item))
                if action != "clear":
                    db.execute(
                        "insert into decisions values(?,?,?,?,?)",
                        (k, item, action, note, who),
                    )
            else:
                raise ValueError("Unknown decision or item")
        db.execute("update runs set revision=revision+1,state=? where id=?", (state, k))
        log(db, k, who, action, {"item": item, "note": note, "revision": revision + 1})


def restore(k, who):
    from contextlib import nullcontext

    s = read(k, True)
    media = ROOT / k / "media"
    with media.open("rb") if media.exists() else nullcontext() as file:
        return submit(s["source"], who, k, file)
