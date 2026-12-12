"""Web demo: hygiene dashboard. Run audits and fixes from the browser."""
import json
import logging

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, HTMLResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import config
from app.demo_view import render_index, render_not_found
from app.domains import DomainError, normalize_domain
from app.public_audit import PublicPageError, audit_public_page
from app.ratelimit import RateLimited, check, client_id_from
from app.runner import run

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)


def _wants_html(request: Request) -> bool:
    """Browser page loads ask for text/html. API clients get JSON errors."""
    accept = request.headers.get("accept", "")
    if "text/html" not in accept:
        return False
    html_at = accept.find("text/html")
    json_at = accept.find("application/json")
    return json_at == -1 or html_at < json_at


def _media(name: str, media_type: str):
    path = config.ROOT / "static" / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="That file has not been added yet.")
    return FileResponse(path, media_type=media_type)


def _parse_run_body(raw: bytes) -> dict:
    if len(raw) > config.DEMO_MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="That request is too large for this demo.")
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=400,
            detail="Send a JSON object with dry_run and an optional limit.",
        )
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400,
            detail="Send a JSON object with dry_run and an optional limit.",
        )
    return payload


def _dry_run(payload: dict) -> bool:
    if "dry_run" not in payload:
        return True
    value = payload["dry_run"]
    if not isinstance(value, bool):
        raise HTTPException(status_code=400, detail="dry_run must be true or false.")
    return value


def _auth_mode(payload: dict) -> str:
    """Missing auth stays on the access-key path so older clients keep working."""
    mode = payload.get("auth", "access")
    if mode not in {"access", "byok"}:
        raise HTTPException(status_code=400, detail='auth must be "access" or "byok".')
    return mode


def _domain(payload: dict, required: bool) -> str:
    if "domain" not in payload or payload["domain"] in (None, ""):
        if required:
            raise HTTPException(
                status_code=400,
                detail="Enter a domain like stripe.com, or a full URL. Paths are ignored.",
            )
        return ""
    raw = payload["domain"]
    if not isinstance(raw, str):
        raise HTTPException(
            status_code=400,
            detail="Enter a domain like stripe.com, or a full URL. Paths are ignored.",
        )
    try:
        return normalize_domain(raw)
    except DomainError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _limit(payload: dict) -> int:
    if "limit" not in payload or payload["limit"] in (None, ""):
        return min(200, config.DEMO_MAX_RECORDS)
    value = payload["limit"]
    if isinstance(value, bool) or not isinstance(value, int):
        raise HTTPException(status_code=400, detail="limit must be a whole number.")
    if value < 1 or value > config.DEMO_MAX_RECORDS:
        raise HTTPException(
            status_code=400,
            detail=f"limit must be between 1 and {config.DEMO_MAX_RECORDS}.",
        )
    return value


def create_app() -> FastAPI:
    """App factory. Docs routes exist only when ENABLE_API_DOCS is set."""
    docs_on = config.ENABLE_API_DOCS
    application = FastAPI(
        title="crm-hygiene-bot",
        version="1.0.0",
        docs_url="/docs" if docs_on else None,
        redoc_url="/redoc" if docs_on else None,
        openapi_url="/openapi.json" if docs_on else None,
    )

    @application.get("/health")
    def health():
        return {"status": "ok", "mock": config.MOCK}

    @application.get("/sample")
    def sample():
        """Saved output of a real pipeline run. No key, no external calls."""
        data = None
        path = config.FIXTURES_DIR / "sample_run.json"
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise HTTPException(status_code=404, detail="Sample results are not available.")
        return data

    @application.api_route("/walkthrough.mp4", methods=["GET", "HEAD"], include_in_schema=False)
    def walkthrough_video():
        return _media("walkthrough.mp4", "video/mp4")

    @application.api_route("/walkthrough-poster.png", methods=["GET", "HEAD"], include_in_schema=False)
    def walkthrough_poster():
        return _media("walkthrough-poster.png", "image/png")

    @application.post("/run")
    async def run_endpoint(request: Request, x_webhook_secret: str = Header(default="")):
        # Only allowlisted fields are read. Anything else in the JSON, including
        # a key the client should not have sent, is dropped and never logged.
        payload = _parse_run_body(await request.body())
        mode = _auth_mode(payload)
        if mode == "byok":
            domain = _domain(payload, required=True)
            try:
                check(client_id_from(request), "byok")
            except RateLimited as limited:
                raise HTTPException(
                    status_code=429,
                    detail=str(limited),
                    headers={"Retry-After": str(limited.retry_after)},
                )
            try:
                return audit_public_page(domain)
            except (DomainError, PublicPageError) as exc:
                raise HTTPException(status_code=422, detail=str(exc))
            except HTTPException:
                raise
            except Exception:
                log.exception("public page check failed")
                raise HTTPException(
                    status_code=502,
                    detail="The page could not be read. Nothing was written. Try again in a minute.",
                )

        if config.WEBHOOK_SECRET and x_webhook_secret != config.WEBHOOK_SECRET:
            raise HTTPException(status_code=401, detail="invalid access key")
        domain = _domain(payload, required=False)
        try:
            check(client_id_from(request), "owner")
        except RateLimited as limited:
            raise HTTPException(
                status_code=429,
                detail=str(limited),
                headers={"Retry-After": str(limited.retry_after)},
            )
        dry_run = _dry_run(payload)
        limit = _limit(payload)
        try:
            return run(dry_run=dry_run, limit=limit, domain=domain or None)
        except HTTPException:
            raise
        except Exception:
            log.exception("demo run failed")
            raise HTTPException(
                status_code=502,
                detail="The run failed before it could finish. Nothing further was written. Try again in a minute.",
            )

    @application.get("/", response_class=HTMLResponse)
    def page():
        return render_index()

    @application.exception_handler(StarletteHTTPException)
    async def html_aware_http_exception_handler(request: Request, exc: StarletteHTTPException):
        # Browser navigations get a page. API clients keep the JSON body,
        # including 401/429 from the access key and rate limiter.
        if exc.status_code == 404 and _wants_html(request):
            return HTMLResponse(render_not_found(), status_code=404)
        return await http_exception_handler(request, exc)

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001)
