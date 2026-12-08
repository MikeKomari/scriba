import { api } from "@/lib/api";
import type { SystemInfo } from "@/lib/types";
import { Uploader } from "./uploader";

export const metadata = { title: "Upload · Scriba" };

export default async function UploadPage() {
  const sys = await api<SystemInfo>("/v1/system").catch(() => null);
  return (
    <>
      <div className="page-head">
        <h1>Upload</h1>
      </div>
      <Uploader maxMb={sys?.max_upload_mb ?? 20} maxPages={sys?.max_pages ?? 50} />
    </>
  );
}
