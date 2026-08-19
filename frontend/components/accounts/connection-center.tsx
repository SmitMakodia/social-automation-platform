"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import {
  AlertIcon,
  CheckIcon,
  ClockIcon,
  GaugeIcon,
  InfoIcon,
  LinkBreakIcon,
  LinkIcon,
  PlatformIcon,
  RetryIcon,
  ShieldIcon,
  TrashIcon,
} from "@/components/icons";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Meter,
  Tooltip,
} from "@/components/ui";
import { apiFetch } from "@/lib/api-client";
import { compactNumber, dateTime, relativeTime } from "@/lib/format";
import { platformColor, STATUS_LABEL, STATUS_TONE } from "@/lib/platforms";

type Account = {
  id: string;
  platform: string;
  handle: string;
  display_name: string;
  health: string;
  health_detail: string | null;
  is_mock: boolean;
  is_enabled: boolean;
  granted_scopes: string[];
  missing_scopes: string[];
  token_state: string;
  token_expires_at: string | null;
  last_validated_at: string | null;
  targets: { id: string; kind: string; name: string; is_default: boolean }[];
};

type Capability = {
  platform: string;
  label: string;
  color_slot: number;
  scopes: string[];
  configured: boolean;
  using_mock: boolean;
  missing_env: string[];
  requires_target: boolean;
  target_kind: string;
  cost_model: string;
  cost_per_post_usd: number;
  cost_per_link_post_usd: number;
  notes: string[];
  text: { max_chars: number; hashtag_limit: number; links_clickable: boolean };
  media: { required: boolean; max_count: number; requires_public_url: boolean };
  conversations: { dm: boolean; comments: boolean; dm_window_hours: number | null; private_reply: boolean };
};

type HealthResult = {
  health: string;
  detail: string | null;
  token_state: string;
  quota: { bucket: string; used: number; quota: number | null; remaining: number | null; resets_at: string | null } | null;
};

export function ConnectionCenter({
  initialAccounts,
  capabilities,
}: {
  initialAccounts: Account[];
  capabilities: Capability[];
}) {
  const params = useSearchParams();
  const queryClient = useQueryClient();
  const [healthById, setHealthById] = useState<Record<string, HealthResult>>({});

  const { data: accounts = initialAccounts } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => apiFetch<Account[]>("/accounts"),
    initialData: initialAccounts,
  });

  const connect = useMutation({
    mutationFn: async (platform: string) => {
      const response = await apiFetch<{ authorize_url: string; using_mock: boolean }>(
        `/accounts/connect/${platform}`,
        { method: "POST" },
      );
      window.location.href = response.authorize_url;
    },
  });

  const check = useMutation({
    mutationFn: (id: string) => apiFetch<HealthResult>(`/accounts/${id}/health`, { method: "POST" }),
    onSuccess: (data, id) => {
      setHealthById((current) => ({ ...current, [id]: data }));
      queryClient.invalidateQueries({ queryKey: ["accounts"] });
    },
  });

  const syncTargets = useMutation({
    mutationFn: (id: string) => apiFetch(`/accounts/${id}/targets/sync`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["accounts"] }),
  });

  const disconnect = useMutation({
    mutationFn: (id: string) => apiFetch(`/accounts/${id}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["accounts"] }),
  });

  const connected = params.get("connected");
  const error = params.get("error");

  const byPlatform = new Map(accounts.map((account) => [account.platform, account]));

  return (
    <div className="space-y-4">
      {connected ? (
        <Alert tone="good" title={`Connected ${connected}`} icon={<CheckIcon size={16} />}>
          The account is live and its publishing targets have been synced.
        </Alert>
      ) : null}
      {error ? (
        <Alert tone="critical" title="Connection did not complete" icon={<AlertIcon size={16} />}>
          {decodeURIComponent(error)}
        </Alert>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
        {capabilities.map((capability) => {
          const account = byPlatform.get(capability.platform);
          const health = account ? healthById[account.id] : undefined;
          const color = platformColor(capability.platform);

          return (
            <Card key={capability.platform} id={account?.id} className="flex flex-col">
              <div className="flex items-start justify-between gap-3 border-b border-[var(--border-hairline)] px-5 py-4">
                <div className="flex min-w-0 items-start gap-3">
                  <span
                    className="grid h-9 w-9 shrink-0 place-items-center rounded-[var(--radius-md)]"
                    style={{ background: `color-mix(in srgb, ${color} 14%, transparent)`, color }}
                  >
                    <PlatformIcon platform={capability.platform} size={18} />
                  </span>
                  <div className="min-w-0">
                    <h3 className="truncate text-sm font-semibold">{capability.label}</h3>
                    <p className="truncate text-xs text-[var(--ink-muted)]">
                      {account ? account.handle : "Not connected"}
                    </p>
                  </div>
                </div>
                {account ? (
                  <Badge tone={STATUS_TONE[account.health] ?? "neutral"}>
                    {STATUS_LABEL[account.health] ?? account.health}
                  </Badge>
                ) : (
                  <Badge tone="neutral">Available</Badge>
                )}
              </div>

              <div className="flex-1 space-y-3 px-5 py-4 text-xs">
                <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
                  <Detail
                    label="Credentials"
                    value={capability.configured ? "Live app" : "Simulated"}
                    tone={capability.configured ? "good" : "warning"}
                    hint={
                      capability.configured
                        ? undefined
                        : `Set ${capability.missing_env.join(" and ")} in .env to use the real API.`
                    }
                  />
                  <Detail
                    label="Token"
                    value={account ? STATUS_LABEL[account.token_state] ?? account.token_state : "—"}
                    tone={
                      account?.token_state === "valid" || account?.token_state === "long_lived"
                        ? "good"
                        : account?.token_state === "expiring_soon"
                          ? "warning"
                          : account
                            ? "critical"
                            : "neutral"
                    }
                    hint={
                      account?.token_expires_at
                        ? `Expires ${relativeTime(account.token_expires_at)}`
                        : undefined
                    }
                  />
                  <Detail
                    label="Text limit"
                    value={
                      capability.text.max_chars
                        ? `${compactNumber(capability.text.max_chars)} chars`
                        : "No limit"
                    }
                    hint={
                      capability.text.links_clickable
                        ? undefined
                        : "Links in the caption are not clickable"
                    }
                  />
                  <Detail
                    label="Media"
                    value={
                      capability.media.required
                        ? `Required, up to ${capability.media.max_count}`
                        : `Optional, up to ${capability.media.max_count}`
                    }
                    hint={
                      capability.media.requires_public_url
                        ? "The platform fetches media itself and needs a public URL"
                        : undefined
                    }
                  />
                  <Detail
                    label="Messaging"
                    value={
                      capability.conversations.dm
                        ? `DM, ${capability.conversations.dm_window_hours ?? "no"}h window`
                        : capability.conversations.comments
                          ? "Comments only"
                          : "None"
                    }
                  />
                  <Detail
                    label="Cost"
                    value={
                      capability.cost_model === "per_action"
                        ? `$${capability.cost_per_post_usd} per post`
                        : capability.cost_model === "quota_units"
                          ? "Quota units"
                          : "Free"
                    }
                    hint={
                      capability.cost_model === "per_action"
                        ? `A post with a link costs $${capability.cost_per_link_post_usd}`
                        : undefined
                    }
                  />
                </dl>

                {account?.missing_scopes?.length ? (
                  <Alert tone="serious" title="Missing scopes" icon={<ShieldIcon size={14} />}>
                    {account.missing_scopes.join(", ")}
                  </Alert>
                ) : null}

                {health?.quota ? (
                  <Meter
                    value={health.quota.used}
                    max={health.quota.quota ?? health.quota.used + 1}
                    tone={
                      health.quota.remaining !== null && health.quota.remaining < 5
                        ? "critical"
                        : "brand"
                    }
                    label="Daily publish quota"
                    caption={
                      health.quota.quota
                        ? `${health.quota.used} of ${health.quota.quota}`
                        : `${health.quota.used} used`
                    }
                  />
                ) : null}

                {health?.quota?.resets_at ? (
                  <p className="flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)]">
                    <ClockIcon size={12} />
                    Resets {relativeTime(health.quota.resets_at)}
                  </p>
                ) : null}

                {account?.targets?.length ? (
                  <div>
                    <p className="mb-1.5 text-[11px] font-medium text-[var(--ink-secondary)]">
                      {capability.target_kind || "Destinations"}
                    </p>
                    <ul className="flex flex-wrap gap-1.5">
                      {account.targets.map((target) => (
                        <li
                          key={target.id}
                          className="rounded-[var(--radius-pill)] bg-[var(--surface-3)] px-2 py-0.5 text-[11px] text-[var(--ink-secondary)]"
                        >
                          {target.name}
                          {target.is_default ? " (default)" : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {capability.notes.length ? (
                  <details className="group">
                    <summary className="flex cursor-pointer items-center gap-1.5 text-[11px] text-[var(--ink-muted)] transition-colors hover:text-[var(--ink-primary)]">
                      <InfoIcon size={12} />
                      Platform rules that affect publishing
                    </summary>
                    <ul className="mt-2 space-y-1.5 border-l border-[var(--border-hairline)] pl-3">
                      {capability.notes.map((note) => (
                        <li key={note} className="text-[11px] leading-relaxed text-[var(--ink-muted)]">
                          {note}
                        </li>
                      ))}
                    </ul>
                  </details>
                ) : null}
              </div>

              <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border-hairline)] px-5 py-3">
                {account ? (
                  <>
                    <Button
                      size="sm"
                      variant="secondary"
                      loading={check.isPending && check.variables === account.id}
                      onClick={() => check.mutate(account.id)}
                    >
                      <GaugeIcon size={13} />
                      Check health
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      loading={syncTargets.isPending && syncTargets.variables === account.id}
                      onClick={() => syncTargets.mutate(account.id)}
                    >
                      <RetryIcon size={13} />
                      Sync destinations
                    </Button>
                    <Tooltip label="Revokes the stored token and disables the account. Published history and its analytics are kept.">
                      <Button
                        size="sm"
                        variant="ghost"
                        className="ml-auto text-[var(--status-critical)]"
                        loading={disconnect.isPending && disconnect.variables === account.id}
                        onClick={() => disconnect.mutate(account.id)}
                      >
                        <LinkBreakIcon size={13} />
                        Disconnect
                      </Button>
                    </Tooltip>
                  </>
                ) : (
                  <Button
                    size="sm"
                    variant="primary"
                    loading={connect.isPending && connect.variables === capability.platform}
                    onClick={() => connect.mutate(capability.platform)}
                  >
                    <LinkIcon size={13} />
                    Connect {capability.using_mock ? "simulated" : ""} account
                  </Button>
                )}
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}

function Detail({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "good" | "warning" | "critical" | "neutral";
}) {
  const color =
    tone === "good"
      ? "var(--status-good)"
      : tone === "warning"
        ? "var(--status-warning)"
        : tone === "critical"
          ? "var(--status-critical)"
          : "var(--ink-primary)";

  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-[var(--ink-muted)]">{label}</dt>
      <dd className="truncate text-[12px] font-medium" style={{ color }}>
        {value}
      </dd>
      {hint ? (
        <dd className="mt-0.5 text-[10px] leading-relaxed text-[var(--ink-muted)]">{hint}</dd>
      ) : null}
    </div>
  );
}
