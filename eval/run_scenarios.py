"""Scenario regression and load check against a running API (stdlib only).

Usage:
  P03_API_URL=http://127.0.0.1:8000 P03_API_KEY=<operator key> python eval/run_scenarios.py
  add --load N --concurrency C to also run N identical happy-path runs with C in flight.

Writes eval/results.json. Each scenario must end with the reason its catalogue entry declares.
"""

import argparse
import concurrent.futures
import json
import os
import statistics
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path

OUT = Path(__file__).with_name("results.json")
TENANT = os.getenv("P03_TENANT", "learning-lab")
CALLER = os.getenv("P03_CALLER", "local-operator")


def call(base: str, key: str, method: str, path: str, body: dict | None = None, headers: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method, headers={
        "X-API-Key": key, "Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def wait(base: str, key: str, run_id: str, timeout: float = 60) -> dict:
    end = time.monotonic() + timeout
    while True:
        _, run = call(base, key, "GET", f"/api/v1/runs/{run_id}")
        if run["status"] in {"completed", "failed"}:
            return run
        if time.monotonic() > end:
            raise TimeoutError(run_id)
        time.sleep(0.1)


def run_body(scenario: str, **overrides) -> dict:
    return {"tenant_id": TENANT, "caller_id": CALLER, "purpose": "Scenario regression run",
            "task": "How is annual leave accrued?", "scenario": scenario, **overrides}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--load", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    base = os.getenv("P03_API_URL", "http://127.0.0.1:8000")
    key = os.environ["P03_API_KEY"]

    _, catalogue = call(base, key, "GET", "/api/v1/scenarios")
    results = []
    for item in catalogue:
        overrides = {"max_retries": 2}
        if item["name"] == "unknown-outcome":
            overrides["max_retries"] = 0
        if item["name"] == "long-running":
            overrides.update(step_budget=20, tool_call_budget=10, deadline_seconds=20)
        if item["name"] == "deadline-exceeded":
            overrides["deadline_seconds"] = 1.0
        if item["name"] == "slow-dependency":
            overrides["max_retries"] = 1
        headers = {"Idempotency-Key": f"eval-{item['name']}-{uuid.uuid4().hex[:8]}"} if item["name"] in {
            "notify-with-key", "unknown-outcome", "commit-retry-dedup"} else None
        status, created = call(base, key, "POST", "/api/v1/runs", run_body(item["name"], **overrides), headers)
        if item["name"] == "long-running" and status == 202:
            time.sleep(1.0)
            call(base, key, "POST", f"/api/v1/runs/{created['id']}/cancel")
        run = wait(base, key, created["id"]) if status == 202 else {"termination_reason": f"http {status}"}
        results.append({"scenario": item["name"], "expected": item["expected_reason"],
                        "observed": run.get("termination_reason"), "error_code": run.get("error_code"),
                        "pass": run.get("termination_reason") == item["expected_reason"]})

    load = None
    if args.load:
        latencies: list[float] = []
        started = time.monotonic()

        def one(_: int) -> float:
            began = time.monotonic()
            _, created = call(base, key, "POST", "/api/v1/runs", run_body("happy-path"))
            wait(base, key, created["id"])
            return (time.monotonic() - began) * 1000

        with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            latencies = list(pool.map(one, range(args.load)))
        elapsed = time.monotonic() - started
        ordered = sorted(latencies)
        load = {"runs": args.load, "concurrency": args.concurrency, "scenario": "happy-path",
                "throughput_runs_per_s": round(args.load / elapsed, 2),
                "p50_ms": round(statistics.median(ordered), 1),
                "p95_ms": round(ordered[max(0, int(0.95 * len(ordered)) - 1)], 1),
                "p99_ms": round(ordered[max(0, int(0.99 * len(ordered)) - 1)], 1)}

    report = {"generated_at": datetime.now(UTC).isoformat(), "catalogue_size": len(catalogue),
              "passed": sum(1 for r in results if r["pass"]), "total": len(results),
              "scenarios": results, "load": load, "api": base}
    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{report['passed']}/{report['total']} scenarios matched their expected reason")
    if load:
        print(f"load: {load}")


if __name__ == "__main__":
    main()
