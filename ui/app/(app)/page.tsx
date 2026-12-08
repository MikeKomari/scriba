import Link from "next/link";
import { ErrorNote } from "@/components/bits";
import { api } from "@/lib/api";
import { FIELD_LABEL, money, STATUS_LABEL } from "@/lib/format";
import type { Stats, Status, SystemInfo } from "@/lib/types";

export const metadata = { title: "Dashboard · Scriba" };

function pct(x: number | null) {
  return x === null ? "—" : `${(x * 100).toFixed(1)}%`;
}

export default async function Dashboard({ searchParams }: { searchParams: Promise<{ from?: string; to?: string }> }) {
  const sp = await searchParams;
  const today = new Date().toISOString().slice(0, 10);
  const monthAgo = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
  const from = sp.from ?? monthAgo;
  const to = sp.to ?? today;
  let stats: Stats, sys: SystemInfo;
  try {
    [stats, sys] = await Promise.all([
      api<Stats>(`/v1/stats?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`),
      api<SystemInfo>("/v1/system"),
    ]);
  } catch (e) {
    return <ErrorNote error={e} />;
  }
  const corrections = Object.entries(stats.corrections_by_field).sort((a, b) => b[1] - a[1]);
  return (
    <>
      <div className="page-head">
        <h1>Dashboard</h1>
        <form className="inline" method="get">
          <label className="field compact">
            <span>From</span>
            <input type="date" name="from" defaultValue={from} />
          </label>
          <label className="field compact">
            <span>To</span>
            <input type="date" name="to" defaultValue={to} />
          </label>
          <button className="btn">Apply</button>
        </form>
      </div>

      <section className="kpis" aria-label="Key numbers">
        <div className="kpi">
          <span>Uploaded</span>
          <strong>{stats.uploaded}</strong>
        </div>
        <div className="kpi">
          <span>Straight-through</span>
          <strong>{pct(stats.straight_through_rate)}</strong>
          <small>auto-approved, of finished documents</small>
        </div>
        <div className="kpi">
          <span>Waiting for review</span>
          <strong>
            <Link href="/review">{stats.review_queue_size}</Link>
          </strong>
          <small>
            {stats.oldest_in_queue_hours === null ? "queue empty" : `oldest ${stats.oldest_in_queue_hours.toFixed(1)} h`}
          </small>
        </div>
        <div className="kpi">
          <span>Mean review time</span>
          <strong>{stats.mean_review_seconds === null ? "—" : `${Math.round(stats.mean_review_seconds)} s`}</strong>
        </div>
        <div className="kpi">
          <span>Model spend</span>
          <strong>{money(stats.model_cost_usd, "USD")}</strong>
          <small>{sys.model_available ? sys.model_name : "model off"}</small>
        </div>
      </section>

      <div className="two-col">
        <section>
          <h2>By status</h2>
          <table>
            <tbody>
              {(Object.keys(STATUS_LABEL) as Status[]).map((s) => (
                <tr key={s}>
                  <td>
                    <Link href={`/documents?status=${s}`}>{STATUS_LABEL[s]}</Link>
                  </td>
                  <td className="num">{stats.by_status[s] ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <section>
          <h2>Most corrected fields</h2>
          {corrections.length === 0 ? (
            <p className="muted">No corrections in this period.</p>
          ) : (
            <table>
              <tbody>
                {corrections.slice(0, 10).map(([f, n]) => (
                  <tr key={f}>
                    <td>{FIELD_LABEL[f] ?? f}</td>
                    <td className="num">{n}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <h2>Health</h2>
          <table>
            <tbody>
              <tr>
                <td>Failed jobs</td>
                <td className="num">{stats.failed_jobs}</td>
              </tr>
              <tr>
                <td>Deliveries pending</td>
                <td className="num">{stats.pending_deliveries}</td>
              </tr>
              <tr>
                <td>Deliveries given up</td>
                <td className="num">{stats.dead_deliveries}</td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>
    </>
  );
}
