import os, secrets, io, csv, json, time, argparse, threading
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, UploadFile, Form, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBasic
from pydantic import BaseModel, Field
import store
from domain import NAME, SAMPLE, inspect_data

BASE = Path(__file__).resolve().parent
auth = HTTPBasic()


def user(credentials=Depends(auth)):
    role = credentials.username
    key = os.environ.get(
        {"reviewer": "REVIEW_KEY", "viewer": "VIEW_KEY"}.get(
            role, "UNSET_WORKBENCH_ROLE"
        ),
        "",
    )
    if (
        role not in ("reviewer", "viewer")
        or not key
        or not secrets.compare_digest(key.encode(), credentials.password.encode())
    ):
        raise HTTPException(
            401,
            "Invalid credentials",
            headers={"WWW-Authenticate": 'Basic realm="' + NAME + '"'},
        )
    return role


def reviewer(role=Depends(user)):
    if role != "reviewer":
        raise HTTPException(403, "Review privileges required")
    return role


from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.openapi.utils import get_openapi


api = FastAPI(
    title=NAME,
    version="3.0",
    dependencies=[Depends(user)],
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
api.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)


@api.get("/docs", include_in_schema=False)
@api.get("/openapi.json", include_in_schema=False)
def spec():
    return get_openapi(title=NAME, version=api.version, routes=api.routes)


def validate_config():
    review = os.getenv("REVIEW_KEY", "")
    viewer = os.getenv("VIEW_KEY", "")
    if any(
        len(key) < 16 or not key.isascii()
        for key in [review] + ([viewer] if viewer else [])
    ):
        raise SystemExit("Use random ASCII credentials with at least 16 characters")
    if viewer == review:
        raise SystemExit("Each role needs a different key")


@api.middleware("http")
async def guard(request: Request, next_call):
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and request.headers.get("x-workspace") != "1"
    ):
        return JSONResponse({"detail": "X-Workspace header required"}, 403)
    # Authenticate before parsing JSON or spooling multipart media.
    try:
        user(await auth(request))
    except HTTPException as exc:
        return JSONResponse(
            {"detail": "Authentication required"},
            401,
            headers={"WWW-Authenticate": 'Basic realm="' + NAME + '"'},
        )
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 10:
            return JSONResponse({"detail": "Content-Length required"}, 411)
        limit = 262 * 1024**2 if request.url.path == "/api/uploads" else 10 * 1024**2
        if int(size) > limit:
            return JSONResponse({"detail": "Request too large"}, 413)
    response = await next_call(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    return response


@api.exception_handler(KeyError)
async def missing(req, exc):
    return JSONResponse({"detail": "Unknown run"}, 404)


@api.exception_handler(ValueError)
async def conflict(req, exc):
    return JSONResponse({"detail": str(exc)}, 409)


@api.get("/")
def home():
    return FileResponse(BASE / "web/index.html")


@api.get("/api/jobs")
def jobs(role=Depends(user)):
    return {"jobs": store.listing(), "role": role, "name": NAME, "sample": SAMPLE}


@api.post("/api/jobs", status_code=202)
def submit(data: dict, role=Depends(reviewer)):
    return {"id": store.submit(data, role)}


@api.post("/api/uploads", status_code=202)
def upload(data: str = Form(), media: UploadFile | None = None, role=Depends(reviewer)):
    if len(data) > 10_000_000:
        raise ValueError("Input too large")
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise ValueError("Object required")
    return {"id": store.submit(obj, role, file=media.file if media else None)}


@api.get("/api/jobs/{key}")
def job(key: str):
    return store.read(key, True)


@api.post("/api/jobs/{key}/restore", status_code=202)
def restore(key: str, role=Depends(reviewer)):
    return {"id": store.restore(key, role)}


class Decision(BaseModel):
    revision: int
    action: str
    item: str = ""
    note: str = Field(default="", max_length=2000)


@api.post("/api/jobs/{key}/review")
def review(key: str, d: Decision, role=Depends(reviewer)):
    store.decide(key, role, **d.model_dump())
    return store.read(key)


@api.get("/api/jobs/{key}/compare/{other}")
def compare(key: str, other: str):
    return comparison(key, other)


def comparison(key, other):
    def index(k):
        report = store.read(k)["result"]
        if not report:
            raise ValueError("Both runs must have completed")
        return {r["id"]: r for r in report["rows"]}

    a, b = index(key), index(other)
    return {
        "added": [b[i] for i in b.keys() - a.keys()],
        "removed": [a[i] for i in a.keys() - b.keys()],
        "changed": [
            {"now": a[i], "other": b[i]} for i in a.keys() & b.keys() if a[i] != b[i]
        ],
    }


@api.get("/api/jobs/{key}/files/{filename}")
def artifact(key: str, filename: str):
    r = store.read(key)["result"]
    if not r or filename not in r["artifacts"]:
        raise HTTPException(404)
    return FileResponse(store.ROOT / key / r["snapshot"] / filename, filename=filename)


@api.get("/api/jobs/{key}/media")
def media(key: str):
    store.read(key)
    path = store.ROOT / key / "media"
    if not path.is_file():
        raise HTTPException(404)
    raw = path.open("rb").read(16)
    return FileResponse(
        path,
        media_type="audio/flac"
        if raw.startswith(b"fLaC")
        else "audio/wav"
        if raw.startswith(b"RIFF")
        else "video/webm"
        if raw.startswith(b"\x1aE")
        else "video/mp4",
    )


@api.get("/api/jobs/{key}/rows.csv")
def export(key: str):
    r = store.read(key)
    if not r["result"]:
        raise HTTPException(409)
    rows = r["result"]["rows"]
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["id", "issue", "subject", "finding", "evidence", "decision", "note"])
    for row in rows:
        d = r["reviews"].get(str(row["id"]), {})
        values = [
            row.get(k, "") for k in ["id", "issue", "subject", "finding", "evidence"]
        ] + [d.get("decision", ""), d.get("note", "")]
        w.writerow(
            [
                (
                    "'" + str(x)
                    if str(x).lstrip().startswith(("=", "-", "+", "@"))
                    else x
                )
                for x in values
            ]
        )
    return Response(
        f.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=review.csv"},
    )


api.mount("/static", StaticFiles(directory=BASE / "web"))


def worker():
    while True:
        if not store.work():
            time.sleep(0.8)


def mcp():
    from mcp.server.fastmcp import FastMCP

    server = FastMCP(NAME)

    @server.tool()
    def history() -> list:
        """List recent runs in this local workspace, newest first."""
        return store.listing()

    @server.tool()
    def example() -> dict:
        """Read the synthetic input schema and a complete example."""
        return SAMPLE

    @server.tool()
    def findings(
        run_id: str, issues_only: bool = True, offset: int = 0, limit: int = 25
    ) -> dict:
        """Read saved findings and review status. Paged, with no raw uploaded files."""
        data = store.read(run_id)
        if data["result"]:
            rows = [r for r in data["result"]["rows"] if not issues_only or r["issue"]]
            data["result"] = {
                "metrics": data["result"]["metrics"],
                "rows": rows[max(0, offset) : max(0, offset) + max(1, min(limit, 100))],
            }
        return data

    @server.tool()
    def compare_runs(current: str, previous: str) -> dict:
        """Compare two completed runs by stable row identifiers."""
        return comparison(current, previous)

    server.tool()(inspect_data)
    server.run()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode", choices=["serve", "worker", "sample", "mcp", "import", "list", "show"]
    )
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    if args.mode == "serve":
        import uvicorn

        validate_config()
        if not os.getenv("SEPARATE_WORKER"):
            threading.Thread(target=worker, daemon=True).start()
        uvicorn.run(
            api,
            host=os.getenv("BIND", "127.0.0.1"),
            port=int(os.getenv("PORT", "8080")),
        )
    elif args.mode == "worker":
        worker()
    elif args.mode == "mcp":
        mcp()
    elif args.mode == "list":
        print(json.dumps(store.listing()))
    elif args.mode == "show":
        print(json.dumps(store.read(args.value), indent=2))
    else:
        k = store.submit(
            SAMPLE
            if args.mode == "sample"
            else json.loads(Path(args.value).read_text())
        )
        while store.read(k)["state"] in ("queued", "running"):
            if not store.work():
                time.sleep(0.2)
        print(json.dumps(store.read(k), indent=2))
