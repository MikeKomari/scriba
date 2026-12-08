import { money } from "@/lib/format";
import type { TraceStep } from "@/lib/types";

function show(v: unknown): string {
  if (v === null || v === undefined) return "—";
  return typeof v === "string" ? v : JSON.stringify(v, null, 2);
}

export function Trace({ steps }: { steps: TraceStep[] }) {
  if (!steps.length) return <p className="muted">No trace yet.</p>;
  const tokens = steps.reduce((n, s) => n + s.tokens_in + s.tokens_out, 0);
  const ms = steps.reduce((n, s) => n + s.latency_ms, 0);
  return (
    <>
      <p className="muted">
        {steps.length} steps · {(ms / 1000).toFixed(1)} s · {tokens} tokens
      </p>
      <ol className="trace">
        {steps.map((s) => (
          <li key={s.seq} className={s.error ? "has-error" : undefined}>
            <details>
              <summary>
                <span className="kind">{s.kind.replace("_", " ")}</span> {s.name}
                <span className="meta">
                  {s.model ? `${s.model} · ` : ""}
                  {s.latency_ms} ms
                  {s.tokens_in + s.tokens_out ? ` · ${s.tokens_in}/${s.tokens_out} tok` : ""}
                  {s.cost_usd ? ` · ${money(s.cost_usd, "USD")}` : ""}
                </span>
              </summary>
              {s.error && <p className="error">Error: {s.error}</p>}
              <div className="io">
                <div>
                  <h4>Input</h4>
                  <pre>{show(s.input)}</pre>
                </div>
                <div>
                  <h4>Output</h4>
                  <pre>{show(s.output)}</pre>
                </div>
              </div>
            </details>
          </li>
        ))}
      </ol>
    </>
  );
}
