"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import {
  AlertIcon,
  CalendarIcon,
  CheckIcon,
  DollarIcon,
  InfoIcon,
  MediaIcon,
  PlatformIcon,
  SendIcon,
  SparkIcon,
} from "@/components/icons";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  Field,
  Input,
  Select,
  TabPanel,
  TabTrigger,
  Tabs,
  TabsList,
  Textarea,
  Tooltip,
} from "@/components/ui";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { compactNumber, usd } from "@/lib/format";
import { platformColor, platformLabel } from "@/lib/platforms";
import { TimezoneNotice } from "@/components/ui/timezone-select";
import { DateTimePicker } from "@/components/ui/date-time-picker";
import { clearDraft, usePersistentState } from "@/lib/draft-storage";
import { formatIn, minimumWallClock, wallClockToUtc } from "@/lib/timezone";

type Account = {
  id: string;
  platform: string;
  handle: string;
  health: string;
  is_enabled: boolean;
  targets: { id: string; kind: string; name: string; is_default: boolean }[];
};

type Capability = {
  platform: string;
  label: string;
  scopes: string[];
  text: {
    max_chars: number;
    hashtag_limit: number;
    links_clickable: boolean;
    link_counts_as_chars: number;
    title_required: boolean;
    title_max_chars: number;
  };
  media: { required: boolean; max_count: number; allows_text_only: boolean; requires_public_url: boolean };
  variants: string[];
  requires_target: boolean;
  target_kind: string;
  cost_model: string;
  cost_per_post_usd: number;
  cost_per_link_post_usd: number;
  options: Record<string, { required?: boolean; choices?: (string | boolean)[]; message?: string; help?: string }>;
  notes: string[];
};

type MediaAsset = {
  id: string;
  filename: string;
  kind: string;
  public_url: string | null;
  width: number | null;
  height: number | null;
  duration_ms: number | null;
};

type Issue = { severity: string; code: string; message: string; field: string };

type TargetState = {
  accountId: string;
  platform: string;
  body: string | null;
  variant: string | null;
  platformTargetId: string | null;
  options: Record<string, unknown>;
  mediaIds: string[];
};

const URL_PATTERN = /https?:\/\/[^\s<>"]+/gi;

function effectiveLength(body: string, linkChars: number): number {
  if (!linkChars) return body.length;
  let total = body.length;
  for (const match of body.matchAll(URL_PATTERN)) {
    total += linkChars - match[0].length;
  }
  return total;
}

function countHashtags(body: string): number {
  return (body.match(/(?:^|\s)#[A-Za-z0-9_]+/g) ?? []).length;
}

export function Composer({
  accounts,
  capabilities,
  media,
  workspace,
  aiStatus,
  existing,
  initialDay,
}: {
  accounts: Account[];
  capabilities: Capability[];
  media: MediaAsset[];
  workspace: { timezone: string; approval_required: boolean; brand_voice: string | null };
  aiStatus: { enabled: boolean };
  existing: { id: string; version: number; title: string; master_body: string; targets: never[] } | null;
  initialDay?: string;
}) {
  const router = useRouter();
  const capabilityByPlatform = useMemo(
    () => new Map(capabilities.map((item) => [item.platform, item])),
    [capabilities],
  );

  const draftKey = `composer:${existing?.id ?? "new"}${initialDay ? `:${initialDay}` : ""}`;
  const [draft, setDraft, draftMeta] = usePersistentState(draftKey, {
    title: existing?.title ?? "",
    masterBody: existing?.master_body ?? "",
    scheduledAt: initialDay ? `${initialDay}T09:00` : "",
    targets: [] as TargetState[],
  });

  const { title, masterBody, scheduledAt, targets } = draft;
  const setTitle = (next: string) => setDraft((current) => ({ ...current, title: next }));
  const setMasterBody = (next: string) =>
    setDraft((current) => ({ ...current, masterBody: next }));
  const setScheduledAt = (next: string) =>
    setDraft((current) => ({ ...current, scheduledAt: next }));
  const setTargets = (
    updater: TargetState[] | ((current: TargetState[]) => TargetState[]),
  ) =>
    setDraft((current) => ({
      ...current,
      targets: typeof updater === "function" ? updater(current.targets) : updater,
    }));
  const [activeTab, setActiveTab] = useState("master");
  const [issues, setIssues] = useState<Record<string, Issue[]>>({});
  const [notice, setNotice] = useState<{ tone: "good" | "critical" | "warning"; text: string } | null>(
    null,
  );
  const [aiBrief, setAiBrief] = useState("");

  const usable = accounts.filter((account) => account.is_enabled);

  function toggleAccount(account: Account) {
    setTargets((current) => {
      const exists = current.find((item) => item.accountId === account.id);
      if (exists) return current.filter((item) => item.accountId !== account.id);

      const capability = capabilityByPlatform.get(account.platform);
      const defaults: Record<string, unknown> = {};
      for (const [key, rule] of Object.entries(capability?.options ?? {})) {
        if (rule.required && rule.choices?.length) defaults[key] = rule.choices[0];
      }
      const defaultTarget =
        account.targets.find((target) => target.is_default) ?? account.targets[0];

      return [
        ...current,
        {
          accountId: account.id,
          platform: account.platform,
          body: null,
          variant: capability?.variants?.[0] ?? null,
          platformTargetId: capability?.requires_target ? (defaultTarget?.id ?? null) : null,
          options: defaults,
          mediaIds: [],
        },
      ];
    });
  }

  function updateTarget(accountId: string, patch: Partial<TargetState>) {
    setTargets((current) =>
      current.map((item) => (item.accountId === accountId ? { ...item, ...patch } : item)),
    );
  }

  const estimatedCost = targets.reduce((total, target) => {
    const capability = capabilityByPlatform.get(target.platform);
    if (!capability || capability.cost_model !== "per_action") return total;
    const body = target.body ?? masterBody;
    return total + (URL_PATTERN.test(body) ? capability.cost_per_link_post_usd : capability.cost_per_post_usd);
  }, 0);

  function payload() {
    return {
      title,
      master_body: masterBody,
      timezone: workspace.timezone,
      scheduled_at: scheduledAt ? wallClockToUtc(scheduledAt, workspace.timezone) : null,
      targets: targets.map((target) => ({
        social_account_id: target.accountId,
        body: target.body,
        variant: target.variant,
        platform_target_id: target.platformTargetId,
        platform_options: target.options,
        media_ids: target.mediaIds,
      })),
    };
  }

  const save = useMutation({
    mutationFn: async (mode: "draft" | "schedule" | "review") => {
      const created = await apiFetch<{ id: string; targets: { id: string; issues: Issue[]; platform: string }[] }>(
        "/posts",
        { method: "POST", body: payload() },
      );

      const nextIssues: Record<string, Issue[]> = {};
      for (const target of created.targets) nextIssues[target.platform] = target.issues;
      setIssues(nextIssues);

      if (mode === "schedule") {
        await apiFetch(`/posts/${created.id}/schedule`, {
          method: "POST",
          body: {
            scheduled_at: scheduledAt ? wallClockToUtc(scheduledAt, workspace.timezone) : null,
          },
        });
      } else if (mode === "review") {
        await apiFetch(`/posts/${created.id}/submit`, { method: "POST", body: {} });
      }
      return created.id;
    },
    onSuccess: (id, mode) => {
      clearDraft(draftKey);
      setNotice({
        tone: "good",
        text:
          mode === "schedule"
            ? "Scheduled. The claimer will pick it up at the scheduled minute."
            : mode === "review"
              ? "Submitted for review."
              : "Saved as a draft.",
      });
      router.push(`/posts/${id}`);
    },
    onError: (error) => {
      if (error instanceof ApiClientError) {
        const preflight = (error.details as { preflight?: Record<string, Issue[]> })?.preflight;
        if (preflight) {
          setNotice({ tone: "critical", text: "Fix the blocking issues before continuing." });
          return;
        }
        setNotice({ tone: "critical", text: error.message });
        return;
      }
      setNotice({ tone: "critical", text: "Something went wrong" });
    },
  });

  const generate = useMutation({
    mutationFn: () =>
      apiFetch<{ captions: Record<string, string> }>("/ai/caption", {
        method: "POST",
        body: {
          brief: aiBrief || masterBody,
          platforms: [...new Set(targets.map((target) => target.platform))],
        },
      }),
    onSuccess: (data) => {
      const entries = Object.entries(data.captions);
      if (!entries.length) return;
      setMasterBody(entries[0]![1]);
      setTargets((current) =>
        current.map((target) => ({
          ...target,
          body: data.captions[target.platform] ?? target.body,
        })),
      );
      setNotice({ tone: "good", text: "Generated a variant per selected platform." });
    },
    onError: (error) =>
      setNotice({
        tone: "warning",
        text: error instanceof ApiClientError ? error.message : "AI is unavailable",
      }),
  });

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
      <div className="space-y-4">
        {draftMeta.restored ? (
          <Alert
            tone="warning"
            title="Restored an unsaved draft"
            icon={<InfoIcon size={16} />}
            action={
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  draftMeta.clear();
                  window.location.reload();
                }}
              >
                Start fresh
              </Button>
            }
          >
            You left the composer without saving, so what you had typed has been brought back.
          </Alert>
        ) : null}

        {notice ? (
          <Alert
            tone={notice.tone}
            title={notice.text}
            icon={notice.tone === "good" ? <CheckIcon size={16} /> : <AlertIcon size={16} />}
          />
        ) : null}

        <Card>
          <CardHeader
            title="Destinations"
            icon={<PlatformIcon platform="globe" size={15} />}
            description="Pick the accounts this post goes to. Each one is validated against its own rules."
          />
          <div className="flex flex-wrap gap-2 p-5">
            {usable.length === 0 ? (
              <p className="text-xs text-[var(--ink-muted)]">
                No enabled accounts. Connect one from the connection center first.
              </p>
            ) : (
              usable.map((account) => {
                const selected = targets.some((target) => target.accountId === account.id);
                const color = platformColor(account.platform);
                return (
                  <Tooltip
                    key={account.id}
                    label={
                      <span>
                        <span className="font-medium">{platformLabel(account.platform)}</span>
                        <br />
                        {account.handle}
                      </span>
                    }
                  >
                    <button
                      type="button"
                      onClick={() => toggleAccount(account)}
                      aria-pressed={selected}
                      aria-label={`${platformLabel(account.platform)}, ${account.handle}`}
                      className="relative grid h-11 w-11 place-items-center rounded-[var(--radius-lg)] border transition-all duration-[var(--duration-fast)] ease-[var(--ease-out)] hover:-translate-y-0.5 hover:shadow-[var(--shadow-2)]"
                      style={{
                        borderColor: selected ? color : "var(--border-hairline)",
                        background: selected
                          ? `color-mix(in srgb, ${color} 14%, transparent)`
                          : "var(--surface-2)",
                        color: selected ? color : "var(--ink-muted)",
                      }}
                    >
                      <PlatformIcon platform={account.platform} size={19} />
                      {selected ? (
                        <span
                          aria-hidden
                          className="absolute -right-1 -top-1 grid h-4 w-4 place-items-center rounded-full text-[var(--brand-contrast)]"
                          style={{ background: color }}
                        >
                          <CheckIcon size={10} />
                        </span>
                      ) : null}
                    </button>
                  </Tooltip>
                                );
              })
            )}
          </div>
        </Card>

        <Card>
          <Tabs value={activeTab} onValueChange={setActiveTab}>
            <TabsList className="px-3">
              <TabTrigger value="master">Master</TabTrigger>
              {targets.map((target) => {
                const capability = capabilityByPlatform.get(target.platform);
                const body = target.body ?? masterBody;
                const length = effectiveLength(body, capability?.text.link_counts_as_chars ?? 0);
                const over = capability?.text.max_chars ? length > capability.text.max_chars : false;
                return (
                  <TabTrigger key={target.accountId} value={target.accountId}>
                    <span className="inline-flex items-center gap-1.5">
                      <span style={{ color: platformColor(target.platform) }}>
                        <PlatformIcon platform={target.platform} size={13} />
                      </span>
                      {platformLabel(target.platform)}
                      {over ? (
                        <span className="text-[var(--status-critical)]">
                          <AlertIcon size={12} />
                        </span>
                      ) : null}
                    </span>
                  </TabTrigger>
                );
              })}
            </TabsList>

            <TabPanel value="master" className="space-y-4 p-5">
              <div className="rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3.5 py-3">
              <p className="text-[12px] font-medium">What the master message is for</p>
              <p className="mt-1 text-[11px] leading-relaxed text-[var(--ink-muted)]">
                Write once here and every selected platform inherits it. Open a platform tab to
                change only that platform, and the tab keeps its own copy from then on. The
                counters above compare this text against each platform's real limit, so you can
                see who will be over before anything is queued.
              </p>
            </div>

            <Field label="Internal title" htmlFor="title" hint="Only your team sees this.">
                <Input
                  id="title"
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="Spring harvest launch"
                />
              </Field>

              <Field
                label="Master message"
                htmlFor="master"
                hint="Every platform starts from this. Open a platform tab to write a variant."
              >
                <Textarea
                  id="master"
                  rows={7}
                  value={masterBody}
                  onChange={(event) => setMasterBody(event.target.value)}
                  placeholder="The Huila lot landed this morning."
                />
              </Field>

              <div className="flex flex-wrap gap-2">
                {targets.map((target) => {
                  const capability = capabilityByPlatform.get(target.platform);
                  if (!capability) return null;
                  const body = target.body ?? masterBody;
                  const length = effectiveLength(body, capability.text.link_counts_as_chars);
                  const limit = capability.text.max_chars;
                  const ratio = limit ? length / limit : 0;
                  return (
                    <span
                      key={target.accountId}
                      className="inline-flex items-center gap-1.5 rounded-[var(--radius-pill)] bg-[var(--surface-3)] px-2.5 py-1 text-[11px]"
                      style={{
                        color:
                          ratio > 1
                            ? "var(--status-critical)"
                            : ratio > 0.9
                              ? "var(--status-warning)"
                              : "var(--ink-secondary)",
                      }}
                    >
                      <PlatformIcon platform={target.platform} size={12} />
                      <span className="tabular">
                        {length}
                        {limit ? ` / ${limit}` : ""}
                      </span>
                    </span>
                  );
                })}
              </div>
            </TabPanel>

            {targets.map((target) => {
              const capability = capabilityByPlatform.get(target.platform);
              const account = usable.find((item) => item.id === target.accountId);
              if (!capability || !account) return null;
              const body = target.body ?? masterBody;
              const length = effectiveLength(body, capability.text.link_counts_as_chars);
              const hashtags = countHashtags(body);
              const platformIssues = issues[target.platform] ?? [];

              return (
                <TabPanel key={target.accountId} value={target.accountId} className="space-y-4 p-5">
                  {platformIssues.length ? (
                    <ul className="space-y-1.5">
                      {platformIssues.map((issue) => (
                        <li key={issue.code}>
                          <Alert
                            tone={issue.severity === "error" ? "critical" : "warning"}
                            title={issue.message}
                            icon={
                              issue.severity === "error" ? (
                                <AlertIcon size={14} />
                              ) : (
                                <InfoIcon size={14} />
                              )
                            }
                          />
                        </li>
                      ))}
                    </ul>
                  ) : null}

                  <Field
                    label={`${capability.label} message`}
                    hint={
                      capability.text.links_clickable
                        ? undefined
                        : "Links here are not clickable on this platform."
                    }
                    action={
                      <span
                        className="tabular text-[11px]"
                        style={{
                          color:
                            capability.text.max_chars && length > capability.text.max_chars
                              ? "var(--status-critical)"
                              : "var(--ink-muted)",
                        }}
                      >
                        {length}
                        {capability.text.max_chars ? ` / ${capability.text.max_chars}` : ""}
                        {capability.text.hashtag_limit
                          ? ` · ${hashtags}/${capability.text.hashtag_limit} tags`
                          : ""}
                      </span>
                    }
                  >
                    <Textarea
                      rows={6}
                      value={body}
                      onChange={(event) =>
                        updateTarget(target.accountId, { body: event.target.value })
                      }
                    />
                  </Field>

                  <div className="grid gap-3 sm:grid-cols-2">
                    {capability.variants.length > 1 ? (
                      <Field label="Format">
                        <Select
                          value={target.variant ?? ""}
                          onChange={(event) =>
                            updateTarget(target.accountId, { variant: event.target.value })
                          }
                        >
                          {capability.variants.map((variant) => (
                            <option key={variant} value={variant}>
                              {variant}
                            </option>
                          ))}
                        </Select>
                      </Field>
                    ) : null}

                    {capability.requires_target ? (
                      <Field label={capability.target_kind || "Destination"}>
                        <Select
                          value={target.platformTargetId ?? ""}
                          onChange={(event) =>
                            updateTarget(target.accountId, {
                              platformTargetId: event.target.value || null,
                            })
                          }
                        >
                          <option value="">Select one</option>
                          {account.targets.map((item) => (
                            <option key={item.id} value={item.id}>
                              {item.name}
                            </option>
                          ))}
                        </Select>
                      </Field>
                    ) : null}

                    {Object.entries(capability.options).map(([key, rule]) => (
                      <Field
                        key={key}
                        label={key.replace(/_/g, " ")}
                        hint={rule.help ?? rule.message}
                      >
                        {rule.choices ? (
                          <Select
                            value={String(target.options[key] ?? "")}
                            onChange={(event) =>
                              updateTarget(target.accountId, {
                                options: {
                                  ...target.options,
                                  [key]:
                                    event.target.value === "true"
                                      ? true
                                      : event.target.value === "false"
                                        ? false
                                        : event.target.value,
                                },
                              })
                            }
                          >
                            <option value="">Not set</option>
                            {rule.choices.map((choice) => (
                              <option key={String(choice)} value={String(choice)}>
                                {String(choice)}
                              </option>
                            ))}
                          </Select>
                        ) : (
                          <Input
                            value={String(target.options[key] ?? "")}
                            onChange={(event) =>
                              updateTarget(target.accountId, {
                                options: { ...target.options, [key]: event.target.value },
                              })
                            }
                          />
                        )}
                      </Field>
                    ))}
                  </div>

                  <Field
                    label="Media"
                    hint={
                      capability.media.required
                        ? `Required. Up to ${capability.media.max_count} attachments.`
                        : `Optional. Up to ${capability.media.max_count} attachments.`
                    }
                  >
                    <div className="flex flex-wrap gap-2">
                      {media.length === 0 ? (
                        <p className="text-xs text-[var(--ink-muted)]">
                          No media in the library yet.
                        </p>
                      ) : (
                        media.map((asset) => {
                          const selected = target.mediaIds.includes(asset.id);
                          return (
                            <button
                              key={asset.id}
                              type="button"
                              aria-pressed={selected}
                              onClick={() =>
                                updateTarget(target.accountId, {
                                  mediaIds: selected
                                    ? target.mediaIds.filter((id) => id !== asset.id)
                                    : [...target.mediaIds, asset.id].slice(
                                        0,
                                        capability.media.max_count,
                                      ),
                                })
                              }
                              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border px-2.5 py-1.5 text-[11px] transition-colors duration-[var(--duration-fast)]"
                              style={{
                                borderColor: selected ? "var(--brand)" : "var(--border-hairline)",
                                background: selected ? "var(--brand-soft)" : "var(--surface-2)",
                                color: selected ? "var(--brand-ink)" : "var(--ink-secondary)",
                              }}
                            >
                              <MediaIcon size={12} />
                              <span className="max-w-[130px] truncate">{asset.filename}</span>
                            </button>
                          );
                        })
                      )}
                    </div>
                  </Field>

                  {capability.notes.length ? (
                    <details>
                      <summary className="cursor-pointer text-[11px] text-[var(--ink-muted)] hover:text-[var(--ink-primary)]">
                        {capability.label} publishing rules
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
                </TabPanel>
              );
            })}
          </Tabs>
        </Card>
      </div>

      <div className="space-y-4">
        <Card>
          <CardHeader title="Schedule" icon={<CalendarIcon size={15} />} />
          <div className="space-y-4 p-5">
            <Field
              label="Publish at"
              hint={`Interpreted in ${workspace.timezone}, the workspace timezone.`}
            >
              <DateTimePicker
                value={scheduledAt}
                onChange={setScheduledAt}
                timeZone={workspace.timezone}
                minimum={minimumWallClock(workspace.timezone)}
              />
            </Field>

            {scheduledAt ? (
              <div className="flex items-baseline justify-between gap-2 rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3 py-2 text-[11px]">
                <span className="text-[var(--ink-muted)]">Stored as</span>
                <span className="tabular text-[var(--ink-secondary)]">
                  {formatIn(
                    wallClockToUtc(scheduledAt, workspace.timezone),
                    "UTC",
                    "yyyy-MM-dd HH:mm",
                  )}{" "}
                  UTC
                </span>
              </div>
            ) : (
              <TimezoneNotice timeZone={workspace.timezone} />
            )}

            {estimatedCost > 0 ? (
              <Alert tone="warning" title={`Estimated cost ${usd(estimatedCost)}`} icon={<DollarIcon size={14} />}>
                X charges per post and a post containing a link costs about thirteen times a plain
                one. The budget guard runs again before dispatch.
              </Alert>
            ) : null}

            <div className="space-y-2">
              <Button
                variant="primary"
                size="lg"
                className="w-full justify-center"
                disabled={targets.length === 0}
                loading={save.isPending && save.variables === "schedule"}
                onClick={() => save.mutate("schedule")}
              >
                <SendIcon size={15} />
                Schedule post
              </Button>
              {workspace.approval_required ? (
                <Button
                  variant="secondary"
                  className="w-full justify-center"
                  disabled={targets.length === 0}
                  loading={save.isPending && save.variables === "review"}
                  onClick={() => save.mutate("review")}
                >
                  Submit for review
                </Button>
              ) : null}
              <Button
                variant="ghost"
                className="w-full justify-center"
                disabled={targets.length === 0}
                loading={save.isPending && save.variables === "draft"}
                onClick={() => save.mutate("draft")}
              >
                Save as draft
              </Button>
            </div>

            {workspace.approval_required ? (
              <p className="text-[11px] leading-relaxed text-[var(--ink-muted)]">
                This workspace requires approval, so scheduling is only possible once an approver
                signs off.
              </p>
            ) : null}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="AI assist"
            icon={<SparkIcon size={15} />}
            description="Runs only when you press the button. Never automatic."
          />
          <div className="space-y-3 p-5">
            {aiStatus.enabled ? (
              <>
                <Field label="Campaign brief" htmlFor="brief">
                  <Textarea
                    id="brief"
                    rows={3}
                    value={aiBrief}
                    onChange={(event) => setAiBrief(event.target.value)}
                    placeholder="New Huila single origin, stone fruit and cane sugar, ships Friday"
                  />
                </Field>
                <Button
                  variant="secondary"
                  className="w-full justify-center"
                  disabled={targets.length === 0}
                  loading={generate.isPending}
                  onClick={() => generate.mutate()}
                >
                  <SparkIcon size={14} />
                  Generate a variant per platform
                </Button>
              </>
            ) : (
              <p className="text-xs leading-relaxed text-[var(--ink-muted)]">
                AI is turned off. Set <code className="rounded bg-[var(--surface-3)] px-1">AI_PROVIDER=gemini</code>{" "}
                and add <code className="rounded bg-[var(--surface-3)] px-1">GEMINI_API_KEY</code> to
                switch it on. Everything else works without it.
              </p>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader title="Selected" icon={<CheckIcon size={15} />} />
          <div className="p-5">
            {targets.length === 0 ? (
              <p className="text-xs text-[var(--ink-muted)]">Nothing selected yet.</p>
            ) : (
              <ul className="space-y-2">
                {targets.map((target) => {
                  const capability = capabilityByPlatform.get(target.platform);
                  const body = target.body ?? masterBody;
                  const length = effectiveLength(body, capability?.text.link_counts_as_chars ?? 0);
                  const over = capability?.text.max_chars
                    ? length > capability.text.max_chars
                    : false;
                  const needsMedia = capability?.media.required && target.mediaIds.length === 0;
                  const needsTarget = capability?.requires_target && !target.platformTargetId;
                  const ok = !over && !needsMedia && !needsTarget;

                  return (
                    <li
                      key={target.accountId}
                      className="flex items-center justify-between gap-2 text-xs"
                    >
                      <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)]">
                        <span style={{ color: platformColor(target.platform) }}>
                          <PlatformIcon platform={target.platform} size={13} />
                        </span>
                        {platformLabel(target.platform)}
                      </span>
                      <Badge tone={ok ? "good" : "critical"}>
                        {ok
                          ? "Ready"
                          : over
                            ? "Too long"
                            : needsMedia
                              ? "Needs media"
                              : "Needs destination"}
                      </Badge>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
