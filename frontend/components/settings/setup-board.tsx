"use client";

import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import {
  AlertIcon,
  CheckIcon,
  CopyIcon,
  DatabaseIcon,
  EyeIcon,
  EyeOffIcon,
  InfoIcon,
  PlatformIcon,
  ShieldIcon,
  SparkIcon,
  UsersIcon,
} from "@/components/icons";
import {
  Alert,
  Avatar,
  Badge,
  Button,
  Card,
  CardHeader,
  Field,
  Input,
  Select,
  Textarea,
  Toggle,
  Tooltip,
} from "@/components/ui";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { compactNumber, percent } from "@/lib/format";
import { platformColor } from "@/lib/platforms";
import { TimezoneNotice, TimezoneSelect } from "@/components/ui/timezone-select";
import { formatIn } from "@/lib/timezone";

type PlatformSetup = {
  platform: string;
  label: string;
  configured: boolean;
  using_mock: boolean;
  redirect_uri: string;
  scopes: string[];
  notes: string[];
  fields: { env: string; label: string; secret: boolean; configured: boolean; preview: string; help?: string }[];
};

export function SetupBoard({
  settings,
  platforms,
  members,
  ai,
  session,
}: {
  settings: {
    workspace: {
      name: string;
      slug: string;
      timezone: string;
      approval_required: boolean;
      brand_voice: string | null;
    };
    environment: Record<string, unknown>;
  };
  platforms: PlatformSetup[];
  members: { id: string; user: { id: string; full_name: string; email: string }; role: string }[];
  session: {
    user: { id: string; full_name: string };
    permissions: string[];
    impersonating: { full_name: string; email: string } | null;
  };
  ai: {
    enabled: boolean;
    provider: string;
    model: string | null;
    total_tokens: number;
    budget_tokens: number;
    calls: number;
    cached_calls: number;
  };
}) {
  const [form, setForm] = useState(settings.workspace);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const firstRender = useRef(true);
  const [switchTarget, setSwitchTarget] = useState<string | null>(null);
  const [switchError, setSwitchError] = useState<string | null>(null);

  const canManageMembers = session.permissions.includes("member:manage");

  const switchUser = useMutation({
    mutationFn: (userId: string | null) => {
      setSwitchTarget(userId);
      return apiFetch(
        userId ? `/auth/impersonate/${userId}` : "/auth/impersonate/stop",
        { method: "POST" },
      );
    },
    onSuccess: () => window.location.assign("/"),
    onError: (exception) =>
      setSwitchError(
        exception instanceof ApiClientError ? exception.message : "Could not switch account",
      ),
  });

  const save = useMutation({
    mutationFn: (patch: Partial<typeof form>) =>
      apiFetch("/workspace", { method: "PATCH", body: patch }),
    onMutate: () => setSaveState("saving"),
    onSuccess: () => {
      setSaveState("saved");
      setError(null);
      window.setTimeout(() => setSaveState("idle"), 2000);
    },
    onError: (exception) => {
      setSaveState("error");
      setError(exception instanceof ApiClientError ? exception.message : "Could not save");
    },
  });

  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      save.mutate({
        name: form.name,
        timezone: form.timezone,
        approval_required: form.approval_required,
        brand_voice: form.brand_voice ?? "",
      });
    }, 800);
    return () => {
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [form]);

  return (
    <div className="space-y-4">
      {error ? <Alert tone="critical" title={error} icon={<AlertIcon size={15} />} /> : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Workspace"
            icon={<DatabaseIcon size={15} />}
            action={
              <Badge tone={saveState === "error" ? "critical" : saveState === "saved" ? "good" : "neutral"}>
                {saveState === "saving"
                  ? "Saving"
                  : saveState === "saved"
                    ? "Saved"
                    : saveState === "error"
                      ? "Not saved"
                      : "Autosave on"}
              </Badge>
            }
          />
          <div className="space-y-4 p-5">
            <Field label="Name">
              <Input
                value={form.name}
                onChange={(event) => setForm({ ...form, name: event.target.value })}
              />
            </Field>
            <Field
              label="Workspace timezone"
              hint="Every scheduled time, calendar day and best-time slot is interpreted in this zone, whatever server the platform runs on."
            >
              <TimezoneSelect
                value={form.timezone}
                onChange={(next) => setForm({ ...form, timezone: next })}
              />
            </Field>

            <div className="rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3 py-2.5">
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-[11px] text-[var(--ink-muted)]">
                  Current time in this workspace
                </span>
                <span className="tabular text-[13px] font-medium">
                  {formatIn(new Date(), form.timezone, "EEE d MMM, HH:mm")}
                </span>
              </div>
              <div className="mt-1">
                <TimezoneNotice timeZone={form.timezone} />
              </div>
            </div>
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-medium text-[var(--ink-secondary)]">Require approval</p>
                <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--ink-muted)]">
                  When on, a post cannot be scheduled until an approver signs off.
                </p>
              </div>
              <Toggle
                label="Require approval"
                checked={form.approval_required}
                onChange={(next) => setForm({ ...form, approval_required: next })}
              />
            </div>
            <Field
              label="Brand voice"
              hint="Passed to the AI on every generation, alongside a hard no-emoji rule."
            >
              <Textarea
                rows={3}
                value={form.brand_voice ?? ""}
                onChange={(event) => setForm({ ...form, brand_voice: event.target.value })}
              />
            </Field>
          </div>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader
              title="AI provider"
              icon={<SparkIcon size={15} />}
              action={<Badge tone={ai.enabled ? "good" : "neutral"}>{ai.enabled ? "On" : "Off"}</Badge>}
            />
            <div className="space-y-3 p-5 text-xs">
              {ai.enabled ? (
                <>
                  <dl className="grid grid-cols-2 gap-3">
                    <Stat label="Provider" value={ai.provider} />
                    <Stat label="Model" value={ai.model ?? "—"} />
                    <Stat label="Calls" value={String(ai.calls)} />
                    <Stat label="Served from cache" value={String(ai.cached_calls)} />
                  </dl>
                  <div>
                    <p className="mb-1 flex items-center justify-between text-[11px]">
                      <span className="text-[var(--ink-secondary)]">Token budget</span>
                      <span className="tabular font-medium">
                        {compactNumber(ai.total_tokens)} of {compactNumber(ai.budget_tokens)}
                      </span>
                    </p>
                    <div className="h-1.5 overflow-hidden rounded-[var(--radius-pill)] bg-[var(--surface-3)]">
                      <div
                        className="h-full bg-[var(--brand)]"
                        style={{
                          width: percent(
                            Math.min(1, ai.total_tokens / Math.max(1, ai.budget_tokens)),
                            0,
                          ),
                        }}
                      />
                    </div>
                  </div>
                </>
              ) : (
                <p className="leading-relaxed text-[var(--ink-muted)]">
                  Set <Code>AI_PROVIDER=gemini</Code> and <Code>GEMINI_API_KEY</Code> in{" "}
                  <Code>.env</Code>, then restart the backend. Everything else works without a key,
                  and comment classification falls back to a keyword heuristic.
                </p>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Team"
              icon={<UsersIcon size={15} />}
              description="Switch into a teammate's view to see exactly what they see, then return to your own account."
            />

            {session.impersonating ? (
              <div className="border-b border-[var(--border-hairline)] px-5 py-3">
                <Alert
                  tone="warning"
                  title={`Viewing as ${session.user.full_name}`}
                  icon={<EyeIcon size={14} />}
                  action={
                    <Button size="sm" variant="secondary" onClick={() => switchUser.mutate(null)} loading={switchUser.isPending}>
                      Return to my account
                    </Button>
                  }
                >
                  Every page is rendered with this account&apos;s permissions, not your own. You are
                  really signed in as {session.impersonating.email}, and everything you do is
                  recorded in the audit log against that account.
                </Alert>
              </div>
            ) : null}

            {switchError ? (
              <div className="px-5 pt-3">
                <Alert tone="critical" title="Could not switch" icon={<AlertIcon size={14} />}>
                  {switchError}
                </Alert>
              </div>
            ) : null}

            <ul className="divide-y divide-[var(--border-hairline)]">
              {members.map((member) => {
                const isSelf = member.user.id === session.user.id;
                const canSwitch =
                  canManageMembers && !isSelf && !session.impersonating;
                return (
                  <li key={member.id} className="flex items-center gap-2.5 px-5 py-2.5">
                    <Avatar name={member.user.full_name} size={26} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[12px] font-medium">
                        {member.user.full_name}
                      </span>
                      <span className="block truncate text-[11px] text-[var(--ink-muted)]">
                        {member.user.email}
                      </span>
                    </span>
                    <Badge tone={isSelf ? "good" : "neutral"}>{isSelf ? "You" : member.role}</Badge>
                    {canSwitch ? (
                      <Tooltip label={`View the platform as ${member.user.full_name}`}>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => switchUser.mutate(member.user.id)}
                          loading={switchUser.isPending && switchTarget === member.user.id}
                        >
                          <EyeIcon size={13} />
                          View as
                        </Button>
                      </Tooltip>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </Card>
        </div>
      </div>

      <Card>
        <CardHeader
          title="Platform credentials"
          icon={<ShieldIcon size={15} />}
          description="These live in .env on the server and are never sent to the browser. Without them the platform runs on its simulated adapters."
        />
        <div className="grid gap-px bg-[var(--border-hairline)] md:grid-cols-2 xl:grid-cols-3">
          {platforms.map((platform) => (
            <div key={platform.platform} className="space-y-3 bg-[var(--surface-1)] p-5">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2">
                  <span style={{ color: platformColor(platform.platform) }}>
                    <PlatformIcon platform={platform.platform} size={16} />
                  </span>
                  <span className="text-[13px] font-semibold">{platform.label}</span>
                </span>
                <Badge tone={platform.configured ? "good" : "warning"}>
                  {platform.configured ? "Live" : "Simulated"}
                </Badge>
              </div>

              <ul className="space-y-2">
                {platform.fields.map((field) => (
                  <li key={field.env}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] text-[var(--ink-secondary)]">{field.label}</span>
                      {field.configured ? (
                        <span className="text-[var(--status-good)]">
                          <CheckIcon size={12} />
                        </span>
                      ) : (
                        <span className="text-[10px] text-[var(--ink-muted)]">Not set</span>
                      )}
                    </div>
                    <SecretPreview env={field.env} preview={field.preview} secret={field.secret} />
                    {field.help ? (
                      <p className="mt-0.5 text-[10px] leading-relaxed text-[var(--ink-muted)]">
                        {field.help}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>

              <Field label="Redirect URI" hint="Paste this into the platform's developer console.">
                <div className="flex items-center gap-1.5">
                  <code className="min-w-0 flex-1 truncate rounded bg-[var(--surface-3)] px-2 py-1 text-[10px]">
                    {platform.redirect_uri}
                  </code>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label="Copy redirect URI"
                    onClick={() => navigator.clipboard?.writeText(platform.redirect_uri)}
                  >
                    <CopyIcon size={12} />
                  </Button>
                </div>
              </Field>

              <details>
                <summary className="cursor-pointer text-[10px] text-[var(--ink-muted)] hover:text-[var(--ink-primary)]">
                  {platform.scopes.length} scopes requested
                </summary>
                <ul className="mt-1.5 space-y-0.5">
                  {platform.scopes.map((scope) => (
                    <li key={scope} className="break-all text-[10px] text-[var(--ink-muted)]">
                      {scope}
                    </li>
                  ))}
                </ul>
              </details>
            </div>
          ))}
        </div>
      </Card>

      <Card>
        <CardHeader
          title="Runtime"
          icon={<InfoIcon size={15} />}
          description="Read-only view of what the backend is running with."
        />
        <dl className="grid grid-cols-2 gap-4 p-5 text-xs sm:grid-cols-4">
          {Object.entries(settings.environment).map(([key, value]) => (
            <div key={key}>
              <dt className="text-[11px] text-[var(--ink-muted)]">{key.replace(/_/g, " ")}</dt>
              <dd className="mt-0.5 break-all font-medium">{String(value)}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </div>
  );
}

function SecretPreview({
  env,
  preview,
  secret,
}: {
  env: string;
  preview: string;
  secret: boolean;
}) {
  const [revealed, setRevealed] = useState(false);
  const hidden = secret && Boolean(preview);

  return (
    <div className="mt-0.5 flex items-center gap-1 rounded bg-[var(--surface-3)] px-1.5 py-0.5">
      <code className="min-w-0 flex-1 truncate text-[10px] text-[var(--ink-muted)]">
        {env}
        {preview ? ` = ${hidden && !revealed ? "•".repeat(12) : preview}` : ""}
      </code>
      {hidden ? (
        <button
          type="button"
          onClick={() => setRevealed((current) => !current)}
          aria-label={revealed ? `Hide ${env}` : `Reveal ${env}`}
          aria-pressed={revealed}
          className="grid h-4 w-4 shrink-0 place-items-center rounded text-[var(--ink-muted)] transition-colors duration-[var(--duration-fast)] hover:text-[var(--brand)]"
        >
          {revealed ? <EyeOffIcon size={11} /> : <EyeIcon size={11} />}
        </button>
      ) : null}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[11px] text-[var(--ink-muted)]">{label}</dt>
      <dd className="mt-0.5 truncate font-medium">{value}</dd>
    </div>
  );
}

function Code({ children }: { children: React.ReactNode }) {
  return (
    <code className="rounded bg-[var(--surface-3)] px-1 py-0.5 text-[10px]">{children}</code>
  );
}
