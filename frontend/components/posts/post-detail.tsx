"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChartFrame, TimeSeries } from "@/components/charts";
import {
  AlertIcon,
  CalendarIcon,
  CheckIcon,
  ClockIcon,
  CopyIcon,
  DollarIcon,
  InfoIcon,
  LinkIcon,
  PlatformIcon,
  RetryIcon,
  SendIcon,
  ShieldIcon,
} from "@/components/icons";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Textarea,
  Tooltip,
} from "@/components/ui";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { compactNumber, dateTime, latency, relativeTime } from "@/lib/format";
import {
  ERROR_CLASS_LABEL,
  platformColor,
  platformLabel,
  seriesVar,
  STATUS_LABEL,
  STATUS_TONE,
} from "@/lib/platforms";

type Target = {
  id: string;
  platform: string;
  body: string;
  status: string;
  scheduled_at: string | null;
  published_at: string | null;
  external_post_id: string | null;
  permalink: string | null;
  attempt_count: number;
  next_attempt_at: string | null;
  last_error_class: string | null;
  last_error_message: string | null;
  defer_reason: string | null;
  character_count: number;
  character_limit: number;
  blocking_count: number;
  issues: { severity: string; code: string; message: string; field: string }[];
  media: { id: string; filename: string; kind: string }[];
};

type Post = {
  id: string;
  title: string;
  master_body: string;
  status: string;
  version: number;
  scheduled_at: string | null;
  published_at: string | null;
  approved_at: string | null;
  targets: Target[];
  approvals: { id: string; action: string; comment: string | null; created_at: string }[];
};

type Attempt = {
  id: string;
  attempt_no: number;
  step: string;
  succeeded: boolean;
  http_status: number | null;
  error_class: string | null;
  error_message: string | null;
  latency_ms: number | null;
  retry_after_seconds: number | null;
  created_at: string;
};

export function PostDetail({
  post: initial,
  workspace,
}: {
  post: Post;
  workspace: { approval_required: boolean; timezone: string };
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [comment, setComment] = useState("");
  const [openTarget, setOpenTarget] = useState<string | null>(null);

  const { data: post = initial } = useQuery({
    queryKey: ["post", initial.id],
    queryFn: () => apiFetch<Post>(`/posts/${initial.id}`),
    initialData: initial,
    refetchInterval: initial.status === "publishing" ? 4000 : false,
  });

  function refresh() {
    queryClient.invalidateQueries({ queryKey: ["post", initial.id] });
    router.refresh();
  }

  const decide = useMutation({
    mutationFn: (action: string) =>
      apiFetch(`/posts/${post.id}/decision`, { method: "POST", body: { action, comment } }),
    onSuccess: () => {
      setComment("");
      refresh();
    },
  });

  const schedule = useMutation({
    mutationFn: () => apiFetch(`/posts/${post.id}/schedule`, { method: "POST", body: {} }),
    onSuccess: refresh,
  });

  const retry = useMutation({
    mutationFn: (targetId: string) =>
      apiFetch(`/posts/targets/${targetId}/retry`, { method: "POST" }),
    onSuccess: refresh,
  });

  const duplicate = useMutation({
    mutationFn: () => apiFetch<{ id: string }>(`/posts/${post.id}/duplicate`, { method: "POST" }),
    onSuccess: (data) => router.push(`/posts/${data.id}`),
  });

  const published = post.targets.filter((target) => target.status === "published");
  const failed = post.targets.filter((target) => target.status === "failed");
  const deferred = post.targets.filter((target) => target.defer_reason);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={STATUS_TONE[post.status] ?? "neutral"}>
          {STATUS_LABEL[post.status] ?? post.status}
        </Badge>
        {post.scheduled_at ? (
          <span className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-muted)]">
            <CalendarIcon size={13} />
            {dateTime(post.scheduled_at, workspace.timezone)}
          </span>
        ) : null}
        <span className="text-xs text-[var(--ink-muted)]">Version {post.version}</span>

        <div className="ml-auto flex flex-wrap gap-2">
          {post.status === "approved" ? (
            <Button size="sm" variant="primary" loading={schedule.isPending} onClick={() => schedule.mutate()}>
              <SendIcon size={13} />
              Schedule now
            </Button>
          ) : null}
          {["draft", "in_review", "changes_requested"].includes(post.status) ? (
            <>
              <Button
                size="sm"
                variant="primary"
                loading={decide.isPending && decide.variables === "approved"}
                onClick={() => decide.mutate("approved")}
              >
                <CheckIcon size={13} />
                Approve
              </Button>
              <Button
                size="sm"
                variant="secondary"
                loading={decide.isPending && decide.variables === "changes_requested"}
                onClick={() => decide.mutate("changes_requested")}
              >
                Request changes
              </Button>
            </>
          ) : null}
          <Button size="sm" variant="ghost" loading={duplicate.isPending} onClick={() => duplicate.mutate()}>
            <CopyIcon size={13} />
            Duplicate
          </Button>
        </div>
      </div>

      {deferred.length ? (
        <Alert
          tone="warning"
          title={`${deferred.length} target${deferred.length === 1 ? "" : "s"} deferred by a guard`}
          icon={<ClockIcon size={16} />}
        >
          <ul className="space-y-1">
            {deferred.map((target) => (
              <li key={target.id}>
                {platformLabel(target.platform)}: {target.defer_reason}
                {target.next_attempt_at ? ` Retry ${relativeTime(target.next_attempt_at)}.` : ""}
              </li>
            ))}
          </ul>
        </Alert>
      ) : null}

      {failed.length ? (
        <Alert
          tone="critical"
          title={`${failed.length} target${failed.length === 1 ? "" : "s"} failed`}
          icon={<AlertIcon size={16} />}
        >
          Open the attempt log on a failed target to see the exact API response.
        </Alert>
      ) : null}

      <Card>
        <CardHeader title="Master message" icon={<InfoIcon size={15} />} />
        <p className="whitespace-pre-wrap px-5 py-4 text-[13px] leading-relaxed text-[var(--ink-secondary)]">
          {post.master_body || "No master message"}
        </p>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        {post.targets.map((target) => (
          <Card key={target.id}>
            <div className="flex items-start justify-between gap-3 border-b border-[var(--border-hairline)] px-5 py-3.5">
              <span className="flex items-center gap-2.5">
                <span style={{ color: platformColor(target.platform) }}>
                  <PlatformIcon platform={target.platform} size={17} />
                </span>
                <span>
                  <span className="block text-[13px] font-semibold">
                    {platformLabel(target.platform)}
                  </span>
                  <span className="tabular block text-[11px] text-[var(--ink-muted)]">
                    {target.character_count}
                    {target.character_limit ? ` / ${target.character_limit}` : ""} chars
                    {target.attempt_count ? ` · ${target.attempt_count} attempt${target.attempt_count === 1 ? "" : "s"}` : ""}
                  </span>
                </span>
              </span>
              <Badge tone={STATUS_TONE[target.status] ?? "neutral"}>
                {STATUS_LABEL[target.status] ?? target.status}
              </Badge>
            </div>

            <div className="space-y-3 px-5 py-4">
              <p className="whitespace-pre-wrap text-xs leading-relaxed text-[var(--ink-secondary)]">
                {target.body}
              </p>

              {target.media.length ? (
                <ul className="flex flex-wrap gap-1.5">
                  {target.media.map((asset) => (
                    <li
                      key={asset.id}
                      className="rounded-[var(--radius-pill)] bg-[var(--surface-3)] px-2 py-0.5 text-[11px] text-[var(--ink-muted)]"
                    >
                      {asset.filename}
                    </li>
                  ))}
                </ul>
              ) : null}

              {target.issues.length ? (
                <ul className="space-y-1.5">
                  {target.issues.map((issue) => (
                    <li
                      key={issue.code}
                      className="text-[11px] leading-relaxed"
                      style={{
                        color:
                          issue.severity === "error"
                            ? "var(--status-critical)"
                            : "var(--status-warning)",
                      }}
                    >
                      {issue.message}
                    </li>
                  ))}
                </ul>
              ) : null}

              {target.last_error_message ? (
                <Alert
                  tone="critical"
                  title={ERROR_CLASS_LABEL[target.last_error_class ?? "unknown"] ?? "Failed"}
                  icon={<AlertIcon size={14} />}
                >
                  {target.last_error_message}
                </Alert>
              ) : null}

              <div className="flex flex-wrap items-center gap-2">
                {target.permalink ? (
                  <a
                    href={target.permalink}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="inline-flex items-center gap-1.5 text-[11px] text-[var(--brand)] hover:underline"
                  >
                    <LinkIcon size={12} />
                    View on {platformLabel(target.platform)}
                  </a>
                ) : null}
                {target.status === "failed" ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={retry.isPending && retry.variables === target.id}
                    onClick={() => retry.mutate(target.id)}
                  >
                    <RetryIcon size={12} />
                    Retry
                  </Button>
                ) : null}
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setOpenTarget(openTarget === target.id ? null : target.id)}
                >
                  {openTarget === target.id ? "Hide" : "Attempt log"}
                </Button>
              </div>

              {openTarget === target.id ? <AttemptLog targetId={target.id} /> : null}
            </div>
          </Card>
        ))}
      </div>

      {published.length ? <GrowthCurves targets={published} /> : null}

      <Card>
        <CardHeader title="Approval history" icon={<ShieldIcon size={15} />} />
        {post.approvals.length ? (
          <ul className="divide-y divide-[var(--border-hairline)]">
            {post.approvals.map((entry) => (
              <li key={entry.id} className="flex items-start gap-3 px-5 py-3">
                <Badge tone={STATUS_TONE[entry.action] ?? "neutral"}>{entry.action}</Badge>
                <span className="min-w-0 flex-1 text-xs text-[var(--ink-secondary)]">
                  {entry.comment || "No comment"}
                </span>
                <span className="text-[11px] text-[var(--ink-muted)]">
                  {relativeTime(entry.created_at)}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState title="No approval activity yet" />
        )}
        {["draft", "in_review", "changes_requested"].includes(post.status) ? (
          <div className="border-t border-[var(--border-hairline)] p-5">
            <Textarea
              rows={2}
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              placeholder="Leave a note for the team"
            />
            <Button
              size="sm"
              variant="ghost"
              className="mt-2"
              loading={decide.isPending && decide.variables === "comment"}
              onClick={() => decide.mutate("comment")}
            >
              Add comment
            </Button>
          </div>
        ) : null}
      </Card>
    </div>
  );
}

function AttemptLog({ targetId }: { targetId: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ["attempts", targetId],
    queryFn: () => apiFetch<Attempt[]>(`/posts/targets/${targetId}/attempts`),
  });

  if (isLoading) return <p className="text-[11px] text-[var(--ink-muted)]">Loading attempts…</p>;
  if (!data?.length)
    return <p className="text-[11px] text-[var(--ink-muted)]">No attempts recorded yet.</p>;

  return (
    <div className="scroll-x rounded-[var(--radius-md)] border border-[var(--border-hairline)]">
      <table className="w-full text-[11px]">
        <thead>
          <tr className="border-b border-[var(--border-hairline)] bg-[var(--surface-3)] text-left text-[var(--ink-muted)]">
            <th className="px-2.5 py-1.5 font-medium">#</th>
            <th className="px-2.5 py-1.5 font-medium">Step</th>
            <th className="px-2.5 py-1.5 font-medium">Result</th>
            <th className="px-2.5 py-1.5 font-medium">HTTP</th>
            <th className="px-2.5 py-1.5 font-medium">Latency</th>
            <th className="px-2.5 py-1.5 font-medium">When</th>
          </tr>
        </thead>
        <tbody>
          {data.map((attempt) => (
            <tr key={attempt.id} className="border-b border-[var(--border-hairline)] last:border-0">
              <td className="tabular px-2.5 py-1.5">{attempt.attempt_no}</td>
              <td className="px-2.5 py-1.5">{attempt.step}</td>
              <td className="px-2.5 py-1.5">
                {attempt.succeeded ? (
                  <span style={{ color: "var(--status-good)" }}>Succeeded</span>
                ) : (
                  <span style={{ color: "var(--status-critical)" }}>
                    {ERROR_CLASS_LABEL[attempt.error_class ?? "unknown"] ?? "Failed"}
                    {attempt.error_message ? `: ${attempt.error_message}` : ""}
                  </span>
                )}
              </td>
              <td className="tabular px-2.5 py-1.5">{attempt.http_status ?? "—"}</td>
              <td className="tabular px-2.5 py-1.5">{latency(attempt.latency_ms)}</td>
              <td className="px-2.5 py-1.5 text-[var(--ink-muted)]">
                {relativeTime(attempt.created_at)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function GrowthCurves({ targets }: { targets: Target[] }) {
  const queries = useQuery({
    queryKey: ["growth", targets.map((target) => target.id).join(",")],
    queryFn: async () => {
      const results = await Promise.all(
        targets.map((target) =>
          apiFetch<{ points: { hours_since_publish: number; reach: number }[] }>(
            `/analytics/post-growth/${target.id}`,
          ).then((data) => ({ target, data })),
        ),
      );
      return results;
    },
  });

  if (!queries.data?.length) return null;

  const points = queries.data.flatMap(({ target, data }) =>
    data.points.map((point) => ({
      date: `${point.hours_since_publish}h`,
      series: target.platform,
      value: point.reach,
    })),
  );

  if (points.length === 0) return null;

  const series = [...new Set(points.map((point) => point.series))].map((platform) => ({
    key: platform,
    label: platformLabel(platform),
    color: platformColor(platform),
  }));

  return (
    <ChartFrame
      title="Reach after publishing"
      description="How each platform's reach accumulated in the hours after the post went live."
      height={260}
    >
      <TimeSeries points={points} series={series} format={compactNumber} />
    </ChartFrame>
  );
}
