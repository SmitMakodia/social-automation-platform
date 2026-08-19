"use client";

import {
  addEdge,
  Background,
  type Connection,
  Controls,
  type Edge,
  Handle,
  MarkerType,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMutation } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";

import type { Automation, Catalog } from "@/components/automation/automation-list";
import {
  AlertIcon,
  CheckIcon,
  ChevronLeftIcon,
  ClockIcon,
  FlowIcon,
  InfoIcon,
  PlayIcon,
  PlusIcon,
  SendIcon,
  ShieldIcon,
  SparkIcon,
  TrashIcon,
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
  Textarea,
  Toggle,
  Tooltip,
} from "@/components/ui";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { PLATFORMS, platformColor, platformLabel } from "@/lib/platforms";

type FlowNodeData = {
  kind: string;
  category: "trigger" | "condition" | "action" | "flow";
  config: Record<string, unknown>;
  outcome?: string;
};

const CATEGORY_COLOR: Record<FlowNodeData["category"], string> = {
  trigger: "var(--series-3)",
  condition: "var(--series-4)",
  action: "var(--series-1)",
  flow: "var(--ink-muted)",
};

const NODE_LABEL: Record<string, string> = {
  comment_created: "New comment",
  dm_received: "New direct message",
  mention_created: "New mention",
  story_reply: "Story reply",
  follower_gained: "New follower",
  post_published: "Post published",
  post_failed: "Publish failed",
  schedule: "On a schedule",
  webhook: "Inbound webhook",
  sheet_row_added: "Sheet row added",
  manual: "Manual trigger",
  keyword: "Keyword match",
  regex: "Pattern match",
  ai_intent: "AI intent",
  sentiment: "Sentiment",
  business_hours: "Business hours",
  dm_window_open: "Messaging window open",
  first_time_contact: "First time contact",
  platform_is: "Platform is",
  already_messaged_today: "Already messaged today",
  follower_count: "Follower count",
  reply_comment: "Reply publicly",
  private_reply: "Private reply",
  send_dm: "Send direct message",
  ai_reply: "AI reply",
  like_comment: "Like comment",
  hide_comment: "Hide comment",
  delete_comment: "Delete comment",
  assign_human: "Assign to a person",
  add_tag: "Add tag",
  close_conversation: "Close conversation",
  notify: "Notify the team",
  wait: "Wait",
  webhook_call: "Call a webhook",
  branch: "Branch",
  split: "A/B split",
  end: "End",
};

function label(kind: string): string {
  return NODE_LABEL[kind] ?? kind.replace(/_/g, " ");
}

function FlowNode({ data, selected }: NodeProps<Node<FlowNodeData>>) {
  const color = CATEGORY_COLOR[data.category];
  const isCondition = data.category === "condition";

  return (
    <div
      className="min-w-[180px] rounded-[var(--radius-md)] border-2 bg-[var(--surface-1)] px-3 py-2.5 shadow-[var(--shadow-1)] transition-shadow"
      style={{
        borderColor: selected ? color : "var(--border-hairline)",
        boxShadow: data.outcome ? `0 0 0 3px color-mix(in srgb, ${color} 30%, transparent)` : undefined,
      }}
    >
      {data.category !== "trigger" ? (
        <Handle type="target" position={Position.Left} style={{ background: color, width: 8, height: 8 }} />
      ) : null}

      <div className="flex items-center gap-2">
        <span
          aria-hidden
          className="inline-block h-2 w-2 shrink-0 rounded-full"
          style={{ background: color }}
        />
        <span className="text-[11px] font-semibold">{label(data.kind)}</span>
      </div>
      <p className="mt-0.5 text-[10px] capitalize text-[var(--ink-muted)]">{data.category}</p>

      {data.outcome ? (
        <p className="mt-1 text-[10px] font-medium" style={{ color }}>
          Trace: {data.outcome}
        </p>
      ) : null}

      {data.category !== "flow" ? (
        isCondition ? (
          <>
            <Handle
              type="source"
              position={Position.Right}
              id="yes"
              style={{ top: "35%", background: "var(--status-good)", width: 8, height: 8 }}
            />
            <Handle
              type="source"
              position={Position.Right}
              id="no"
              style={{ top: "70%", background: "var(--status-critical)", width: 8, height: 8 }}
            />
          </>
        ) : (
          <Handle
            type="source"
            position={Position.Right}
            id="next"
            style={{ background: color, width: 8, height: 8 }}
          />
        )
      ) : null}
    </div>
  );
}

const NODE_TYPES = { flowNode: FlowNode };

function categoryOf(kind: string, catalog: Catalog): FlowNodeData["category"] {
  if (catalog.triggers.includes(kind)) return "trigger";
  if (catalog.conditions.includes(kind)) return "condition";
  if (catalog.actions.includes(kind)) return "action";
  return "flow";
}

export function FlowBuilder({
  automation,
  catalog,
  onClose,
}: {
  automation: Automation;
  catalog: Catalog;
  onClose: () => void;
}) {
  const initialNodes: Node<FlowNodeData>[] = (automation.graph.nodes as never[]).map(
    (raw: never, index: number) => {
      const node = raw as unknown as {
        id: string;
        kind?: string;
        type: string;
        config?: Record<string, unknown>;
        position?: { x: number; y: number };
      };
      const kind = node.kind ?? node.type;
      return {
        id: node.id,
        type: "flowNode",
        position: node.position ?? { x: 60 + index * 240, y: 120 },
        data: {
          kind,
          category: categoryOf(kind, catalog),
          config: node.config ?? {},
        },
      };
    },
  );

  const initialEdges: Edge[] = (automation.graph.edges as never[]).map((raw: never, index) => {
    const edge = raw as unknown as { from: string; to: string; label?: string };
    return {
      id: `e${index}`,
      source: edge.from,
      target: edge.to,
      sourceHandle: edge.label ?? "next",
      label: edge.label && edge.label !== "next" ? edge.label : undefined,
      markerEnd: { type: MarkerType.ArrowClosed },
      style: {
        stroke:
          edge.label === "yes"
            ? "var(--status-good)"
            : edge.label === "no"
              ? "var(--status-critical)"
              : "var(--axis-line)",
        strokeWidth: 2,
      },
    };
  });

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [meta, setMeta] = useState({
    name: automation.name,
    description: automation.description ?? "",
    trigger: automation.trigger,
    platforms: automation.platforms,
    is_enabled: automation.is_enabled,
    dry_run: automation.dry_run,
    cooldown_seconds: automation.cooldown_seconds,
    max_runs_per_contact_per_day: automation.max_runs_per_contact_per_day,
    max_runs_per_day: automation.max_runs_per_day,
  });
  const [problems, setProblems] = useState<string[]>([]);
  const [notice, setNotice] = useState<{ tone: "good" | "critical"; text: string } | null>(null);
  const [testBody, setTestBody] = useState("What is the price?");
  const [trace, setTrace] = useState<{ node_id: string; node_type: string; outcome: string; detail: Record<string, unknown> }[] | null>(null);

  const selected = nodes.find((node) => node.id === selectedId);

  const onConnect = useCallback(
    (connection: Connection) =>
      setEdges((current) =>
        addEdge(
          {
            ...connection,
            markerEnd: { type: MarkerType.ArrowClosed },
            label:
              connection.sourceHandle && connection.sourceHandle !== "next"
                ? connection.sourceHandle
                : undefined,
            style: {
              stroke:
                connection.sourceHandle === "yes"
                  ? "var(--status-good)"
                  : connection.sourceHandle === "no"
                    ? "var(--status-critical)"
                    : "var(--axis-line)",
              strokeWidth: 2,
            },
          },
          current,
        ),
      ),
    [setEdges],
  );

  function addNode(kind: string) {
    const id = `${kind}_${Math.random().toString(36).slice(2, 7)}`;
    setNodes((current) => [
      ...current,
      {
        id,
        type: "flowNode",
        position: { x: 260 + current.length * 40, y: 300 },
        data: { kind, category: categoryOf(kind, catalog), config: {} },
      },
    ]);
    setSelectedId(id);
  }

  function updateConfig(patch: Record<string, unknown>) {
    if (!selectedId) return;
    setNodes((current) =>
      current.map((node) =>
        node.id === selectedId
          ? { ...node, data: { ...node.data, config: { ...node.data.config, ...patch } } }
          : node,
      ),
    );
  }

  function serialise() {
    return {
      ...meta,
      graph: {
        nodes: nodes.map((node) => ({
          id: node.id,
          type: node.data.category,
          kind: node.data.kind,
          config: node.data.config,
          position: node.position,
        })),
        edges: edges.map((edge) => ({
          from: edge.source,
          to: edge.target,
          label: edge.sourceHandle ?? "next",
        })),
      },
    };
  }

  const save = useMutation({
    mutationFn: () => {
      const body = serialise();
      return automation.id
        ? apiFetch<Automation>(`/automations/${automation.id}`, { method: "PATCH", body })
        : apiFetch<Automation>("/automations", { method: "POST", body });
    },
    onSuccess: () => {
      setProblems([]);
      setNotice({ tone: "good", text: "Saved" });
    },
    onError: (error) => {
      if (error instanceof ApiClientError) {
        const list = (error.details as { problems?: string[] })?.problems;
        setProblems(list ?? [error.message]);
        setNotice({ tone: "critical", text: error.message });
        return;
      }
      setNotice({ tone: "critical", text: "Could not save" });
    },
  });

  const test = useMutation({
    mutationFn: async () => {
      const saved = automation.id
        ? await apiFetch<Automation>(`/automations/${automation.id}`, {
            method: "PATCH",
            body: serialise(),
          })
        : await apiFetch<Automation>("/automations", { method: "POST", body: serialise() });

      return apiFetch<{ status: string; halt_reason: string | null; trace: never[] }>(
        `/automations/${saved.id}/test`,
        { method: "POST", body: { body: testBody, platform: meta.platforms[0] ?? null } },
      );
    },
    onSuccess: (data) => {
      setTrace(data.trace as never);
      setNodes((current) =>
        current.map((node) => {
          const step = (data.trace as unknown as { node_id: string; outcome: string }[]).find(
            (entry) => entry.node_id === node.id,
          );
          return { ...node, data: { ...node.data, outcome: step?.outcome } };
        }),
      );
      setNotice({
        tone: data.status === "completed" ? "good" : "critical",
        text: data.halt_reason ?? `Dry run ${data.status}`,
      });
    },
    onError: (error) =>
      setNotice({
        tone: "critical",
        text: error instanceof ApiClientError ? error.message : "Test failed",
      }),
  });

  const capabilityWarnings = useMemo(() => {
    const warnings: string[] = [];
    for (const platform of meta.platforms) {
      const capability = catalog.platform_capabilities[platform];
      if (!capability) continue;
      for (const node of nodes) {
        if (node.data.kind === "send_dm" && !capability.dm) {
          warnings.push(`${capability.label} has no direct message API`);
        }
        if (node.data.kind === "private_reply" && !capability.private_reply) {
          warnings.push(`${capability.label} does not support private replies`);
        }
        if (node.data.kind === "hide_comment" && !capability.can_hide_comments) {
          warnings.push(`${capability.label} cannot hide comments`);
        }
      }
    }
    return [...new Set(warnings)];
  }, [meta.platforms, nodes, catalog]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" size="sm" onClick={onClose}>
          <ChevronLeftIcon size={14} />
          All automations
        </Button>
        <span className="ml-auto flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            loading={test.isPending}
            onClick={() => test.mutate()}
          >
            <PlayIcon size={13} />
            Dry run
          </Button>
          <Button variant="primary" size="sm" loading={save.isPending} onClick={() => save.mutate()}>
            <CheckIcon size={13} />
            Save
          </Button>
        </span>
      </div>

      {notice ? (
        <Alert
          tone={notice.tone}
          title={notice.text}
          icon={notice.tone === "good" ? <CheckIcon size={15} /> : <AlertIcon size={15} />}
        />
      ) : null}

      {problems.length ? (
        <Alert tone="critical" title="The flow cannot be saved" icon={<AlertIcon size={15} />}>
          <ul className="list-disc space-y-1 pl-4">
            {problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      {capabilityWarnings.length ? (
        <Alert
          tone="warning"
          title="These actions are not available on every selected platform"
          icon={<ShieldIcon size={15} />}
        >
          <ul className="list-disc space-y-1 pl-4">
            {capabilityWarnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[220px_minmax(0,1fr)_300px]">
        <Card className="h-fit">
          <CardHeader title="Add a node" icon={<PlusIcon size={14} />} />
          <div className="space-y-3 p-4">
            {(["conditions", "actions", "flow"] as const).map((group) => (
              <div key={group}>
                <p className="mb-1.5 text-[11px] font-medium capitalize text-[var(--ink-muted)]">
                  {group}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {catalog[group].map((kind) => (
                    <button
                      key={kind}
                      type="button"
                      onClick={() => addNode(kind)}
                      className="rounded-[var(--radius-pill)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-2 py-0.5 text-[10px] text-[var(--ink-secondary)] transition-colors hover:border-[var(--brand)] hover:text-[var(--ink-primary)]"
                    >
                      {label(kind)}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card className="overflow-hidden" style={{ height: 560 }}>
          <ReactFlowProvider>
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_, node) => setSelectedId(node.id)}
              nodeTypes={NODE_TYPES}
              fitView
              proOptions={{ hideAttribution: true }}
              style={{ background: "var(--surface-inset)" }}
            >
              <Background color="var(--grid-line)" gap={18} size={1} />
              <Controls showInteractive={false} />
            </ReactFlow>
          </ReactFlowProvider>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Automation" icon={<FlowIcon size={14} />} />
            <div className="space-y-3 p-4">
              <Field label="Name">
                <Input
                  value={meta.name}
                  onChange={(event) => setMeta({ ...meta, name: event.target.value })}
                />
              </Field>
              <Field label="Trigger">
                <Select
                  value={meta.trigger}
                  onChange={(event) => setMeta({ ...meta, trigger: event.target.value })}
                >
                  {catalog.triggers.map((trigger) => (
                    <option key={trigger} value={trigger}>
                      {label(trigger)}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Platforms" hint="Capability checks run against every platform you pick.">
                <div className="flex flex-wrap gap-1.5">
                  {PLATFORMS.map((platform) => {
                    const on = meta.platforms.includes(platform);
                    return (
                      <button
                        key={platform}
                        type="button"
                        onClick={() =>
                          setMeta({
                            ...meta,
                            platforms: on
                              ? meta.platforms.filter((item) => item !== platform)
                              : [...meta.platforms, platform],
                          })
                        }
                        className="rounded-[var(--radius-pill)] border px-2 py-0.5 text-[10px] transition-colors"
                        style={{
                          borderColor: on ? platformColor(platform) : "var(--border-hairline)",
                          color: on ? platformColor(platform) : "var(--ink-muted)",
                        }}
                      >
                        {platformLabel(platform)}
                      </button>
                    );
                  })}
                </div>
              </Field>

              <div className="flex items-center justify-between gap-2">
                <span className="text-xs text-[var(--ink-secondary)]">Dry run only</span>
                <Toggle
                  label="Dry run"
                  checked={meta.dry_run}
                  onChange={(next) => setMeta({ ...meta, dry_run: next })}
                />
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs text-[var(--ink-secondary)]">Enabled</span>
                <Toggle
                  label="Enabled"
                  checked={meta.is_enabled}
                  onChange={(next) => setMeta({ ...meta, is_enabled: next })}
                />
              </div>

              <Field label="Cooldown per contact (seconds)">
                <Input
                  type="number"
                  value={meta.cooldown_seconds}
                  onChange={(event) =>
                    setMeta({ ...meta, cooldown_seconds: Number(event.target.value) })
                  }
                />
              </Field>
              <Field label="Max automated messages per contact per day">
                <Input
                  type="number"
                  value={meta.max_runs_per_contact_per_day}
                  onChange={(event) =>
                    setMeta({
                      ...meta,
                      max_runs_per_contact_per_day: Number(event.target.value),
                    })
                  }
                />
              </Field>
            </div>
          </Card>

          {selected ? (
            <Card>
              <CardHeader
                title={label(selected.data.kind)}
                icon={<InfoIcon size={14} />}
                action={
                  selected.data.category !== "trigger" ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-[var(--status-critical)]"
                      onClick={() => {
                        setNodes((current) => current.filter((node) => node.id !== selectedId));
                        setEdges((current) =>
                          current.filter(
                            (edge) => edge.source !== selectedId && edge.target !== selectedId,
                          ),
                        );
                        setSelectedId(null);
                      }}
                    >
                      <TrashIcon size={12} />
                    </Button>
                  ) : null
                }
              />
              <div className="space-y-3 p-4">
                <NodeConfig node={selected} onChange={updateConfig} />
              </div>
            </Card>
          ) : null}

          <Card>
            <CardHeader title="Dry run" icon={<PlayIcon size={14} />} />
            <div className="space-y-3 p-4">
              <Field label="Incoming message">
                <Textarea
                  rows={2}
                  value={testBody}
                  onChange={(event) => setTestBody(event.target.value)}
                />
              </Field>
              {trace ? (
                <ol className="space-y-1.5">
                  {trace.map((step, index) => (
                    <li key={`${step.node_id}-${index}`} className="text-[11px]">
                      <span className="font-medium">{label(step.node_type)}</span>
                      <span className="text-[var(--ink-muted)]"> → {step.outcome}</span>
                      {step.detail && Object.keys(step.detail).length ? (
                        <pre className="mt-0.5 overflow-x-auto rounded bg-[var(--surface-3)] px-2 py-1 text-[10px] text-[var(--ink-secondary)]">
                          {JSON.stringify(step.detail, null, 1)}
                        </pre>
                      ) : null}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-[11px] leading-relaxed text-[var(--ink-muted)]">
                  A dry run walks the whole graph and records what it would have done, without
                  sending anything.
                </p>
              )}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function NodeConfig({
  node,
  onChange,
}: {
  node: Node<FlowNodeData>;
  onChange: (patch: Record<string, unknown>) => void;
}) {
  const { kind, config } = node.data;

  if (kind === "keyword") {
    return (
      <>
        <Field label="Keywords" hint="Comma separated. Case insensitive.">
          <Input
            value={((config.keywords as string[]) ?? []).join(", ")}
            onChange={(event) =>
              onChange({
                keywords: event.target.value
                  .split(",")
                  .map((item) => item.trim())
                  .filter(Boolean),
              })
            }
          />
        </Field>
        <Field label="Match">
          <Select
            value={(config.match as string) ?? "any"}
            onChange={(event) => onChange({ match: event.target.value })}
          >
            <option value="any">Any keyword</option>
            <option value="all">All keywords</option>
          </Select>
        </Field>
      </>
    );
  }

  if (kind === "regex") {
    return (
      <Field label="Pattern" hint="A regular expression, matched case insensitively.">
        <Input
          value={(config.pattern as string) ?? ""}
          onChange={(event) => onChange({ pattern: event.target.value })}
        />
      </Field>
    );
  }

  if (kind === "ai_intent") {
    return (
      <Field label="Intents" hint="Comma separated, for example question_price, complaint.">
        <Input
          value={((config.values as string[]) ?? []).join(", ")}
          onChange={(event) =>
            onChange({
              values: event.target.value
                .split(",")
                .map((item) => item.trim())
                .filter(Boolean),
            })
          }
        />
      </Field>
    );
  }

  if (["reply_comment", "private_reply", "send_dm", "notify"].includes(kind)) {
    return (
      <Field label="Message">
        <Textarea
          rows={3}
          value={(config.body as string) ?? ""}
          onChange={(event) => onChange({ body: event.target.value })}
        />
      </Field>
    );
  }

  if (kind === "ai_reply") {
    return (
      <Field label="Tone" hint="The reply is generated at run time and stripped of emoji.">
        <Input
          value={(config.tone as string) ?? "helpful"}
          onChange={(event) => onChange({ tone: event.target.value })}
        />
      </Field>
    );
  }

  if (kind === "add_tag") {
    return (
      <Field label="Tag">
        <Input
          value={(config.tag as string) ?? ""}
          onChange={(event) => onChange({ tag: event.target.value })}
        />
      </Field>
    );
  }

  if (kind === "wait") {
    return (
      <Field label="Seconds">
        <Input
          type="number"
          value={(config.seconds as number) ?? 0}
          onChange={(event) => onChange({ seconds: Number(event.target.value) })}
        />
      </Field>
    );
  }

  if (kind === "split") {
    return (
      <Field label="Weight for branch A" hint="Between 0 and 1.">
        <Input
          type="number"
          step="0.05"
          value={(config.weight_a as number) ?? 0.5}
          onChange={(event) => onChange({ weight_a: Number(event.target.value) })}
        />
      </Field>
    );
  }

  if (kind === "dm_window_open") {
    return (
      <p className="text-[11px] leading-relaxed text-[var(--ink-muted)]">
        Branches on whether the platform messaging window is still open. Even without this node,
        the engine refuses an automated send after the window closes and saves a draft for a person
        instead.
      </p>
    );
  }

  return (
    <p className="text-[11px] leading-relaxed text-[var(--ink-muted)]">
      This node has no settings.
    </p>
  );
}
