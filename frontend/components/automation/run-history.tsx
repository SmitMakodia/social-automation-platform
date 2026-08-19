"use client";

import { AlertIcon, CheckIcon, ClockIcon, EyeIcon, FlowIcon } from "@/components/icons";
import { Badge, EmptyState } from "@/components/ui";
import { Drawer } from "@/components/ui/drawer";
import { LoadMore, PageSpinner, useCursorPages } from "@/components/ui/pagination";
import { relativeTime } from "@/lib/format";

type TraceStep = {
  node_id?: string;
  node_type?: string;
  outcome?: string;
  detail?: Record<string, unknown> | null;
};

function describe(detail: Record<string, unknown> | null | undefined): string {
  if (!detail) return "";
  return Object.entries(detail)
    .filter(([, value]) => value !== null && value !== "" && !Number.isNaN(value as number))
    .map(([key, value]) => {
      const label = key.replace(/_/g, " ");
      if (typeof value === "boolean") return value ? label : `not ${label}`;
      if (Array.isArray(value)) return `${label}: ${value.join(", ")}`;
      if (typeof value === "object") return `${label}: ${JSON.stringify(value)}`;
      return `${label}: ${String(value)}`;
    })
    .join(" · ");
}

type Run = {
  id: string;
  status: string;
  was_dry_run: boolean;
  halt_reason: string | null;
  contact_external_id: string | null;
  duration_ms: number | null;
  trace: TraceStep[] | null;
  started_at: string;
  finished_at: string | null;
};

const RUN_TONE: Record<string, "good" | "critical" | "warning" | "neutral"> = {
  completed: "good",
  failed: "critical",
  halted: "warning",
  running: "neutral",
};

export function RunHistory({
  automationId,
  automationName,
  onClose,
}: {
  automationId: string | null;
  automationName: string;
  onClose: () => void;
}) {
  const runs = useCursorPages<Run>({
    key: ["automation-runs", automationId],
    path: `/automations/${automationId}/runs`,
    limit: 20,
    enabled: Boolean(automationId),
  });

  return (
    <Drawer
      open={Boolean(automationId)}
      onClose={onClose}
      width={460}
      icon={<FlowIcon size={14} />}
      title={automationName || "Run history"}
      description="Every execution, with the node trace that produced it."
    >
      {runs.isPending ? (
        <PageSpinner />
      ) : runs.items.length === 0 ? (
        <EmptyState
          icon={<ClockIcon size={20} />}
          title="No runs yet"
          description="Once the trigger fires, each execution is recorded here with the path it took through the graph."
        />
      ) : (
        <>
          <ul className="divide-y divide-[var(--border-hairline)]">
            {runs.items.map((run) => (
              <li key={run.id} className="px-5 py-3.5">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={RUN_TONE[run.status] ?? "neutral"}>{run.status}</Badge>
                  {run.was_dry_run ? (
                    <Badge tone="warning">
                      <EyeIcon size={10} />
                      Dry run
                    </Badge>
                  ) : null}
                  <span className="ml-auto text-[11px] text-[var(--ink-muted)]">
                    {relativeTime(run.started_at)}
                    {run.duration_ms !== null ? ` · ${run.duration_ms}ms` : ""}
                  </span>
                </div>

                {run.halt_reason ? (
                  <p className="mt-1.5 inline-flex items-start gap-1.5 text-[11px] text-[var(--status-warning)]">
                    <AlertIcon size={11} />
                    {run.halt_reason}
                  </p>
                ) : null}

                {run.trace && run.trace.length > 0 ? (
                  <ol className="mt-2 space-y-1.5 border-l border-[var(--border-hairline)] pl-3">
                    {run.trace.map((step, index) => {
                      const detail = describe(step.detail);
                      return (
                        <li key={`${run.id}-${index}`} className="relative text-[11px]">
                          <span
                            aria-hidden
                            className="absolute -left-[15px] top-1.5 h-1.5 w-1.5 rounded-full bg-[var(--border-strong)]"
                          />
                          <span className="font-medium text-[var(--ink-secondary)]">
                            {(step.node_type ?? step.node_id ?? `Step ${index + 1}`).replace(
                              /_/g,
                              " ",
                            )}
                          </span>
                          {step.outcome ? (
                            <span className="ml-1.5 inline-flex items-center gap-1 text-[var(--ink-muted)]">
                              <CheckIcon size={10} />
                              {step.outcome}
                            </span>
                          ) : null}
                          {detail ? (
                            <span className="mt-0.5 block text-[var(--ink-muted)]">{detail}</span>
                          ) : null}
                        </li>
                      );
                    })}
                  </ol>
                ) : (
                  <p className="mt-1.5 text-[11px] text-[var(--ink-muted)]">No trace recorded.</p>
                )}
              </li>
            ))}
          </ul>

          <LoadMore
            noun="runs"
            loaded={runs.items.length}
            hasMore={Boolean(runs.hasNextPage)}
            loading={runs.isFetchingNextPage}
            onLoad={() => runs.fetchNextPage()}
          />
        </>
      )}
    </Drawer>
  );
}
