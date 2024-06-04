"""Fake Jira Service Management Alerts API v2 server for offline & Playwright tests (Task 10.4)."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


class AlertCreateBody(BaseModel):
    message: str
    alias: str
    priority: str = "P3"
    tags: list[str] = []
    details: dict[str, str] = {}


class CloseBody(BaseModel):
    note: str = ""


class AcceptBody(BaseModel):
    accepted_by: str = "You"


def create_fake_alert_app() -> FastAPI:
    app = FastAPI(title="Fake JSM Alert Server")
    alerts: dict[str, dict[str, object]] = {}
    events_log: list[dict[str, object]] = []

    @app.post("/v2/alerts", status_code=202)
    def create_or_update(body: AlertCreateBody) -> dict[str, object]:
        existing = alerts.get(body.alias)
        if existing is None:
            record: dict[str, object] = {
                "alias": body.alias,
                "message": body.message,
                "priority": body.priority,
                "tags": body.tags,
                "details": body.details,
                "status": "open",
                "accepted_by": None,
                "updates": 1,
            }
            alerts[body.alias] = record
        else:
            existing["message"] = body.message
            existing["priority"] = body.priority
            existing["tags"] = body.tags
            existing["details"] = body.details
            existing["updates"] = int(existing.get("updates", 1)) + 1  # type: ignore[arg-type]
            record = existing
        events_log.append({"action": "create", "alias": body.alias, "priority": body.priority})
        return {"result": "queued", "alias": body.alias, "updates": record["updates"]}

    @app.get("/v2/alerts/{alias}")
    def get_alert(alias: str) -> dict[str, object]:
        rec = alerts.get(alias)
        if rec is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        return rec

    @app.post("/v2/alerts/{alias}/accept")
    def accept_alert(alias: str, body: AcceptBody) -> dict[str, object]:
        rec = alerts.get(alias)
        if rec is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        rec["accepted_by"] = body.accepted_by
        return rec

    @app.post("/v2/alerts/{alias}/close")
    def close_alert(alias: str, _body: CloseBody) -> dict[str, object]:
        rec = alerts.get(alias)
        if rec is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        rec["status"] = "closed"
        events_log.append({"action": "close", "alias": alias})
        return rec

    @app.get("/test/alerts")
    def list_all() -> dict[str, object]:
        return {"alerts": list(alerts.values()), "events_log": events_log}

    return app


app = create_fake_alert_app()
