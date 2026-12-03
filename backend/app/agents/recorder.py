"""Writes spans and audit events for one run. Spans are persisted (for in-app traces) and emitted to OpenTelemetry."""

import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from ..store import RunStore
from ..telemetry import tracer


class RunRecorder:
    def __init__(self, store: RunStore, run_id: str, trace_id: str):
        self.store = store
        self.run_id = run_id
        self.trace_id = trace_id
        self.root_span_id: str | None = None
        self.seq = 0
        self.audit_seq = 0

    async def span(
        self,
        name: str,
        kind: str,
        status: str,
        started: float,
        attributes: dict[str, Any] | None = None,
        parent: str | None = None,
    ) -> str:
        self.seq += 1
        span_id = secrets.token_hex(8)
        duration_ms = int((time.monotonic() - started) * 1000)
        attributes = attributes or {}
        otel_span = tracer.start_span(name, attributes={**{str(k): str(v) for k, v in attributes.items()}, "run.id": self.run_id})
        otel_span.set_attribute("span.status", status)
        otel_span.end()
        await self.store.add_span(
            self.run_id,
            {
                "span_id": span_id,
                "parent_span_id": parent or self.root_span_id,
                "seq": self.seq,
                "name": name,
                "kind": kind,
                "status": status,
                "started_at": datetime.now(UTC) - timedelta(milliseconds=duration_ms),
                "duration_ms": duration_ms,
                "attributes": attributes,
            },
        )
        return span_id

    async def audit(self, action: str, actor: str, resource: str, policy_version: str, outcome: str) -> None:
        self.audit_seq += 1
        await self.store.add_audit(
            self.run_id,
            {
                "seq": self.audit_seq,
                "action": action,
                "actor": actor,
                "resource": resource,
                "policy_version": policy_version,
                "outcome": outcome,
                "created_at": datetime.now(UTC),
            },
        )
