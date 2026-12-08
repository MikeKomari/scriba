import Link from "next/link";
import { ErrorNote, StatusBadge } from "@/components/bits";
import { api } from "@/lib/api";
import type { DocumentDetail } from "@/lib/types";
import { ReviewForm } from "./review-form";

export const metadata = { title: "Review · Scriba" };

export default async function ReviewPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  let d: DocumentDetail;
  try {
    d = await api<DocumentDetail>(`/v1/documents/${encodeURIComponent(id)}`);
  } catch (e) {
    return <ErrorNote error={e} />;
  }
  if (d.status !== "in_review" && d.status !== "failed") {
    return (
      <p className="empty">
        This document is not waiting for review (<StatusBadge status={d.status} />).{" "}
        <Link href={`/documents/${d.id}`}>Open it</Link> or go back to the <Link href="/review">queue</Link>.
      </p>
    );
  }
  return (
    <>
      <div className="page-head">
        <h1>
          Review <span className="muted">{d.filename}</span>
        </h1>
        <Link href={`/documents/${d.id}`}>Details and trace</Link>
      </div>
      <ReviewForm key={`${d.id}:${d.version}`} doc={d} />
    </>
  );
}
