"""HTTP API, implementing api/openapi.yaml. Business rules live in scriba.application."""

import hmac
import io
import json
import logging
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

import pypdfium2 as pdfium
from fastapi import Depends, FastAPI, File, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from PIL import Image
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from scriba import logs
from scriba.adapters.db.connection import migrate
from scriba.adapters.files.store import FileStore
from scriba.application import admin, documents, exports, outbox, review
from scriba.application.documents import PDF, Conn
from scriba.application.errors import AppError, Invalid, NotFound
from scriba.domain.tax import TaxRules, load_tax_rules
from scriba.settings import Settings, get_settings

log = logging.getLogger("scriba.api")
PAGE_DPI = 150  # review screen; word boxes are page fractions so any size works
MAX_CSV_BYTES = 5 * 1024 * 1024

Status = Literal[
    "processing", "auto_approved", "in_review", "failed", "approved", "rejected", "exported"
]


class ReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    expected_version: int
    invoice: dict[str, Any] | None = None
    override_reason: str | None = Field(default=None, max_length=500)
    seconds_spent: int = Field(default=0, ge=0, le=86_400)


def problem(
    status: int, title: str, detail: str | None = None, errors: list[dict[str, str]] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {"type": "about:blank", "title": title, "status": status}
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    store = FileStore(s.storage_dir)
    tax: TaxRules = load_tax_rules()
    state: dict[str, ConnectionPool[Any]] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> Any:
        logs.setup()
        migrate(s.database_url)
        pool: ConnectionPool[Any] = ConnectionPool(
            s.database_url,
            min_size=1,
            max_size=10,
            open=True,
            kwargs={"row_factory": dict_row},
        )
        state["pool"] = pool
        try:
            yield
        finally:
            pool.close()

    app = FastAPI(
        title="Scriba API",
        version="1.0.0",
        lifespan=lifespan,
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )

    def db() -> Iterator[Conn]:
        with state["pool"].connection() as conn:
            yield conn

    class _Unauthorized(AppError):
        status, title = 401, "Unauthorized"

        def __init__(self) -> None:
            super().__init__("missing or wrong API token")

    def require_token(request: Request) -> None:
        token = s.api_token.get_secret_value() if s.api_token else ""
        given = request.headers.get("authorization", "")
        if not token or not hmac.compare_digest(given.encode(), f"Bearer {token}".encode()):
            raise _Unauthorized()

    Db = Annotated[Conn, Depends(db)]
    secured = [Depends(require_token)]

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return problem(exc.status, exc.title, exc.detail, exc.errors)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": ".".join(str(p) for p in e["loc"][1:]) or "body", "message": e["msg"]}
            for e in exc.errors()
        ]
        return problem(400 if _is_query(exc) else 422, "Invalid request", None, errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return problem(exc.status_code, str(exc.detail))

    @app.exception_handler(Exception)
    async def _crash(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error", extra={"error": type(exc).__name__})
        return problem(500, "Internal error")

    # ------------------------------------------------------------------ documents

    @app.post("/v1/documents", dependencies=secured, status_code=201)
    def upload(conn: Db, file: Annotated[UploadFile, File()]) -> JSONResponse:
        limit = s.max_upload_mb * 1024 * 1024
        data = file.file.read(limit + 1)
        res = documents.upload(conn, store, s, file.filename, data)
        log.info(
            "upload",
            extra={
                "document_id": res.document["id"],
                "new_upload": res.created,
                "bytes": len(data),
            },
        )
        return JSONResponse(_jsonable(res.document), status_code=201 if res.created else 200)

    @app.get("/v1/documents", dependencies=secured)
    def list_documents(
        conn: Db,
        status: Status | None = None,
        q: Annotated[str | None, Query(max_length=200)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        cursor: str | None = None,
    ) -> JSONResponse:
        return JSONResponse(_jsonable(documents.list_documents(conn, status, q, limit, cursor)))

    @app.get("/v1/documents/{doc_id}", dependencies=secured)
    def get_document(conn: Db, doc_id: str, reveal: bool = False) -> JSONResponse:
        out = documents.detail(conn, doc_id, reveal)
        if reveal:
            log.info("account number revealed", extra={"document_id": doc_id})
        return JSONResponse(out)

    @app.get("/v1/documents/{doc_id}/pages/{page}", dependencies=secured)
    def page_image(conn: Db, doc_id: str, page: int) -> Response:
        row = documents.get_row(conn, doc_id)
        if not 1 <= page <= row["page_count"]:
            raise NotFound("no such page")
        cached = store.page_path(row["file_sha256"], page)
        if not cached.exists():
            store.put_page(
                row["file_sha256"],
                page,
                _render_page(store.get(row["file_sha256"]), row["media_type"], page),
            )
        return Response(
            cached.read_bytes(),
            media_type="image/png",
            headers={"Cache-Control": "private, max-age=86400"},
        )

    @app.post("/v1/documents/{doc_id}/reprocess", dependencies=secured, status_code=202)
    def reprocess(conn: Db, doc_id: str) -> JSONResponse:
        return JSONResponse(_jsonable(documents.reprocess(conn, doc_id)), status_code=202)

    @app.post("/v1/documents/{doc_id}/review", dependencies=secured)
    def review_document(conn: Db, doc_id: str, body: ReviewBody) -> JSONResponse:
        out = review.review(
            conn,
            s,
            tax,
            doc_id,
            body.action,
            body.expected_version,
            body.invoice,
            body.override_reason,
            body.seconds_spent,
        )
        log.info("review", extra={"document_id": doc_id, "action": body.action})
        return JSONResponse(out)

    @app.get("/v1/review-queue", dependencies=secured)
    def queue(conn: Db, limit: Annotated[int, Query(ge=1, le=200)] = 100) -> JSONResponse:
        return JSONResponse(_jsonable({"items": documents.review_queue(conn, limit)}))

    # ------------------------------------------------------------------ operations

    @app.get("/v1/stats", dependencies=secured)
    def get_stats(
        conn: Db,
        start: Annotated[date | None, Query(alias="from")] = None,
        end: Annotated[date | None, Query(alias="to")] = None,
    ) -> JSONResponse:
        end = end or datetime.now(UTC).date()
        start = start or end - timedelta(days=29)
        return JSONResponse(admin.stats(conn, start, end))

    @app.get("/v1/vendors", dependencies=secured)
    def get_vendors(conn: Db) -> JSONResponse:
        return JSONResponse({"items": admin.list_vendors(conn)})

    @app.put("/v1/vendors", dependencies=secured)
    async def put_vendors(request: Request) -> JSONResponse:
        raw = await request.body()
        if len(raw) > MAX_CSV_BYTES:
            raise Invalid("the vendor list is larger than 5 MB")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise Invalid("the vendor list must be UTF-8 CSV") from exc
        with state["pool"].connection() as conn:
            return JSONResponse({"count": admin.replace_vendors(conn, text)})

    @app.get("/v1/exports", dependencies=secured)
    def get_export(
        conn: Db,
        since: datetime,
        until: datetime | None = None,
        format: Literal["csv", "json"] = "csv",
    ) -> Response:
        items = exports.approved_between(conn, since, until)
        log.info("export", extra={"count": len(items), "format": format})
        if format == "json":
            return JSONResponse({"items": items})
        name = f"scriba-export-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.csv"
        return PlainTextResponse(
            exports.to_csv(items),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @app.get("/v1/webhook-deliveries", dependencies=secured)
    def get_deliveries(conn: Db, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> JSONResponse:
        return JSONResponse({"items": outbox.deliveries(conn, limit)})

    @app.get("/v1/corrections/mensura", dependencies=secured)
    def get_corrections(conn: Db) -> JSONResponse:
        return JSONResponse(exports.corrections_suite(conn))

    @app.get("/v1/system", dependencies=secured)
    def get_system(conn: Db) -> JSONResponse:
        return JSONResponse(admin.system(conn, s))

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        checks = {"database": "ok", "storage": "ok" if store.writable() else "not writable"}
        try:
            with state["pool"].connection(timeout=2) as conn:
                conn.execute("SELECT 1")
        except Exception as exc:
            checks["database"] = type(exc).__name__
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse(
            {"status": "ok" if ok else "unavailable", "checks": checks},
            status_code=200 if ok else 503,
        )

    @app.get("/metrics")
    def metrics() -> Response:
        reg = CollectorRegistry()
        with state["pool"].connection() as conn:
            _db_metrics(conn, reg)
        return Response(generate_latest(reg), media_type=CONTENT_TYPE_LATEST)

    return app


def _is_query(exc: RequestValidationError) -> bool:
    return all(e["loc"] and e["loc"][0] in ("query", "path") for e in exc.errors())


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _render_page(data: bytes, media_type: str, page: int) -> bytes:
    if media_type == PDF:
        doc = pdfium.PdfDocument(data)
        try:
            img = doc[page - 1].render(scale=PAGE_DPI / 72).to_pil()
        finally:
            doc.close()
    else:
        img = Image.open(io.BytesIO(data))
        img.thumbnail((2000, 2000))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _db_metrics(conn: Conn, reg: CollectorRegistry) -> None:
    """Gauges read from the database, so they are right whichever process did the work."""
    docs = Gauge("scriba_documents", "Documents by status", ["status"], registry=reg)
    for r in conn.execute("SELECT status, count(*) AS n FROM documents GROUP BY status"):
        docs.labels(r["status"]).set(r["n"])
    jobs = Gauge("scriba_jobs", "Jobs by state", ["state"], registry=reg)
    for r in conn.execute("SELECT state, count(*) AS n FROM jobs GROUP BY state"):
        jobs.labels(r["state"]).set(r["n"])
    oldest = conn.execute(
        "SELECT coalesce(extract(epoch FROM now() - min(created_at)), 0) AS s FROM jobs "
        "WHERE state = 'queued'"
    ).fetchone()
    Gauge("scriba_queue_oldest_seconds", "Age of the oldest queued job", registry=reg).set(
        float(oldest["s"]) if oldest else 0
    )
    out = Gauge(
        "scriba_outbox_events",
        "Outbox events by target and state",
        ["target", "state"],
        registry=reg,
    )
    for r in conn.execute(
        "SELECT target, state, count(*) AS n FROM outbox_events GROUP BY target, state"
    ):
        out.labels(r["target"], r["state"]).set(r["n"])
    usage = conn.execute("SELECT coalesce(sum(model_cost_usd), 0) AS c FROM usage_daily").fetchone()
    Gauge("scriba_model_cost_usd_total", "Model spend recorded", registry=reg).set(
        float(usage["c"]) if usage else 0
    )
    steps = Gauge(
        "scriba_model_calls", "Model calls and errors in traces", ["result"], registry=reg
    )
    calls = conn.execute(
        "SELECT count(*) FILTER (WHERE error IS NULL) AS ok, "
        "count(*) FILTER (WHERE error IS NOT NULL) AS err FROM trace_steps "
        "WHERE kind = 'model_call'"
    ).fetchone()
    if calls:
        steps.labels("ok").set(calls["ok"])
        steps.labels("error").set(calls["err"])
