import { ErrorNote } from "@/components/bits";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import type { SystemInfo, Vendor } from "@/lib/types";
import { VendorUpload } from "./vendors";

export const metadata = { title: "Settings · Scriba" };

export default async function Settings() {
  let sys: SystemInfo, vendors: Vendor[];
  try {
    [sys, vendors] = await Promise.all([
      api<SystemInfo>("/v1/system"),
      api<{ items: Vendor[] }>("/v1/vendors").then((r) => r.items),
    ]);
  } catch (e) {
    return <ErrorNote error={e} />;
  }
  const rows: [string, string][] = [
    ["Model", sys.model_available ? sys.model_name : "Off (no MODEL_API_KEY): OCR and rules only, everything to review"],
    ["Demo mode", sys.demo_mode ? "On" : "Off"],
    ["Uploads today", sys.demo_mode ? `${sys.uploads_today} of ${sys.upload_cap_per_day}` : String(sys.uploads_today)],
    [
      "Model spend today",
      sys.demo_mode
        ? `${money(sys.cost_today_usd, "USD")} of ${money(sys.cost_cap_usd_per_day, "USD")}`
        : money(sys.cost_today_usd, "USD"),
    ],
    ["Upload limits", `${sys.max_upload_mb} MB, ${sys.max_pages} pages`],
    ["ERP webhook", sys.webhook_configured ? "On" : "Off"],
    ["Catena audit", sys.catena_enabled ? "On" : "Off"],
  ];
  return (
    <>
      <div className="page-head">
        <h1>Settings</h1>
      </div>
      <section>
        <h2>System</h2>
        <p className="muted small">Set in environment variables (.env); restart to change.</p>
        <table>
          <tbody>
            {rows.map(([k, v]) => (
              <tr key={k}>
                <th scope="row">{k}</th>
                <td>{v}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section>
        <h2>Vendor list</h2>
        <p className="muted small">
          Used as evidence: a vendor name, NPWP or bank account that differs from this list sends the invoice to review.
        </p>
        <VendorUpload />
        {vendors.length === 0 ? (
          <p className="empty">No vendors yet.</p>
        ) : (
          <table className="list">
            <thead>
              <tr>
                <th>Name</th>
                <th>NPWP</th>
                <th>Bank</th>
                <th>Account</th>
              </tr>
            </thead>
            <tbody>
              {vendors.map((v, i) => (
                <tr key={i}>
                  <td>{v.name}</td>
                  <td className="tabular">{v.npwp ?? "—"}</td>
                  <td>{v.bank_name ?? "—"}</td>
                  <td className="tabular">{v.account_number ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
