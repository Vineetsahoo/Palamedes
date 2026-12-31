"""FastAPI application serving the Palamedes Website, Console, and Simulation API."""

from __future__ import annotations

import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from console.store import ConsoleIncidentView, PalamedesConsoleStore

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"
ASSETS_DIR = REPO_ROOT / "assets"

# The console has no login, so it answers only to local names. This stops DNS rebinding, where an
# attacker's domain points at 127.0.0.1. "testserver" is the name the FastAPI test client uses.
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]
NOT_STORED = "PostgreSQL did not store this change"


class FeedbackRequest(BaseModel):
    feedback: str


class SimulateRequest(BaseModel):
    incident_type: Annotated[str, Field(max_length=8)] = "M1"
    severity: Literal["easy", "medium", "hard"] = "medium"
    seed: Annotated[int, Field(ge=0, lt=2**32)] = 7
    es_down: bool = False


class AcceptRequest(BaseModel):
    accepted_by: Annotated[str, Field(min_length=1, max_length=100)] = "You"


def _is_from_another_site(request: Request) -> bool:
    """Browsers add these headers to requests that a page makes; curl and scripts send neither."""
    if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return True
    origin = request.headers.get("origin")
    return origin is not None and urlsplit(origin).netloc != request.headers.get("host")


def _security_headers(nonce: str) -> dict[str, str]:
    policy = (
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
    return {
        "Content-Security-Policy": "; ".join(policy),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
    }


def create_app(repo_root: Path = REPO_ROOT) -> FastAPI:
    """Create the FastAPI app serving the interactive website and Palamedes Console."""
    app = FastAPI(
        title="Palamedes Console & Website",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    store = PalamedesConsoleStore(repo_root=repo_root)
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    if ASSETS_DIR.exists():
        app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")

    app.state.store = store

    @app.middleware("http")
    async def protect_browser(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.csp_nonce = secrets.token_urlsafe(16)
        response: Response
        if request.method not in ("GET", "HEAD", "OPTIONS") and _is_from_another_site(request):
            response = JSONResponse({"detail": "Request came from another website"}, 403)
        else:
            response = await call_next(request)
        response.headers.update(_security_headers(request.state.csp_nonce))
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

    def find_incident(incident_id: str) -> ConsoleIncidentView:
        store.refresh()
        inc = store.incidents.get(incident_id)
        if inc is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        return inc

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": "1.0.0"}

    @app.get("/", response_class=HTMLResponse)
    def website_home(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="website.html",
            context={
                "incidents": list(store.incidents.values()),
                "main_incident": store.incidents.get("inc-m1-seed7"),
            },
        )

    @app.get("/incidents", response_class=HTMLResponse)
    def console_incidents(request: Request, verdict: str | None = None) -> HTMLResponse:
        store.refresh()
        items = list(store.incidents.values())
        if verdict:
            items = [i for i in items if verdict in i.verdict]
        return templates.TemplateResponse(
            request=request,
            name="incidents.html",
            context={"incidents": items, "filter_verdict": verdict or ""},
        )

    @app.get("/incidents/{incident_id}", response_class=HTMLResponse)
    def console_incident_detail(request: Request, incident_id: str) -> HTMLResponse:
        inc = find_incident(incident_id)
        return templates.TemplateResponse(
            request=request,
            name="incident_detail.html",
            context={"incident": inc},
        )

    @app.get("/incidents/{incident_id}/repair", response_class=HTMLResponse)
    def console_repair(request: Request, incident_id: str) -> HTMLResponse:
        inc = find_incident(incident_id)
        if inc.repair is None:
            raise HTTPException(status_code=404, detail="Repair proposal not found for incident")
        return templates.TemplateResponse(
            request=request,
            name="repair.html",
            context={"incident": inc, "repair": inc.repair},
        )

    @app.get("/system", response_class=HTMLResponse)
    def console_system(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="system.html",
            context={"lanes": store.system_lanes(), "es_down": store.es_down},
        )

    # ---- JSON APIs for live polling & interactive lab ----

    @app.get("/api/incidents")
    def api_list_incidents() -> list[dict[str, Any]]:
        store.refresh()
        return [
            {
                "incident_id": i.incident_id,
                "verdict": i.verdict,
                "verdict_display": i.verdict_display,
                "stage": i.stage,
                "priority": i.priority,
                "opened_at": i.opened_at,
                "closed_at": i.closed_at,
                "accepted_by": i.accepted_by,
            }
            for i in store.incidents.values()
        ]

    @app.get("/api/incidents/{incident_id}")
    def api_get_incident(incident_id: str) -> dict[str, Any]:
        inc = find_incident(incident_id)
        return {
            "incident_id": inc.incident_id,
            "verdict": inc.verdict,
            "verdict_display": inc.verdict_display,
            "possible_attack": inc.possible_attack,
            "stage": inc.stage,
            "stage_line": inc.stage_line,
            "alert_status_text": inc.alert_status_text,
            "accepted_by": inc.accepted_by,
            "closed_at": inc.closed_at,
            "feedback": inc.feedback,
            "reasons": inc.reasons,
            "failing_steps": inc.failing_steps,
        }

    @app.post("/api/incidents/{incident_id}/feedback")
    def api_feedback(incident_id: str, body: FeedbackRequest) -> dict[str, str]:
        inc = find_incident(incident_id)
        if body.feedback not in ("right", "wrong"):
            raise HTTPException(status_code=400, detail="Feedback must be right or wrong")
        if not store.persist_feedback(incident_id, body.feedback):
            raise HTTPException(status_code=503, detail=NOT_STORED)
        inc.feedback = body.feedback
        return {"status": "ok", "feedback": body.feedback}

    @app.post("/api/incidents/{incident_id}/accept")
    def api_accept(incident_id: str, body: AcceptRequest) -> dict[str, str]:
        inc = find_incident(incident_id)
        if not store.persist_accept(incident_id, body.accepted_by):
            raise HTTPException(status_code=503, detail=NOT_STORED)
        inc.accepted_by = body.accepted_by
        inc.alert_status_text = f"{inc.priority} alert, sent once. Accepted by {body.accepted_by}."
        return {"status": "ok", "accepted_by": body.accepted_by}

    @app.post("/api/incidents/{incident_id}/close")
    def api_close(incident_id: str) -> dict[str, str]:
        inc = find_incident(incident_id)
        if inc.closed_at is not None:
            return {"status": "closed", "closed_at": inc.closed_at}
        if not store.persist_close(incident_id):
            raise HTTPException(status_code=503, detail=NOT_STORED)
        now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
        inc.closed_at = now_str
        inc.alert_closed = True
        inc.alert_status_text = f"{inc.priority} alert, closed at {now_str}."
        return {"status": "closed", "closed_at": now_str}

    @app.post("/api/incidents/{incident_id}/export-pack")
    def api_export_pack(incident_id: str) -> dict[str, str]:
        find_incident(incident_id)
        try:
            out_path = store.export_pack(incident_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            "status": "exported",
            "path": out_path.parent.relative_to(store.repo_root).as_posix(),
        }

    @app.post("/api/simulate")
    def api_simulate(body: SimulateRequest) -> dict[str, Any]:
        try:
            view = store.simulate_incident(
                incident_type=body.incident_type,
                severity=body.severity,
                seed=body.seed,
                es_down=body.es_down,
            )
        except ValueError as exc:  # unknown recipe or negative seed
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "incident_id": view.incident_id,
            "verdict": view.verdict,
            "verdict_display": view.verdict_display,
            "possible_attack": view.possible_attack,
            "priority": view.priority,
            "reasons": view.reasons,
            "failing_steps": view.failing_steps,
            "summary": view.summary_text,
            "console_url": f"/incidents/{view.incident_id}",
            "repair_url": f"/incidents/{view.incident_id}/repair" if view.repair else None,
        }

    @app.post("/api/system/toggle")
    def api_toggle_component(name: str) -> JSONResponse:
        if name not in store.component_names():
            raise HTTPException(status_code=404, detail="Component not found")
        cur = store.component_overrides.get(name, False)
        store.component_overrides[name] = not cur
        if name == "Elasticsearch":
            store.es_down = not cur
        return JSONResponse({"name": name, "silent": not cur, "lanes": store.system_lanes()})

    return app


app = create_app()
