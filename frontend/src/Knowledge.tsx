import { ArrowRight, BookOpen, CheckCircle2, Code2, Gauge, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";
import { LoopInfographic, RetryInfographic, prefersReducedMotion } from "./RunTimeline";

export const CODE_TABS: [string, string][] = [
  ["graph", "LangGraph wiring: nodes and gated edges"],
  ["plan", "Planner agent: guards, cancellation and budgets"],
  ["validate", "Validator: model output is untrusted"],
  ["policy", "Authorization gate: deny by default"],
  ["act", "Executor: timeouts, retries and unknown outcomes"],
  ["verify", "Verifier: contracts, screening and evidence"],
  ["runner", "Run execution, deadline guard and persistence"],
  ["budget", "Budget arithmetic (pure functions)"],
  ["state_machine", "Explicit run and phase transitions"],
  ["store", "Tenant-scoped persistence"],
  ["tools", "Tool registry (one file per tool)"],
  ["api", "HTTP routes, roles and error envelope"],
];

export function Architecture() {
  return <div className="architecture" aria-label="Validate, authorize, act within budgets, verify, record">
    {[["01", "Propose", "Planner returns JSON only"], ["02", "Validate", "Schema and identity fields"],
      ["03", "Authorize", "Role, registry, key"], ["04", "Act & verify", "Budgets, retries, evidence"]].map(
      ([number, title, caption], index) => <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
      </div>)}
  </div>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  const animate = !prefersReducedMotion();
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P03</span>
      <h1>{page}</h1><p>Explicit states and budgets, the gates between them, and what the runtime refuses to guess.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">THEME / RUNTIME</span>
        <h2>Every run stops for a reason.<br />Nothing is guessed.</h2>
        <p>A model proposes; the runtime decides. Each step is gated, budgeted and recorded, and each run ends with a machine-readable termination reason.</p></div>
        <Gauge size={100} strokeWidth={1} /></article>
      <LoopInfographic animate={animate} />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Explicit states</h2>
          <p>Runs move queued to running to completed or failed. Phases move through a fixed table, so an illegal jump raises an error instead of running a tool.</p></article>
        <article className="card"><Layers className="teal" /><h2>Budgets, not hope</h2>
          <p>Steps, tool calls, tokens, retries and the deadline are all capped. The guard checks the budget before spending, not after.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Model output is untrusted</h2>
          <p>Identity fields in a proposal are rejected. Tenant and role come from the credential. Instructions inside retrieved text are flagged and ignored.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest outcomes</h2>
          <p>A lost response to a side effect is reported as unknown_outcome unless a retry with the same key confirms it. The runtime does not claim success it cannot prove.</p></article>
      </div>
      <RetryInfographic />
      <Architecture />
      <div className="card scenario-note"><Gauge className="teal" /><div><h2>Replay the scenarios</h2>
        <p>Each versioned scenario replays a fixed plan with fixed faults and should end with a known reason. Run the scenario regression in eval/ to compare them.</p></div></div>
    </>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend source files, read from the API container. Configuration and secrets are never exposed.</p></div></div>
      <div className="tabs" role="tablist">{CODE_TABS.map(([name]) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}</button>)}</div>
      <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
