"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { FlowBuilder } from "@/components/automation/flow-builder";
import { RunHistory } from "@/components/automation/run-history";
import {
  AlertIcon,
  CheckIcon,
  ChevronDownIcon,
  ClockIcon,
  CursorClickIcon,
  EyeIcon,
  FilterIcon,
  FlowIcon,
  InfoIcon,
  PauseIcon,
  PlayIcon,
  PlusIcon,
  SendIcon,
  ShieldIcon,
} from "@/components/icons";
import { Alert, Badge, Button, Card, CardHeader, EmptyState, Tooltip } from "@/components/ui";
import { apiFetch } from "@/lib/api-client";
import { relativeTime } from "@/lib/format";
import { platformColor, platformLabel } from "@/lib/platforms";

export type Catalog = {
  triggers: string[];
  conditions: string[];
  actions: string[];
  flow: string[];
  platform_capabilities: Record<
    string,
    {
      label: string;
      color_slot: number;
      comments: boolean;
      dm: boolean;
      private_reply: boolean;
      dm_window_hours: number | null;
      can_hide_comments: boolean;
      can_delete_comments: boolean;
      can_like_comments: boolean;
      human_only_outside_window: boolean;
    }
  >;
};

export type Automation = {
  id: string;
  name: string;
  description: string | null;
  trigger: string;
  platforms: string[];
  graph: { nodes: never[]; edges: never[] };
  is_enabled: boolean;
  dry_run: boolean;
  version: number;
  cooldown_seconds: number;
  max_runs_per_contact_per_day: number;
  max_runs_per_day: number;
  halted_at: string | null;
  halted_reason: string | null;
  last_run_at: string | null;
  run_count: number;
};

const STARTER_GRAPH = {
  nodes: [
    { id: "trigger", type: "trigger", kind: "comment_created", position: { x: 40, y: 140 } },
    {
      id: "keyword",
      type: "condition",
      kind: "keyword",
      config: { keywords: ["price", "cost"] },
      position: { x: 300, y: 140 },
    },
    {
      id: "window",
      type: "condition",
      kind: "dm_window_open",
      config: {},
      position: { x: 560, y: 60 },
    },
    {
      id: "send",
      type: "action",
      kind: "private_reply",
      config: { body: "Just sent you the price list in a message." },
      position: { x: 820, y: 20 },
    },
    {
      id: "assign",
      type: "action",
      kind: "assign_human",
      config: {},
      position: { x: 820, y: 160 },
    },
    { id: "end", type: "flow", kind: "end", position: { x: 1080, y: 100 } },
  ],
  edges: [
    { from: "trigger", to: "keyword", label: "next" },
    { from: "keyword", to: "window", label: "yes" },
    { from: "keyword", to: "end", label: "no" },
    { from: "window", to: "send", label: "yes" },
    { from: "window", to: "assign", label: "no" },
    { from: "send", to: "end", label: "next" },
    { from: "assign", to: "end", label: "next" },
  ],
};

const GUIDE_STEPS = [
  {
    title: "Pick what starts it",
    body: "Every automation begins with one trigger: a new comment, a direct message, a mention, a keyword, or a schedule. The trigger decides which platforms the flow can run on, so choose it before anything else.",
    icon: CursorClickIcon,
  },
  {
    title: "Narrow it with conditions",
    body: "Conditions are the filter between the trigger and the action. Match a keyword or regex, check sentiment or intent, restrict to business hours, or ask whether this contact has already been messaged today. A branch with no matching condition simply ends the run.",
    icon: FilterIcon,
  },
  {
    title: "Choose the action",
    body: "Reply publicly, private-reply from a comment into a DM, hide or delete a comment, assign the conversation to a person, tag it, notify your team, or generate a draft with AI. Actions the platform does not support are hidden for that trigger.",
    icon: SendIcon,
  },
  {
    title: "Keep dry run on until the trace looks right",
    body: "In dry run the whole graph executes and every action is recorded without being sent. Open a run and read the per-node trace: you will see exactly which condition matched and what would have gone out. Turn dry run off only once that reads correctly.",
    icon: EyeIcon,
  },
  {
    title: "Trust the guard rails",
    body: "A per-conversation cooldown and a per-contact daily cap are enforced by the engine, not by you. Outside a platform's messaging window an automated send is impossible, so it becomes a draft assigned to a human instead. Every automated message is stamped as machine-sent so analytics can separate it from your team's replies.",
    icon: ShieldIcon,
  },
];

function AutomationGuide() {
  return (
    <details className="group rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-1)] open:shadow-[var(--shadow-1)]">
      <summary className="flex cursor-pointer list-none items-center gap-2.5 px-5 py-3.5 transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-2)]">
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-[var(--radius-md)] bg-[var(--brand-soft)] text-[var(--brand-ink)]">
          <InfoIcon size={14} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[13px] font-semibold">How automations work</span>
          <span className="block text-[11px] text-[var(--ink-muted)]">
            Five things to understand before you build your first one.
          </span>
        </span>
        <span className="shrink-0 text-[var(--ink-muted)] transition-transform duration-[var(--duration-fast)] group-open:rotate-180">
          <ChevronDownIcon size={15} />
        </span>
      </summary>

      <ol className="grid gap-px border-t border-[var(--border-hairline)] bg-[var(--border-hairline)] md:grid-cols-2 xl:grid-cols-3">
        {GUIDE_STEPS.map((step, index) => (
          <li key={step.title} className="bg-[var(--surface-1)] p-5">
            <div className="flex items-center gap-2">
              <span className="tabular grid h-5 w-5 place-items-center rounded-full bg-[var(--surface-3)] text-[10px] font-semibold text-[var(--ink-secondary)]">
                {index + 1}
              </span>
              <span className="text-[var(--brand)]">
                <step.icon size={14} />
              </span>
              <span className="text-[12px] font-semibold">{step.title}</span>
            </div>
            <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--ink-muted)]">{step.body}</p>
          </li>
        ))}
        <li className="bg-[var(--surface-1)] p-5">
          <p className="text-[12px] font-semibold">Start from the template</p>
          <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--ink-muted)]">
            New automation gives you a working price-question flow with dry run already on. Change
            the keyword and the reply text, watch one run, then enable it. That is the whole loop.
          </p>
        </li>
      </ol>
    </details>
  );
}

export function AutomationList({
  initial,
  catalog,
}: {
  initial: Automation[];
  catalog: Catalog;
}) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<Automation | null>(null);
  const [history, setHistory] = useState<{ id: string; name: string } | null>(null);

  const { data: automations = initial } = useQuery({
    queryKey: ["automations"],
    queryFn: () => apiFetch<Automation[]>("/automations"),
    initialData: initial,
  });

  const halt = useMutation({
    mutationFn: (id: string) => apiFetch(`/automations/${id}/halt`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["automations"] }),
  });

  const resume = useMutation({
    mutationFn: (id: string) => apiFetch(`/automations/${id}/resume`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["automations"] }),
  });

  if (editing) {
    return (
      <FlowBuilder
        automation={editing}
        catalog={catalog}
        onClose={() => {
          setEditing(null);
          queryClient.invalidateQueries({ queryKey: ["automations"] });
        }}
      />
    );
  }

  return (
    <div className="space-y-4">
      <AutomationGuide />

      <div className="flex justify-end">
        <Button
          variant="primary"
          onClick={() =>
            setEditing({
              id: "",
              name: "Price question to private reply",
              description:
                "When a comment mentions price, send the price list privately if the window is open, otherwise hand it to a person.",
              trigger: "comment_created",
              platforms: ["instagram"],
              graph: STARTER_GRAPH as never,
              is_enabled: false,
              dry_run: true,
              version: 1,
              cooldown_seconds: 300,
              max_runs_per_contact_per_day: 3,
              max_runs_per_day: 500,
              halted_at: null,
              halted_reason: null,
              last_run_at: null,
              run_count: 0,
            })
          }
        >
          <PlusIcon size={15} />
          New automation
        </Button>
      </div>

      {automations.length === 0 ? (
        <Card>
          <EmptyState
            icon={<FlowIcon size={20} />}
            title="No automations yet"
            description="Start from the price-question template. It ships in dry-run mode, so you can watch the trace before anything is sent."
          />
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {automations.map((automation) => (
            <Card key={automation.id}>
              <CardHeader
                title={automation.name}
                icon={<FlowIcon size={15} />}
                description={automation.description ?? undefined}
                action={
                  <div className="flex items-center gap-1.5">
                    {automation.dry_run ? <Badge tone="warning">Dry run</Badge> : null}
                    <Badge tone={automation.halted_at ? "critical" : automation.is_enabled ? "good" : "neutral"}>
                      {automation.halted_at ? "Halted" : automation.is_enabled ? "Live" : "Off"}
                    </Badge>
                  </div>
                }
              />
              <div className="space-y-3 px-5 py-4 text-xs">
                {automation.halted_reason ? (
                  <Alert tone="critical" title={automation.halted_reason} icon={<AlertIcon size={14} />} />
                ) : null}

                <dl className="grid grid-cols-3 gap-3">
                  <div>
                    <dt className="text-[11px] text-[var(--ink-muted)]">Trigger</dt>
                    <dd className="mt-0.5 font-medium">
                      {automation.trigger.replace(/_/g, " ")}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-[var(--ink-muted)]">Runs</dt>
                    <dd className="tabular mt-0.5 font-medium">{automation.run_count}</dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-[var(--ink-muted)]">Last run</dt>
                    <dd className="mt-0.5 font-medium">{relativeTime(automation.last_run_at)}</dd>
                  </div>
                </dl>

                <div className="flex flex-wrap gap-1.5">
                  {automation.platforms.map((platform) => (
                    <span
                      key={platform}
                      className="inline-flex items-center gap-1.5 rounded-[var(--radius-pill)] px-2 py-0.5 text-[11px]"
                      style={{
                        background: `color-mix(in srgb, ${platformColor(platform)} 12%, transparent)`,
                        color: platformColor(platform),
                      }}
                    >
                      {platformLabel(platform)}
                    </span>
                  ))}
                </div>

                <Tooltip label="Guard rails run before every send, on top of whatever the flow says.">
                  <p className="flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)]">
                    <ShieldIcon size={12} />
                    {automation.cooldown_seconds}s cooldown ·{" "}
                    {automation.max_runs_per_contact_per_day} per contact per day
                  </p>
                </Tooltip>
              </div>

              <div className="flex flex-wrap gap-2 border-t border-[var(--border-hairline)] px-5 py-3">
                <Button size="sm" variant="secondary" onClick={() => setEditing(automation)}>
                  Open builder
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setHistory({ id: automation.id, name: automation.name })}
                >
                  <ClockIcon size={12} />
                  Run history
                </Button>
                {automation.halted_at ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    loading={resume.isPending && resume.variables === automation.id}
                    onClick={() => resume.mutate(automation.id)}
                  >
                    <PlayIcon size={12} />
                    Resume
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="text-[var(--status-critical)]"
                    loading={halt.isPending && halt.variables === automation.id}
                    onClick={() => halt.mutate(automation.id)}
                  >
                    <PauseIcon size={12} />
                    Kill switch
                  </Button>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      <RunHistory
        automationId={history?.id ?? null}
        automationName={history?.name ?? ""}
        onClose={() => setHistory(null)}
      />
    </div>
  );
}
