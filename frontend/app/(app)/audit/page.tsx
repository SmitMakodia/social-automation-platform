import { PageHeader } from "@/components/layout/app-shell";
import { AuditTable, type AuditEntry } from "@/components/settings/audit-table";
import type { Page } from "@/components/ui/pagination";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Audit log" };

const LIMIT = 40;

export default async function AuditPage() {
  const first = await serverFetch<Page<AuditEntry>>(`/workspace/audit?limit=${LIMIT}`);

  return (
    <>
      <PageHeader
        title="Audit log"
        description="Who changed what, with secrets redacted before the row is written."
      />
      <AuditTable initial={first} limit={LIMIT} />
    </>
  );
}
