import { useMemo } from "react";
import { KIND_LABELS, TIMELINE_LANES, budgetMeters, formatMs, formatStatus, layoutSpans } from "./logic";
import type { Meter } from "./logic";
import type { Run, Span } from "./types";

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Lanes = graph phases. Each finished span is a bar on a shared time axis; running spans pulse. */
export function RunTimeline({ spans, active }: { spans: Span[]; active: boolean }) {
  const laid = useMemo(() => layoutSpans(spans), [spans]);
  return <div className="timeline" role="img" aria-label={`Run timeline with ${spans.length} recorded spans`}>
    {TIMELINE_LANES.map((kind) => {
      const lane = laid.filter((item) => item.span.kind === kind);
      return <div className="lane" key={kind} data-lane={kind}>
        <span className="lane-label">{KIND_LABELS[kind]}</span>
        <div className="lane-track">
          {lane.length === 0 && <span className="lane-empty" aria-hidden="true" />}
          {lane.map(({ span, leftPct, widthPct }) => <span key={span.span_id}
            className={`bar bar-${span.status} ${active && span.status === "ok" && span.kind === "tool" ? "bar-live" : ""}`}
            data-status={span.status} data-span={span.name} title={`${span.name}: ${span.status}, ${formatMs(span.duration_ms)}`}
            style={{ left: `${leftPct}%`, width: `${widthPct}%` }} />)}
        </div>
      </div>;
    })}
    <p className="timeline-legend">{active ? "Live: spans appear as each node finishes." : "Finished run. Hover a bar for its span."}</p>
  </div>;
}

export function BudgetPanel({ run, active }: { run: Run; active: boolean }) {
  const meters = budgetMeters(run, active);
  return <div className="budget-panel" aria-label="Budget meters">{meters.map((meter) => <Gauge key={meter.key} meter={meter} />)}</div>;
}

function Gauge({ meter }: { meter: Meter }) {
  const display = meter.key === "deadline" ? `${formatMs(meter.used)} of ${formatMs(meter.limit)}`
    : `${meter.used} of ${meter.limit} ${meter.unit}`;
  return <div className={`gauge gauge-${meter.tone}`} data-meter={meter.key}>
    <div className="gauge-head"><span>{meter.label}</span><strong>{display}</strong></div>
    <div className="gauge-track" role="meter" aria-label={meter.label} aria-valuemin={0} aria-valuemax={meter.limit}
      aria-valuenow={meter.used}><span style={{ width: `${Math.round(meter.ratio * 100)}%` }} /></div>
  </div>;
}

export function TraceWaterfall({ spans }: { spans: Span[] }) {
  const laid = layoutSpans(spans);
  if (spans.length === 0) return <p className="muted">No spans yet. The trace fills in as each node finishes.</p>;
  return <table className="trace-table"><thead><tr><th>#</th><th>Span</th><th>Kind</th><th>Status</th><th>Timing</th></tr></thead>
    <tbody>{laid.map(({ span, leftPct, widthPct }) => <tr key={span.span_id} data-span-row={span.name}>
      <td>{span.seq}</td>
      <td><code>{span.name}</code>{span.parent_span_id && <small>child of {span.parent_span_id.slice(0, 6)}</small>}</td>
      <td>{KIND_LABELS[span.kind]}</td>
      <td><span className={`span-status span-${span.status}`}>{formatStatus(span.status)}</span></td>
      <td><div className="waterfall"><span style={{ left: `${leftPct}%`, width: `${widthPct}%` }} /></div>
        <small>{formatMs(span.offset_ms)} + {formatMs(span.duration_ms)}</small></td>
    </tr>)}</tbody></table>;
}

/** Inline SVG: the agent loop. A dot travels the loop while the run is active (static under reduced motion). */
export function LoopInfographic({ animate }: { animate: boolean }) {
  const nodes = ["Plan", "Validate", "Authorize", "Act", "Verify", "Finish"];
  const xs = [70, 230, 390, 550, 710, 850];
  return <figure className="infographic" aria-label="Agent loop: plan, validate, authorize, act, verify, finish">
    <svg viewBox="0 0 920 170" role="img" aria-labelledby="loop-title">
      <title id="loop-title">Bounded agent loop with explicit gates</title>
      <path d="M 70 70 L 850 70" className="loop-rail" />
      {nodes.map((label, index) => <g key={label} className="loop-node" style={{ animationDelay: `${index * 0.1}s` }}>
        <circle cx={xs[index]} cy={70} r={34} />
        <text x={xs[index]} y={75} textAnchor="middle">{label}</text>
      </g>)}
      <text x={460} y={138} textAnchor="middle" className="infographic-caption">
        Verify returns to Plan until the answer is backed by evidence. Every gate can end the run with a reason.
      </text>
      {animate && <circle r={7} className="loop-dot"><animateMotion dur="6s" repeatCount="indefinite"
        path="M 70 70 L 850 70" /></circle>}
    </svg>
  </figure>;
}

/** Inline SVG: retries with backoff and the per-attempt timeout, drawn to scale. */
export function RetryInfographic() {
  return <figure className="infographic" aria-label="Retries: attempts with timeouts and exponential backoff">
    <svg viewBox="0 0 920 160" role="img" aria-labelledby="retry-title">
      <title id="retry-title">Attempts, timeouts and backoff</title>
      {[0, 1, 2].map((attempt) => <g key={attempt}>
        <rect x={40 + attempt * 290} y={30} width={200} height={40} rx={8} className="attempt-box" />
        <text x={140 + attempt * 290} y={55} textAnchor="middle">Attempt {attempt + 1}</text>
        {attempt < 2 && <rect x={240 + attempt * 290} y={45} width={{ 0: 50, 1: 100, 2: 0 }[attempt]} height={10} rx={4} className="backoff-box" />}
      </g>)}
      <text x={40} y={110} className="infographic-caption">Each attempt has its own timeout, capped by the run deadline.</text>
      <text x={40} y={130} className="infographic-caption">Backoff doubles. When retries run out, the reason says why (DEPENDENCY_TIMEOUT or DEPENDENCY_UNAVAILABLE).</text>
    </svg>
  </figure>;
}
