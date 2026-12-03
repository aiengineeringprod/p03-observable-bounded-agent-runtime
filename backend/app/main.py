"""FastAPI entry point: authentication, roles, tenant scope, bounded runs, traces and OpenAPI metadata."""

import hashlib
import hmac
import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .agents.runner import RunRunner, tool_catalogue
from .agents.runtime import RuntimeDeps
from .budget import estimate_cost_usd
from .config import Settings
from .contracts import (
    API_VERSION,
    POLICY_VERSION,
    AuditEvent,
    BudgetLimits,
    BudgetUsage,
    CancelResponse,
    ErrorResponse,
    EvidenceRef,
    OpsSummary,
    Principal,
    Role,
    RunCreate,
    RunView,
    ScenarioView,
    SessionView,
    SpanView,
    ToolView,
    TraceView,
    role_at_least,
)
from .db import create_engine_for, database_ready, initialize_schema
from .errors import DomainError
from .fixtures import load_json
from .providers import build_planner
from .store import RunStore
from .telemetry import configure_tracing

logger = logging.getLogger("p03")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
APP_ROOT = Path(__file__).resolve().parent
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Allowlist for the Code Explained page. Nothing outside this map is readable.
CODE_MODULES: dict[str, str] = {
    "graph": "agents/graph.py",
    "plan": "agents/plan.py",
    "validate": "agents/validate.py",
    "policy": "agents/policy.py",
    "act": "agents/act.py",
    "verify": "agents/verify.py",
    "runner": "agents/runner.py",
    "budget": "budget.py",
    "state_machine": "state_machine.py",
    "store": "store.py",
    "tools": "tools/registry.py",
    "api": "main.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
IdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$",
           description="Required for side-effecting tools. A repeated key with the same body returns the same run."),
]


RunId = Annotated[
    str,
    PathParam(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
         description="Run identifier (UUID)."),
]


def require(principal: Principal, minimum: str) -> None:
    if not role_at_least(principal.role, minimum):
        raise DomainError(403, "ROLE_REQUIRED", f"This action requires the {minimum} role")


def same_identity(body_tenant: str, body_caller: str, principal: Principal) -> None:
    if body_tenant != principal.tenant_id or body_caller != principal.caller_id:
        raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential")


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, round(pct / 100 * len(ordered)))
    return round(ordered[rank - 1], 1)


def redact(text: str) -> str:
    return EMAIL.sub("[email]", text)


def to_run_view(row: dict[str, Any], settings: Settings) -> RunView:
    usage = BudgetUsage(**row["usage"])
    cost = estimate_cost_usd(usage.tokens_in, usage.tokens_out, settings.cost_per_1k_tokens_usd)
    return RunView(
        id=row["id"],
        tenant_id=row["tenant_id"],
        caller_id=row["caller_id"],
        purpose=row["purpose"],
        scenario=row["scenario"],
        task_preview=row["task_preview"],
        status=row["status"],
        termination_reason=row["termination_reason"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        answer=row["answer"],
        evidence=[EvidenceRef(**item) for item in row["evidence"]],
        limits=BudgetLimits(**row["limits"]),
        usage=usage,
        estimated_cost_usd=cost,
        idempotency_key=row["idempotency_key"],
        correlation_id=row["correlation_id"],
        trace_id=row["trace_id"],
        cancel_requested=row["cancel_requested"],
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        policy_version=POLICY_VERSION,
    )


def create_app(settings: Settings | None = None, planner: Any | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        engine = create_engine_for(configured.database_url)
        store = RunStore(engine)
        active_planner = planner or build_planner(configured)
        deps = RuntimeDeps(
            settings=configured,
            store=store,
            planner=active_planner,
            tool_names=frozenset(spec["name"] for spec in tool_catalogue()),
        )
        app.state.settings = configured
        app.state.engine = engine
        app.state.store = store
        app.state.runner = RunRunner(deps, max_concurrent=configured.max_concurrent_runs)
        tracing = configure_tracing()
        try:
            await initialize_schema(engine)
            interrupted = await store.reconcile_interrupted()
            if interrupted:
                logger.warning("reconciled_interrupted_runs count=%s", interrupted)
            yield
        finally:
            await app.state.runner.cancel_all()
            await engine.dispose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P03 | Observable Bounded Agent Runtime",
        version="1.0.0",
        description=(
            "Run one bounded agent task with explicit states, step, tool-call, token and deadline budgets, "
            "bounded retries, cancellation and recorded termination reasons. Every request requires X-API-Key; "
            "tenant and caller come from the credential, never from model output. Each run returns a trace "
            "(spans), an audit trail and a machine-readable termination reason. Side-effecting tools require an "
            "Idempotency-Key. Scenario fault injection is a test feature and is disabled in azure mode."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 503)},
        swagger_ui_parameters={"persistAuthorization": False},
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request values: they can contain personal data.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": "1.0.0", "api_version": API_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            if not await database_ready(request.app.state.engine):
                raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready")
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get("/api/v1/session", tags=["Session"], summary="Authenticated identity and runtime mode",
             response_model=SessionView)
    async def session(request: Request, principal: Identity) -> SessionView:
        return SessionView(
            tenant_id=principal.tenant_id, caller_id=principal.caller_id, role=principal.role,
            provider=request.app.state.settings.provider,
            fault_injection=request.app.state.settings.fault_injection, policy_version=POLICY_VERSION,
            api_version=API_VERSION,
        )

    @app.get("/metrics", tags=["Operations"], summary="Steward-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        if principal.role != Role.STEWARD:
            raise DomainError(403, "STEWARD_REQUIRED", "Metrics require a steward identity")
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.get("/api/v1/code/{module}", tags=["Learning"], summary="Allowlisted source for Code Explained")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_ALLOWED", "Module is not on the learning allowlist")
        return {"module": module, "path": f"backend/app/{relative}",
                "source": (APP_ROOT / relative).read_text(encoding="utf-8")}

    @app.get("/api/v1/tools", tags=["Capabilities"], summary="Registered tools and their least-privilege roles",
             response_model=list[ToolView])
    async def tools(principal: Identity) -> list[dict[str, Any]]:
        return tool_catalogue()

    @app.get("/api/v1/scenarios", tags=["Capabilities"],
             summary="Versioned replay scenarios and the termination reason each one should produce",
             response_model=list[ScenarioView])
    async def scenarios(principal: Identity) -> list[dict[str, Any]]:
        catalogue = load_json("scenarios.json")
        return [{"name": name, "description": item["description"],
                 "expected_reason": item["expected_reason"], "step_count": len(item["plan"])}
                for name, item in catalogue["scenarios"].items()]

    @app.post(
        "/api/v1/runs",
        tags=["Runs"],
        summary="Start one bounded run",
        description=(
            "Creates a run and executes it in the background. Returns 202 with status queued. A repeated "
            "Idempotency-Key with the same body returns 200 and the existing run. A repeated key with a different "
            "body returns 409. Side-effecting tools require an Idempotency-Key."
        ),
        status_code=202,
        response_model=RunView,
        responses={200: {"model": RunView, "description": "Idempotent replay of an existing run"},
                   409: {"model": ErrorResponse}},
    )
    async def create_run(
        request: Request,
        response: Response,
        body: RunCreate,
        principal: Identity,
        idempotency_key: IdempotencyKey = None,
    ) -> RunView:
        require(principal, "operator")
        same_identity(body.tenant_id, body.caller_id, principal)
        app_state = request.app.state
        catalogue = load_json("scenarios.json")["scenarios"]
        if body.scenario not in catalogue:
            raise DomainError(404, "SCENARIO_NOT_FOUND", "No scenario with that name")
        fingerprint = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True).encode()).hexdigest()
        store: RunStore = app_state.store
        if idempotency_key:
            existing = await store.find_by_idempotency(principal.tenant_id, idempotency_key)
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This key was used with a different request")
                response.status_code = 200
                return to_run_view(existing, app_state.settings)
        runner: RunRunner = app_state.runner
        if runner.active >= runner.max_concurrent:
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many runs are active. Retry after a run finishes.")
        now = datetime.now(UTC)
        run_id = str(uuid4())
        trace_id = uuid4().hex
        limits = BudgetLimits(
            step_budget=body.step_budget, tool_call_budget=body.tool_call_budget,
            token_budget=body.token_budget, deadline_seconds=body.deadline_seconds, max_retries=body.max_retries,
        )
        correlation_id = body.correlation_id or request.state.request_id
        row = {
            "id": run_id, "tenant_id": principal.tenant_id, "caller_id": principal.caller_id,
            "role": principal.role.value, "purpose": body.purpose, "scenario": body.scenario,
            "task_hash": hashlib.sha256(body.task.encode()).hexdigest(),
            "task_preview": redact(body.task)[:120], "status": "queued",
            "limits": limits.model_dump(), "usage": BudgetUsage().model_dump(), "evidence": [],
            "idempotency_key": idempotency_key, "fingerprint": fingerprint,
            "correlation_id": correlation_id, "trace_id": trace_id, "created_at": now, "updated_at": now,
        }
        try:
            await store.insert_run(row)
        except IntegrityError as exc:
            existing = await store.find_by_idempotency(principal.tenant_id, idempotency_key or "")
            if existing and existing["fingerprint"] == fingerprint:
                response.status_code = 200
                return to_run_view(existing, app_state.settings)
            raise DomainError(409, "IDEMPOTENCY_CONFLICT", "This key was used with a different request") from exc
        faults = catalogue[body.scenario]["faults"] if app_state.settings.fault_injection else []
        try:
            runner.submit(row, body.task, catalogue[body.scenario], faults)
        except DomainError:
            await store.update_run(run_id, status="failed", termination_reason="internal_failure",
                                   error_code="CAPACITY_EXHAUSTED", finished_at=datetime.now(UTC))
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many runs are active. Retry after a run finishes.")
        created = await store.get_run(principal.tenant_id, run_id)
        return to_run_view(created or row, app_state.settings)

    @app.get("/api/v1/runs", tags=["Runs"], summary="List this tenant's recent runs", response_model=list[RunView])
    async def list_runs(request: Request, principal: Identity, limit: int = 20) -> list[RunView]:
        rows = await request.app.state.store.list_runs(principal.tenant_id, min(max(limit, 1), 100))
        return [to_run_view(row, request.app.state.settings) for row in rows]

    async def tenant_run(request: Request, principal: Principal, run_id: str) -> dict[str, Any]:
        row = await request.app.state.store.get_run(principal.tenant_id, run_id)
        if row is None:  # another tenant's run is indistinguishable from a missing one
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that id in this tenant")
        return row

    @app.get("/api/v1/runs/{run_id}", tags=["Runs"], summary="Get one run: status, reason, budgets and evidence",
             response_model=RunView)
    async def get_run(request: Request, run_id: RunId, principal: Identity) -> RunView:
        row = await tenant_run(request, principal, run_id)
        return to_run_view(row, request.app.state.settings)

    @app.get("/api/v1/runs/{run_id}/trace", tags=["Runs"], summary="Spans for one run (trace view)",
             response_model=TraceView)
    async def get_trace(request: Request, run_id: RunId, principal: Identity) -> TraceView:
        row = await tenant_run(request, principal, run_id)
        spans = await request.app.state.store.list_spans(run_id)
        origin = row["created_at"]
        views = [
            SpanView(
                span_id=span["span_id"], parent_span_id=span["parent_span_id"], seq=span["seq"],
                name=span["name"], kind=span["kind"], status=span["status"],
                offset_ms=max(0, int((span["started_at"] - origin).total_seconds() * 1000)),
                duration_ms=span["duration_ms"], attributes=span["attributes"],
            )
            for span in spans
        ]
        return TraceView(run_id=run_id, trace_id=row["trace_id"], spans=views)

    @app.get("/api/v1/runs/{run_id}/audit", tags=["Runs"], summary="Audit events for one run",
             response_model=list[AuditEvent])
    async def get_audit(request: Request, run_id: RunId, principal: Identity) -> list[dict[str, Any]]:
        await tenant_run(request, principal, run_id)
        return await request.app.state.store.list_audit(run_id)

    @app.post("/api/v1/runs/{run_id}/cancel", tags=["Runs"], status_code=202,
              summary="Request cancellation at the next safe checkpoint", response_model=CancelResponse)
    async def cancel_run(request: Request, run_id: RunId, principal: Identity) -> CancelResponse:
        require(principal, "operator")
        row = await tenant_run(request, principal, run_id)
        if row["status"] in {"completed", "failed"}:
            raise DomainError(409, "RUN_TERMINAL", "The run has already finished")
        updated = await request.app.state.store.request_cancel(principal.tenant_id, run_id)
        return CancelResponse(run_id=run_id, cancel_requested=True, status=(updated or row)["status"])

    @app.get("/api/v1/ops/summary", tags=["Operations"], summary="Tenant operational summary over 24 hours",
             response_model=OpsSummary)
    async def ops_summary(request: Request, principal: Identity) -> OpsSummary:
        store: RunStore = request.app.state.store
        rows = await store.runs_since(principal.tenant_id, hours=24)
        reasons: dict[str, int] = {}
        durations: list[float] = []
        totals = {"tool_calls": 0, "retries": 0, "injection_flags": 0, "tokens": 0}
        cost = 0.0
        for row in rows:
            usage = BudgetUsage(**row["usage"])
            totals["tool_calls"] += usage.tool_calls
            totals["retries"] += usage.retries
            totals["injection_flags"] += usage.injection_flags
            totals["tokens"] += usage.tokens_in + usage.tokens_out
            cost += row.get("estimated_cost_usd") or 0.0
            reason = row["termination_reason"]
            if reason:
                reasons[reason] = reasons.get(reason, 0) + 1
                if row["started_at"] and row["finished_at"]:
                    durations.append((row["finished_at"] - row["started_at"]).total_seconds() * 1000)
        return OpsSummary(
            window="24h", runs_total=len(rows),
            runs_running=sum(1 for row in rows if row["status"] in {"queued", "running"}),
            by_reason=reasons,
            latency_ms={"p50": percentile(durations, 50), "p95": percentile(durations, 95),
                        "p99": percentile(durations, 99)},
            tool_calls=totals["tool_calls"], tool_retries=totals["retries"],
            policy_denials=await store.audit_denials_since(principal.tenant_id, hours=24),
            injection_flags=totals["injection_flags"], tokens_total=totals["tokens"],
            estimated_cost_usd=round(cost, 6),
        )

    return app


# Module-level ASGI app for uvicorn app.main:app (settings come from the environment at startup).
app = create_app()
