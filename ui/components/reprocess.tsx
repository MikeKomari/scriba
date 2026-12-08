"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { RefreshCw } from "lucide-react";

export function ReprocessButton({ id }: { id: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    setBusy(true);
    setError(null);
    const res = await fetch(`/api/v1/documents/${id}/reprocess`, { method: "POST" });
    setBusy(false);
    if (!res.ok) setError(((await res.json().catch(() => ({}))) as { title?: string }).title ?? "Failed");
    else router.refresh();
  }
  return (
    <>
      <button className="btn" onClick={run} disabled={busy}>
        <RefreshCw size={16} strokeWidth={1.75} aria-hidden /> {busy ? "Queuing…" : "Process again"}
      </button>
      {error && <span className="error">{error}</span>}
    </>
  );
}
