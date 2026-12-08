"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { Upload } from "lucide-react";

type Row = { name: string; state: "uploading" | "done" | "known" | "error"; id?: string; message?: string };

export function Uploader({ maxMb, maxPages }: { maxMb: number; maxPages: number }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const nextIndex = useRef(0);

  async function send(files: FileList | File[]) {
    for (const file of Array.from(files)) {
      const i = nextIndex.current++;
      setRows((r) => [...r, { name: file.name, state: "uploading" }]);
      const body = new FormData();
      body.append("file", file);
      let row: Row;
      try {
        const res = await fetch("/api/v1/documents", { method: "POST", body });
        const json = (await res.json()) as { id?: string; title?: string; detail?: string };
        row =
          res.status === 201
            ? { name: file.name, state: "done", id: json.id }
            : res.status === 200
              ? { name: file.name, state: "known", id: json.id }
              : { name: file.name, state: "error", message: json.detail ?? json.title ?? `Error ${res.status}` };
      } catch {
        row = { name: file.name, state: "error", message: "Network error" };
      }
      setRows((r) => r.map((x, j) => (j === i ? row : x)));
    }
  }

  return (
    <>
      <div
        className={over ? "drop over" : "drop"}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void send(e.dataTransfer.files);
        }}
      >
        <Upload size={24} strokeWidth={1.5} aria-hidden />
        <p>Drop invoices here, or</p>
        <button className="btn primary" type="button" onClick={() => input.current?.click()}>
          Choose files
        </button>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept="application/pdf,image/png,image/jpeg"
          onChange={(e) => e.target.files && void send(e.target.files)}
        />
        <p className="muted small">
          PDF, PNG or JPEG, up to {maxMb} MB and {maxPages} pages each. The same file uploaded twice is processed once.
        </p>
      </div>
      {rows.length > 0 && (
        <ul className="uploads">
          {rows.map((r, i) => (
            <li key={i} className={`u-${r.state}`}>
              <span>{r.name}</span>
              <span>
                {r.state === "uploading" && "Uploading…"}
                {r.state === "done" && r.id && <Link href={`/documents/${r.id}`}>Processing. Open</Link>}
                {r.state === "known" && r.id && <Link href={`/documents/${r.id}`}>Already uploaded. Open</Link>}
                {r.state === "error" && r.message}
              </span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
