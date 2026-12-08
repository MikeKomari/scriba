import Link from "next/link";
import { ErrorNote } from "@/components/bits";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { Delivery, SystemInfo } from "@/lib/types";

export const metadata = { title: "Exports · Scriba" };

export default async function Exports({ searchParams }: { searchParams: Promise<{ since?: string; until?: string }> }) {
  const sp = await searchParams;
  const since = sp.since ?? new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 10);
  const until = sp.until ?? "";
  let deliveries: Delivery[], sys: SystemInfo;
  try {
    [deliveries, sys] = await Promise.all([
      api<{ items: Delivery[] }>("/v1/webhook-deliveries?limit=50").then((r) => r.items),
      api<SystemInfo>("/v1/system"),
    ]);
  } catch (e) {
    return <ErrorNote error={e} />;
  }
  const qs = new URLSearchParams({ since: `${since}T00:00:00Z` });
  if (until) qs.set("until", `${until}T23:59:59Z`);
  return (
    <>
      <div className="page-head">
        <h1>Exports</h1>
      </div>
      <section>
        <h2>Approved invoices</h2>
        <form className="inline" method="get">
          <label className="field compact">
            <span>Approved from</span>
            <input type="date" name="since" defaultValue={since} required />
          </label>
          <label className="field compact">
            <span>To (optional)</span>
            <input type="date" name="until" defaultValue={until} />
          </label>
          <button className="btn">Set range</button>
        </form>
        <p className="actions">
          <a className="btn primary" href={`/api/v1/exports?${qs}&format=csv`} download="scriba-export.csv">
            Download CSV
          </a>
          <a className="btn" href={`/api/v1/exports?${qs}&format=json`} download="scriba-export.json">
            Download JSON
          </a>
        </p>
        <p className="muted small">
          CSV has one row per line item. Downloading marks the included invoices as exported.
        </p>
      </section>

      <section>
        <h2>Corrections as test cases</h2>
        <p>
          <a className="btn" href="/api/v1/corrections/mensura" download="scriba-corrections.mensura.json">
            Download Mensura suite
          </a>
        </p>
      </section>

      <section>
        <h2>Delivery log</h2>
        <p className="muted small">
          Webhook {sys.webhook_configured ? "on" : "off (set WEBHOOK_URL and WEBHOOK_SECRET)"} · Catena{" "}
          {sys.catena_enabled ? "on" : "off"}
        </p>
        {deliveries.length === 0 ? (
          <p className="empty">No deliveries yet.</p>
        ) : (
          <table className="list">
            <thead>
              <tr>
                <th>When</th>
                <th>Target</th>
                <th>Document</th>
                <th className="num">Attempt</th>
                <th>Result</th>
                <th>Event state</th>
              </tr>
            </thead>
            <tbody>
              {deliveries.map((d, i) => (
                <tr key={i}>
                  <td className="nowrap">{dateTime(d.at)}</td>
                  <td>{d.target}</td>
                  <td>
                    <Link href={`/documents/${d.document_id}`}>{d.document_id.slice(0, 8)}</Link>
                  </td>
                  <td className="num">{d.attempt}</td>
                  <td>{d.status_code ?? d.error ?? "—"}</td>
                  <td className={d.state === "dead" ? "error" : undefined}>{d.state}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
