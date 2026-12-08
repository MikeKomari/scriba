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
        <div className="brand">Scriba</div>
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
