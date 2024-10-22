"""FastAPI application serving the Palamedes Website, Console, and Simulation API."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from console.store import ConsoleIncidentView, PalamedesConsoleStore

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"
ASSETS_DIR = REPO_ROOT / "assets"


class FeedbackRequest(BaseModel):
    feedback: str


class SimulateRequest(BaseModel):
    incident_type: str = "M1"
    severity: Literal["easy", "medium", "hard"] = "medium"
    seed: int = 7
    es_down: bool = False


class AcceptRequest(BaseModel):
    accepted_by: str = "You"


def create_app(repo_root: Path = REPO_ROOT) -> FastAPI:
    """Create the FastAPI app serving the interactive website and Palamedes Console."""
    app = FastAPI(title="Palamedes Console & Website", version="1.0.0")
    store = PalamedesConsoleStore(repo_root=repo_root)
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    if ASSETS_DIR.exists():
        app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")

    app.state.store = store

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
        inc.feedback = body.feedback
        store.persist_feedback(incident_id, body.feedback)
        return {"status": "ok", "feedback": body.feedback}

    @app.post("/api/incidents/{incident_id}/accept")
    def api_accept(incident_id: str, body: AcceptRequest) -> dict[str, str]:
        inc = find_incident(incident_id)
        inc.accepted_by = body.accepted_by
        inc.alert_status_text = f"{inc.priority} alert, sent once. Accepted by {body.accepted_by}."
        store.persist_accept(incident_id, body.accepted_by)
        return {"status": "ok", "accepted_by": body.accepted_by}

    @app.post("/api/incidents/{incident_id}/close")
    def api_close(incident_id: str) -> dict[str, str]:
        inc = find_incident(incident_id)
        now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
        inc.closed_at = now_str
        inc.alert_closed = True
        inc.alert_status_text = f"{inc.priority} alert, closed at {now_str}."
        store.persist_close(incident_id)
        return {"status": "closed", "closed_at": now_str}

    @app.post("/api/incidents/{incident_id}/export-pack")
    def api_export_pack(incident_id: str) -> dict[str, str]:
        find_incident(incident_id)
        try:
            out_path = store.export_pack(incident_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"status": "exported", "path": str(out_path)}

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
        cur = store.component_overrides.get(name, False)
        store.component_overrides[name] = not cur
        if name == "Elasticsearch":
            store.es_down = not cur
        return JSONResponse({"name": name, "silent": not cur, "lanes": store.system_lanes()})

    return app


app = create_app()
