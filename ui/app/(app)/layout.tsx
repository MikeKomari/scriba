import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { LogOut, TriangleAlert } from "lucide-react";
import { Nav } from "@/components/nav";
import { api } from "@/lib/api";
import { COOKIE, validSession } from "@/lib/session";
import type { SystemInfo } from "@/lib/types";
import { logout } from "../login/actions";

export const dynamic = "force-dynamic";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  if (!validSession((await cookies()).get(COOKIE)?.value)) redirect("/login");
  const sys = await api<SystemInfo>("/v1/system").catch(() => null);
  const queue = await api<{ items: unknown[] }>("/v1/review-queue?limit=200")
    .then((q) => q.items.length)
    .catch(() => null);
  return (
    <div className="shell">
      <header className="sidebar">
        <div className="brand">
          <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden>
            <rect x="4.5" y="2.5" width="19" height="23" rx="1.5" stroke="currentColor" strokeWidth="1.5" />
            <path d="M8.5 8h11M8.5 12h11M8.5 16h6" stroke="currentColor" strokeWidth="1.5" />
            <path d="M15 21.5l2.2 2 4.3-5" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <div>
            <strong>Scriba</strong>
            <small>Invoice ledger</small>
          </div>
        </div>
        <Nav queue={queue} />
        <form action={logout} className="signout">
          <button className="btn ghost">
            <LogOut size={16} strokeWidth={1.75} aria-hidden /> Sign out
          </button>
        </form>
      </header>
      <div className="content">
        {sys === null && (
          <p className="banner danger" role="alert">
            <TriangleAlert size={16} aria-hidden /> The Scriba API is not reachable. Pages may be empty.
          </p>
        )}
        {sys && !sys.model_available && (
          <p className="banner warn" role="status">
            <TriangleAlert size={16} aria-hidden /> Model off: no model key is set. Fields are read by OCR and
            rules, and every document goes to review.
          </p>
        )}
        {sys?.demo_mode && (
          <p className="banner info" role="status">
            Demo mode: {sys.uploads_today} of {sys.upload_cap_per_day} uploads used today. Do not upload real
            invoices; document text is sent to the model provider.
          </p>
        )}
        <main>{children}</main>
      </div>
    </div>
  );
}
