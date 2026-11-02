"""PlantPulse v2 decision service - FastAPI app. Phase 3.

Run from the repo root:   uvicorn api.app:app --host 127.0.0.1 --port 8000
Interactive docs:         http://127.0.0.1:8000/docs

Endpoints and protection (CLAUDE.md section 6):
  GET  /health                 open
  GET  /ready                  open      model version, database, reference data
  POST /score                  X-API-Key, rate limited (token bucket)
  GET  /alerts/open            X-API-Key
  POST /admin/reset            X-Admin-Key
  POST /admin/reload-model     X-Admin-Key
  GET  /feedback/{alert_id}    signed token in the link; only SHOWS a page with a button
  POST /feedback               signed token; the button posts here (e-mail link scanners only GET)
  GET  /metrics                Authorization: Bearer <PP_METRICS_TOKEN>
v1 problems fixed here: unauthenticated model API, pickle loading, no input validation.

Startup (lifespan): verify the model manifest and load the bundle (startup ABORTS if this
fails) -> load reference data from the DB (warn and continue if the DB is down) -> warm-start
history and open alerts -> write an audit_log entry.
"""

from __future__ import annotations

import hmac
import html
import logging
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, Form, Header, HTTPException, Query, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field, model_validator

from plantpulse.config import ROOT, db_params, get_secret, load_config, load_env
from plantpulse.db import Database
from plantpulse.features import RefData
from plantpulse.model import ModelBundle, production_dir
from plantpulse.security import ManifestError, verify_feedback_token
from plantpulse.service import DecisionService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
log = logging.getLogger("plantpulse.api")

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


# =============================================================================== settings
@dataclass
class Settings:
    models_dir: Path
    signing_key: bytes
    api_key: str
    admin_key: str
    metrics_token: str
    feedback_key: bytes
    public_url: str
    cfg: dict
    db_params: dict | None = None        # None = run without a database (tests)
    ref_override: RefData | None = None  # tests only: reference data without a database

    @classmethod
    def from_env(cls) -> "Settings":
        load_env()
        return cls(models_dir=ROOT / "models",
                   signing_key=get_secret("PP_MODEL_SIGNING_KEY").encode(),
                   api_key=get_secret("PP_API_KEY"),
                   admin_key=get_secret("PP_ADMIN_KEY"),
                   metrics_token=get_secret("PP_METRICS_TOKEN"),
                   feedback_key=get_secret("PP_FEEDBACK_KEY").encode(),
                   public_url=os.environ.get("PP_API_URL", "http://127.0.0.1:8000"),
                   cfg=load_config(),
                   db_params=db_params("pp_api", "PP_API_PASSWORD"))


# =============================================================================== request models
class Values(BaseModel):
    """Every field must be PRESENT (else 422); null is allowed and is labelled BAD by the gate."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    volt: float | None
    rotate: float | None
    pressure: float | None
    vibration: float | None


class ScoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    asset_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$", examples=["M013"])
    machine_id: int = Field(ge=1, le=9999, examples=[13])
    msg_id: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,64}$", examples=["M013-000001"])
    event_time: datetime = Field(examples=["2015-11-01T06:00:00"])
    values: Values

    @model_validator(mode="after")
    def asset_matches_machine(self):
        if self.asset_id != f"M{self.machine_id:03d}":
            raise ValueError(f"asset_id {self.asset_id!r} does not match machine_id {self.machine_id}")
        return self


# =============================================================================== helpers
class TokenBucket:
    """In-memory rate limit: `rate` requests/second on average, bursts up to `burst`."""

    def __init__(self, rate: float, burst: int):
        self.rate, self.burst = float(rate), float(burst)
        self.tokens, self.last = float(burst), time.monotonic()
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            now = time.monotonic()
            self.tokens = min(self.burst, self.tokens + (now - self.last) * self.rate)
            self.last = now
            if self.tokens >= 1:
                self.tokens -= 1
                return True
            return False


def _same(provided: str | None, expected: str) -> bool:
    """Constant-time comparison (no timing leak of how many characters matched)."""
    return bool(provided) and hmac.compare_digest(provided.encode(), expected.encode())


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(status_code=status, content=(
        "<!doctype html><html><head><meta charset='utf-8'><title>PlantPulse - " + html.escape(title) +
        "</title><style>body{font-family:system-ui,sans-serif;max-width:40rem;margin:3rem auto;padding:0 1rem}"
        "button{font-size:1.1rem;padding:.6rem 1.4rem}</style></head><body><h1>" + html.escape(title) + "</h1>"
        + body + "</body></html>"))


# =============================================================================== app factory
def create_app(settings: Settings | None = None) -> FastAPI:
    registry = CollectorRegistry()
    m_scored = Counter("pp_scored_total", "Readings processed by data-quality status", ["quality"], registry=registry)
    m_rejected = Counter("pp_api_rejected_total", "Requests rejected", ["reason"], registry=registry)
    m_alerts = Counter("pp_alert_events_total", "Alert lifecycle events", ["action"], registry=registry)
    m_seconds = Histogram("pp_score_seconds", "Time to score one reading", registry=registry)
    m_risk = Gauge("pp_failure_risk", "Latest failure risk per machine", ["machine_id"], registry=registry)
    m_model = Gauge("pp_model_info", "Loaded model version (value 1)", ["version"], registry=registry)
    m_flags = Counter("pp_data_quality_flags_total", "Data-quality flags raised", ["flag"], registry=registry)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = settings or Settings.from_env()
        try:
            bundle_dir = production_dir(s.models_dir)
            bundle = ModelBundle.load(bundle_dir, s.signing_key)
        except (ManifestError, FileNotFoundError, KeyError, ValueError) as exc:
            log.critical("MODEL VERIFICATION FAILED - refusing to start: %s", exc)
            raise RuntimeError(f"model verification failed: {exc}") from exc
        log.info("Model verified and loaded: %s (signed manifest OK, %d features, components %s)",
                 bundle.version, len(bundle.features), ", ".join(bundle.components))

        db = Database(s.db_params) if s.db_params else None
        ref = s.ref_override
        if ref is None and db is not None:
            ref = db.load_reference()
        if ref is None:
            log.warning("Reference data NOT loaded (database unavailable) - continuing; machines will be "
                        "flagged UNKNOWN_MACHINE until the service is restarted with the database up")
            ref = RefData(pd.DataFrame(columns=["machine_id", "model", "age"]),
                          pd.DataFrame(columns=["event_time", "machine_id", "comp"]),
                          pd.DataFrame(columns=["event_time", "machine_id", "error_id"]))
        c = ref.counts()
        log.info("Reference data loaded: %d machines, %d maintenance records, %d error records",
                 c["machines"], c["maintenance"], c["errors"])

        service = DecisionService(bundle, ref, s.cfg, s.feedback_key, s.public_url, db=db)
        if s.cfg["api"].get("warm_start") and db is not None:
            ws = service.warm_start()
            log.info("Warm start: %d recent readings, %d open alerts restored from the database",
                     ws["readings"], ws["open_alerts"])
        if db is not None:
            db.audit("api", "startup", {"model_version": bundle.version, "reference": c})
            log.info("Database: %s", "connected (role pp_api)" if db.ping() else "UNAVAILABLE - service continues")
        m_model.labels(version=bundle.version).set(1)

        app.state.s = s
        app.state.service = service
        app.state.db = db
        app.state.bucket = TokenBucket(s.cfg["api"]["rate_limit_per_s"], s.cfg["api"]["rate_limit_burst"])
        log.info("PlantPulse v2 decision service ready")
        yield

    app = FastAPI(title="PlantPulse v2 decision service", version="2.0.0", lifespan=lifespan,
                  description="Data-quality gate -> shared features -> calibrated LightGBM per component -> "
                              "vibration rule layer -> severity -> alert lifecycle -> explainable JSON.")

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(request: Request, exc: RequestValidationError):
        m_rejected.labels(reason="validation").inc()
        return await request_validation_exception_handler(request, exc)

    # ---------------------------------------------------------------- auth dependencies
    def require_api_key(request: Request, x_api_key: str | None = Header(default=None)):
        if not _same(x_api_key, request.app.state.s.api_key):
            m_rejected.labels(reason="api_key").inc()
            raise HTTPException(401, "missing or invalid X-API-Key")

    def require_admin_key(request: Request, x_admin_key: str | None = Header(default=None)):
        if not _same(x_admin_key, request.app.state.s.admin_key):
            m_rejected.labels(reason="admin_key").inc()
            raise HTTPException(401, "missing or invalid X-Admin-Key")

    def rate_limit(request: Request):
        if not request.app.state.bucket.allow():
            m_rejected.labels(reason="rate_limit").inc()
            raise HTTPException(429, "rate limit exceeded")

    # ---------------------------------------------------------------- open endpoints
    @app.get("/health", tags=["status"])
    def health():
        return {"status": "ok"}

    @app.get("/ready", tags=["status"])
    def ready(request: Request):
        svc, db = request.app.state.service, request.app.state.db
        db_ok = db.ping() if db is not None else False
        refc = svc.ref.counts()
        return {"status": "ready" if refc["machines"] > 0 else "degraded", "model_version": svc.bundle.version,
                "db": db_ok, "reference_data": refc}

    # ---------------------------------------------------------------- scoring
    @app.post("/score", tags=["scoring"], dependencies=[Depends(require_api_key), Depends(rate_limit)])
    def score(req: ScoreRequest, request: Request):
        start = time.perf_counter()
        out = request.app.state.service.score(req.model_dump())
        m_seconds.observe(time.perf_counter() - start)
        m_scored.labels(quality=out["data_quality"]["status"]).inc()
        for f in out["data_quality"]["flags"]:
            m_flags.labels(flag=f).inc()
        if out["scored"]:
            m_risk.labels(machine_id=str(out["machine_id"])).set(out["failure_risk"])
        if out["alert"] and out["alert"]["action"] != "none":
            m_alerts.labels(action=out["alert"]["action"]).inc()
        return out

    @app.get("/alerts/open", tags=["alerts"], dependencies=[Depends(require_api_key)])
    def alerts_open(request: Request):
        return request.app.state.service.open_alerts()

    # ---------------------------------------------------------------- admin
    @app.post("/admin/reset", tags=["admin"], dependencies=[Depends(require_admin_key)])
    def admin_reset(request: Request):
        request.app.state.service.reset()
        if request.app.state.db:
            request.app.state.db.audit("admin", "reset", {})
        log.info("State reset by /admin/reset")
        return {"status": "reset"}

    @app.post("/admin/reload-model", tags=["admin"], dependencies=[Depends(require_admin_key)])
    def admin_reload(request: Request):
        s, svc = request.app.state.s, request.app.state.service
        old = svc.bundle.version
        try:
            bundle = ModelBundle.load(production_dir(s.models_dir), s.signing_key)
        except (ManifestError, FileNotFoundError, KeyError, ValueError) as exc:
            log.error("Reload refused, keeping %s: %s", old, exc)
            raise HTTPException(409, f"reload refused, still serving {old}: {exc}")
        svc.reload(bundle)
        m_model.clear()
        m_model.labels(version=bundle.version).set(1)
        if request.app.state.db:
            request.app.state.db.audit("admin", "reload-model", {"from": old, "to": bundle.version})
        log.info("Model reloaded: %s -> %s", old, bundle.version)
        return {"status": "reloaded", "previous": old, "model_version": bundle.version}

    # ---------------------------------------------------------------- feedback (e-mail links)
    def _check_feedback(request: Request, alert_id: str, action: str, token: str | None) -> bool:
        ok = (bool(UUID_RE.match(alert_id)) and action in ("confirm", "dismiss")
              and verify_feedback_token(request.app.state.s.feedback_key, alert_id, action, token))
        if not ok:
            m_rejected.labels(reason="feedback_token").inc()
        return ok

    @app.get("/feedback/{alert_id}", tags=["feedback"], response_class=HTMLResponse)
    def feedback_page(request: Request, alert_id: str, action: str = Query(""), token: str = Query("")):
        if not _check_feedback(request, alert_id, action, token):
            return _page("Invalid link", "<p>This feedback link is not valid.</p>", 403)
        verb = "Confirm this alert (real problem)" if action == "confirm" else "Dismiss this alert (false alarm)"
        e = html.escape
        return _page(verb, (
            f"<p>Alert <code>{e(alert_id)}</code></p>"
            "<form method='post' action='/feedback'>"
            f"<input type='hidden' name='alert_id' value='{e(alert_id)}'>"
            f"<input type='hidden' name='action' value='{e(action)}'>"
            f"<input type='hidden' name='token' value='{e(token)}'>"
            "<p><label>Comment (optional)<br><textarea name='comment' maxlength='500' rows='3' cols='40'>"
            "</textarea></label></p>"
            f"<button type='submit'>{e(verb)}</button></form>"
            "<p><small>Nothing happens until you press the button.</small></p>"))

    @app.post("/feedback", tags=["feedback"], response_class=HTMLResponse)
    def feedback_submit(request: Request, alert_id: str = Form(...), action: str = Form(...),
                        token: str = Form(...), comment: str = Form("", max_length=500)):
        if not _check_feedback(request, alert_id, action, token):
            return _page("Invalid link", "<p>This feedback link is not valid.</p>", 403)
        a = request.app.state.service.feedback(alert_id, action, actor="email-link", comment=comment or None)
        if a is None:
            return _page("Alert not found", "<p>This alert is not known to the running service.</p>", 404)
        if request.app.state.db:
            request.app.state.db.audit("technician", f"feedback:{action}", {"alert_id": alert_id})
        return _page("Thank you", f"<p>Alert for machine {a.machine_id} ({html.escape(a.component)}) is now "
                                  f"<b>{html.escape(a.status)}</b>.</p>")

    # ---------------------------------------------------------------- metrics
    @app.get("/metrics", tags=["status"])
    def metrics(request: Request, authorization: str | None = Header(default=None)):
        token = request.app.state.s.metrics_token
        if not _same(authorization, f"Bearer {token}"):
            m_rejected.labels(reason="metrics_token").inc()
            raise HTTPException(401, "missing or invalid bearer token")
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
