import { SourcesBoard } from "@/components/google/sources-board";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Sources" };

export default async function SourcesPage() {
  const status = await serverFetch<never>("/google/status");

  return (
    <>
      <PageHeader
        title="Sources"
        description="Bring media in from Google Drive and schedule in bulk from a spreadsheet or CSV. Files are re-hosted behind a signed URL because Instagram and Threads fetch media themselves."
      />
      <SourcesBoard initial={status} />
    </>
  );
}
