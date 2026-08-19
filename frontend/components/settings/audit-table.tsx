"use client";

import { ShieldIcon } from "@/components/icons";
import { Badge, Card, EmptyState } from "@/components/ui";
import { LoadMore, type Page, useCursorPages } from "@/components/ui/pagination";
import { relativeTime } from "@/lib/format";

export type AuditEntry = {
  id: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  actor_label: string;
  changes: Record<string, unknown>;
  created_at: string;
};

export function AuditTable({ initial, limit }: { initial: Page<AuditEntry>; limit: number }) {
  const entries = useCursorPages<AuditEntry>({
    key: ["audit"],
    path: "/workspace/audit",
    limit,
    initialPage: initial,
  });

  return (
    <Card className="overflow-hidden">
      {entries.items.length === 0 ? (
        <EmptyState
          icon={<ShieldIcon size={20} />}
          title="Nothing recorded yet"
          description="Connecting an account, changing a role or deciding on a post all write an entry here."
        />
      ) : (
        <>
          <div className="scroll-x">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-[var(--border-hairline)] text-left text-[var(--ink-muted)]">
                  <th className="px-5 py-2.5 font-medium">Action</th>
                  <th className="px-3 py-2.5 font-medium">Entity</th>
                  <th className="px-3 py-2.5 font-medium">Actor</th>
                  <th className="px-3 py-2.5 font-medium">Detail</th>
                  <th className="px-5 py-2.5 text-right font-medium">When</th>
                </tr>
              </thead>
              <tbody>
                {entries.items.map((entry) => (
                  <tr
                    key={entry.id}
                    className="border-b border-[var(--border-hairline)] last:border-0 hover:bg-[var(--surface-3)]"
                  >
                    <td className="px-5 py-2.5">
                      <Badge tone={entry.action.includes("removed") ? "critical" : "neutral"}>
                        {entry.action}
                      </Badge>
                    </td>
                    <td className="px-3 py-2.5 text-[var(--ink-secondary)]">{entry.entity_type}</td>
                    <td className="px-3 py-2.5 text-[var(--ink-secondary)]">{entry.actor_label}</td>
                    <td className="max-w-[420px] px-3 py-2.5">
                      {Object.keys(entry.changes).length ? (
                        <code className="block truncate rounded bg-[var(--surface-3)] px-1.5 py-0.5 text-[10px] text-[var(--ink-muted)]">
                          {JSON.stringify(entry.changes)}
                        </code>
                      ) : (
                        <span className="text-[var(--ink-muted)]">—</span>
                      )}
                    </td>
                    <td className="px-5 py-2.5 text-right text-[var(--ink-muted)]">
                      {relativeTime(entry.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <LoadMore
            noun="entries"
            loaded={entries.items.length}
            hasMore={Boolean(entries.hasNextPage)}
            loading={entries.isFetchingNextPage}
            onLoad={() => entries.fetchNextPage()}
          />
        </>
      )}
    </Card>
  );
}
