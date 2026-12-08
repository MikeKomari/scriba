import { FIELD_LABEL, STATUS_LABEL } from "@/lib/format";
import type { Level, Reason, Status } from "@/lib/types";

export function StatusBadge({ status }: { status: Status }) {
  return <span className={`badge s-${status}`}>{STATUS_LABEL[status]}</span>;
}

export function LevelDot({ level }: { level: Level | undefined }) {
  const l = level ?? "low";
  return (
    <span className={`level l-${l}`} title={`Confidence: ${l}`}>
      {l}
    </span>
  );
}

export function Reasons({ reasons }: { reasons: Reason[] }) {
  if (!reasons.length) return null;
  // Same code and message for many fields (e.g. "field_not_high") becomes one line listing the fields.
  const groups = new Map<string, { code: string; message: string; subjects: string[] }>();
  for (const r of reasons) {
    const k = `${r.code}\u0000${r.message}`;
    const g = groups.get(k) ?? { code: r.code, message: r.message, subjects: [] };
    if (r.subject && !g.subjects.includes(r.subject)) g.subjects.push(r.subject);
    groups.set(k, g);
  }
  return (
    <ul className="reasons">
      {[...groups.values()].map((g, i) => (
        <li key={i}>
          <code>{g.code}</code> {g.message}
          {g.subjects.length > 0 && g.code === "field_not_high" && (
            <span className="muted">: {g.subjects.map((s) => FIELD_LABEL[s] ?? s).join(", ")}</span>
          )}
        </li>
      ))}
    </ul>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <p className="banner danger" role="alert">
      {msg}
    </p>
  );
}
