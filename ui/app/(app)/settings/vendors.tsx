"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

type Problem = { title?: string; errors?: { field?: string; message: string }[] };

export function VendorUpload() {
  const router = useRouter();
  const [msg, setMsg] = useState<string | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  async function onFile(file: File) {
    setMsg(null);
    setProblem(null);
    const res = await fetch("/api/v1/vendors", {
      method: "PUT",
      headers: { "content-type": "text/csv" },
      body: await file.text(),
    });
    const json = (await res.json().catch(() => ({}))) as Problem & { count?: number };
    if (res.ok) {
      setMsg(`Replaced the vendor list with ${json.count} vendors.`);
      router.refresh();
    } else setProblem(json);
  }
  return (
    <div className="stack">
      <label className="field">
        <span>Replace with a CSV (columns: name, npwp, bank_name, account_number)</span>
        <input type="file" accept=".csv,text/csv" onChange={(e) => e.target.files?.[0] && void onFile(e.target.files[0])} />
      </label>
      {msg && <p role="status">{msg}</p>}
      {problem && (
        <div className="banner danger" role="alert">
          <strong>{problem.title ?? "Not saved"}. Nothing was changed.</strong>
          <ul>
            {problem.errors?.slice(0, 20).map((e, i) => (
              <li key={i}>
                {e.field ? `${e.field}: ` : ""}
                {e.message}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
