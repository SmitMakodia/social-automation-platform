"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  AlertIcon,
  CheckIcon,
  ClockIcon,
  EyeOffIcon,
  HeartIcon,
  InboxIcon,
  InfoIcon,
  PlatformIcon,
  RetryIcon,
  SendIcon,
  SparkIcon,
  TrashIcon,
} from "@/components/icons";
import {
  Alert,
  Avatar,
  Badge,
  Button,
  Card,
  EmptyState,
  SegmentedControl,
  Select,
  Textarea,
  Tooltip,
} from "@/components/ui";
import { LoadMore, type Page, useCursorPages } from "@/components/ui/pagination";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { countdown, relativeTime } from "@/lib/format";
import { PLATFORMS, platformColor, platformLabel, STATUS_LABEL, STATUS_TONE } from "@/lib/platforms";

type Conversation = {
  id: string;
  platform: string;
  label: string;
  kind: string;
  status: string;
  sentiment: string;
  intent: string | null;
  participant_handle: string | null;
  participant_name: string | null;
  unread_count: number;
  automated_message_count: number;
  private_reply_sent: boolean;
  last_message_at: string | null;
  window_expires_at: string | null;
  window_open: boolean;
  window_remaining_seconds: number | null;
  window_hours: number | null;
  human_only_outside_window: boolean;
  can_private_reply: boolean;
  can_dm: boolean;
  can_hide: boolean;
  can_delete: boolean;
  can_like: boolean;
  messages?: {
    id: string;
    direction: string;
    sent_by: string;
    body: string;
    sent_at: string;
    is_draft: boolean;
    draft_reason: string | null;
  }[];
};

const INBOX_PAGE_SIZE = 30;

export function InboxBoard({
  initial,
  canned,
}: {
  initial: Page<Conversation>;
  canned: { id: string; shortcut: string; title: string; body: string }[];
}) {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(initial.items[0]?.id ?? null);
  const [statusFilter, setStatusFilter] = useState("open");
  const [platformFilter, setPlatformFilter] = useState("");
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState("reply");
  const [error, setError] = useState<string | null>(null);

  const filters = new URLSearchParams();
  if (statusFilter) filters.set("status", statusFilter);
  if (platformFilter) filters.set("platform", platformFilter);
  const filterQuery = filters.toString();

  const list = useCursorPages<Conversation>({
    key: ["inbox", statusFilter, platformFilter],
    path: filterQuery ? `/inbox?${filterQuery}` : "/inbox",
    limit: INBOX_PAGE_SIZE,
    initialPage: filterQuery === "status=open" ? initial : undefined,
    refetchInterval: 60_000,
  });

  const thread = useQuery({
    queryKey: ["conversation", selectedId],
    queryFn: () => apiFetch<Conversation>(`/inbox/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  const sync = useMutation({
    mutationFn: () => apiFetch("/inbox/sync", { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["inbox"] }),
  });

  const reply = useMutation({
    mutationFn: () =>
      apiFetch(`/inbox/${selectedId}/reply`, { method: "POST", body: { body: draft, mode } }),
    onSuccess: () => {
      setDraft("");
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["conversation", selectedId] });
      queryClient.invalidateQueries({ queryKey: ["inbox"] });
    },
    onError: (exception) =>
      setError(exception instanceof ApiClientError ? exception.message : "Could not send"),
  });

  const moderate = useMutation({
    mutationFn: (action: string) =>
      apiFetch(`/inbox/${selectedId}/moderate`, { method: "POST", body: { action } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["conversation", selectedId] }),
    onError: (exception) =>
      setError(exception instanceof ApiClientError ? exception.message : "Action not supported"),
  });

  const aiDraft = useMutation({
    mutationFn: () => apiFetch<{ draft: string; enabled: boolean }>(`/inbox/${selectedId}/ai-draft`, { method: "POST" }),
    onSuccess: (data) => {
      if (!data.enabled) {
        setError("AI is turned off. Add GEMINI_API_KEY and set AI_PROVIDER=gemini.");
        return;
      }
      setDraft(data.draft);
    },
  });

  const update = useMutation({
    mutationFn: (patch: Record<string, unknown>) =>
      apiFetch(`/inbox/${selectedId}`, { method: "PATCH", body: patch }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inbox"] });
      queryClient.invalidateQueries({ queryKey: ["conversation", selectedId] });
    },
  });

  const conversations = list.items;
  const active = thread.data;

  return (
    <div className="grid gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
      <Card className="flex max-h-[calc(100dvh-190px)] flex-col overflow-hidden">
        <div className="space-y-2 border-b border-[var(--border-hairline)] p-3">
          <div className="flex items-center gap-2">
            <SegmentedControl
              size="sm"
              value={statusFilter}
              onChange={setStatusFilter}
              options={[
                { value: "open", label: "Open" },
                { value: "closed", label: "Closed" },
                { value: "", label: "All" },
              ]}
            />
            <Button
              size="sm"
              variant="ghost"
              className="ml-auto"
              loading={sync.isPending}
              onClick={() => sync.mutate()}
            >
              <RetryIcon size={13} />
              Sync
            </Button>
          </div>
          <Select value={platformFilter} onChange={(event) => setPlatformFilter(event.target.value)}>
            <option value="">All platforms</option>
            {PLATFORMS.map((platform) => (
              <option key={platform} value={platform}>
                {platformLabel(platform)}
              </option>
            ))}
          </Select>
        </div>

        <ul className="min-h-0 flex-1 divide-y divide-[var(--border-hairline)] overflow-y-auto">
          {conversations.length === 0 ? (
            <li>
              <EmptyState
                icon={<InboxIcon size={20} />}
                title="Nothing here"
                description="Press Sync to pull the latest comments and messages."
              />
            </li>
          ) : (
            conversations.map((conversation) => (
              <li key={conversation.id}>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedId(conversation.id);
                    setError(null);
                    setMode("reply");
                  }}
                  className={`flex w-full items-start gap-2.5 px-3.5 py-3 text-left transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)] ${
                    conversation.id === selectedId ? "bg-[var(--brand-soft)]" : ""
                  }`}
                >
                  <span className="mt-0.5" style={{ color: platformColor(conversation.platform) }}>
                    <PlatformIcon platform={conversation.platform} size={15} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5">
                      <span className="truncate text-[13px] font-medium">
                        {conversation.participant_name ?? conversation.participant_handle ?? "Visitor"}
                      </span>
                      {conversation.unread_count > 0 ? (
                        <span className="rounded-full bg-[var(--brand)] px-1.5 text-[10px] font-semibold text-[var(--brand-contrast)]">
                          {conversation.unread_count}
                        </span>
                      ) : null}
                    </span>
                    <span className="mt-0.5 block truncate text-[11px] text-[var(--ink-muted)]">
                      {conversation.kind} · {relativeTime(conversation.last_message_at)}
                    </span>
                  </span>
                  {conversation.window_hours && !conversation.window_open ? (
                    <Tooltip label="The messaging window has closed. Automated sends are blocked.">
                      <span className="mt-0.5 text-[var(--status-critical)]">
                        <ClockIcon size={13} />
                      </span>
                    </Tooltip>
                  ) : null}
                </button>
              </li>
            ))
          )}
        </ul>

        {conversations.length > 0 ? (
          <LoadMore
            noun="threads"
            loaded={conversations.length}
            hasMore={Boolean(list.hasNextPage)}
            loading={list.isFetchingNextPage}
            onLoad={() => list.fetchNextPage()}
          />
        ) : null}
      </Card>

      <Card className="flex max-h-[calc(100dvh-190px)] flex-col overflow-hidden">
        {!active ? (
          <EmptyState
            icon={<InboxIcon size={20} />}
            title="Pick a conversation"
            description="Select a thread on the left to read it and reply."
          />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 border-b border-[var(--border-hairline)] px-5 py-3.5">
              <Avatar name={active.participant_name ?? "Visitor"} size={30} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-semibold">
                  {active.participant_name ?? active.participant_handle}
                </p>
                <p className="truncate text-[11px] text-[var(--ink-muted)]">
                  {active.label} · {active.kind}
                  {active.intent ? ` · ${active.intent.replace(/_/g, " ")}` : ""}
                </p>
              </div>
              <Badge tone={STATUS_TONE[active.status] ?? "neutral"}>
                {STATUS_LABEL[active.status] ?? active.status}
              </Badge>
              {active.window_hours ? (
                <Badge tone={active.window_open ? "good" : "critical"} icon={<ClockIcon size={11} />}>
                  {countdown(active.window_remaining_seconds)}
                </Badge>
              ) : null}
            </div>

            {!active.window_open && active.window_hours ? (
              <div className="border-b border-[var(--border-hairline)] px-5 py-3">
                <Alert
                  tone="warning"
                  title={`The ${active.window_hours} hour messaging window has closed`}
                  icon={<AlertIcon size={15} />}
                >
                  {active.human_only_outside_window
                    ? "This platform requires a human to send outside the window, so automations will save a draft here instead of sending. You can still reply yourself."
                    : "Automated sends are blocked outside the window."}
                </Alert>
              </div>
            ) : null}

            <ul className="min-h-0 flex-1 space-y-3 overflow-y-auto px-5 py-4">
              {(active.messages ?? []).map((message) => {
                const outbound = message.direction === "outbound";
                return (
                  <li
                    key={message.id}
                    className={`flex ${outbound ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[78%] rounded-[var(--radius-lg)] px-3.5 py-2.5 ${
                        outbound
                          ? "bg-[var(--brand-soft)] text-[var(--brand-ink)]"
                          : "bg-[var(--surface-3)] text-[var(--ink-primary)]"
                      }`}
                    >
                      <p className="whitespace-pre-wrap text-[13px] leading-relaxed">
                        {message.body}
                      </p>
                      <p className="mt-1.5 flex items-center gap-1.5 text-[10px] opacity-75">
                        {message.is_draft ? (
                          <span className="inline-flex items-center gap-1 font-medium">
                            <AlertIcon size={10} />
                            Draft for a human to send
                          </span>
                        ) : (
                          <span className="capitalize">{message.sent_by}</span>
                        )}
                        · {relativeTime(message.sent_at)}
                      </p>
                      {message.draft_reason ? (
                        <p className="mt-1 text-[10px] leading-relaxed opacity-75">
                          {message.draft_reason}
                        </p>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>

            {error ? (
              <div className="px-5 pb-2">
                <Alert tone="critical" title={error} icon={<AlertIcon size={14} />} />
              </div>
            ) : null}

            <div className="space-y-2 border-t border-[var(--border-hairline)] p-4">
              <div className="flex flex-wrap items-center gap-2">
                <SegmentedControl
                  size="sm"
                  value={mode}
                  onChange={setMode}
                  options={[
                    { value: "reply", label: "Public reply" },
                    ...(active.can_private_reply
                      ? [{ value: "private_reply", label: "Private reply" }]
                      : []),
                    ...(active.can_dm ? [{ value: "dm", label: "Direct message" }] : []),
                  ]}
                />
                {active.private_reply_sent ? (
                  <Tooltip label="This platform allows one private reply per comment, ever, and one was already sent.">
                    <span className="inline-flex items-center gap-1 text-[11px] text-[var(--ink-muted)]">
                      <InfoIcon size={12} />
                      Private reply used
                    </span>
                  </Tooltip>
                ) : null}

                <div className="ml-auto flex items-center gap-1">
                  {active.can_like ? (
                    <Button size="sm" variant="ghost" onClick={() => moderate.mutate("like")}>
                      <HeartIcon size={13} />
                    </Button>
                  ) : null}
                  {active.can_hide ? (
                    <Button size="sm" variant="ghost" onClick={() => moderate.mutate("hide")}>
                      <EyeOffIcon size={13} />
                    </Button>
                  ) : null}
                  {active.can_delete ? (
                    <Button size="sm" variant="ghost" onClick={() => moderate.mutate("delete")}>
                      <TrashIcon size={13} />
                    </Button>
                  ) : null}
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => update.mutate({ status: active.status === "closed" ? "open" : "closed" })}
                  >
                    <CheckIcon size={13} />
                    {active.status === "closed" ? "Reopen" : "Close"}
                  </Button>
                </div>
              </div>

              {canned.length ? (
                <div className="flex flex-wrap gap-1.5">
                  {canned.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setDraft(item.body)}
                      className="rounded-[var(--radius-pill)] bg-[var(--surface-3)] px-2.5 py-1 text-[11px] text-[var(--ink-secondary)] transition-colors hover:bg-[var(--brand-soft)] hover:text-[var(--brand-ink)]"
                    >
                      {item.title}
                    </button>
                  ))}
                </div>
              ) : null}

              <Textarea
                rows={3}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="Write a reply"
              />

              <div className="flex items-center gap-2">
                <Button
                  variant="ghost"
                  size="sm"
                  loading={aiDraft.isPending}
                  onClick={() => aiDraft.mutate()}
                >
                  <SparkIcon size={13} />
                  Draft with AI
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  className="ml-auto"
                  disabled={!draft.trim()}
                  loading={reply.isPending}
                  onClick={() => reply.mutate()}
                >
                  <SendIcon size={13} />
                  Send
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
