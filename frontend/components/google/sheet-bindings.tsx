"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  AlertIcon,
  CheckIcon,
  RetryIcon,
  SheetIcon,
  TableIcon,
  TrashIcon,
} from "@/components/icons";
import {
  Alert,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  Select,
} from "@/components/ui";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { relativeTime } from "@/lib/format";

type Binding = {
  id: string;
  name: string;
  spreadsheet_id: string;
  sheet_name: string;
  mode: string;
  is_enabled: boolean;
  last_row_synced: number;
  last_synced_at: string | null;
  last_error: string | null;
};

type Preview = {
  header: string[];
  inferred_column_map: Record<string, number>;
  sample_rows: string[][];
  unmapped: string[];
};

export function SheetBindings({
  connected,
  columnKeys,
}: {
  connected: boolean;
  columnKeys: string[];
}) {
  const queryClient = useQueryClient();
  const [form, setForm] = useState({
    name: "",
    spreadsheet_id: "",
    sheet_name: "Sheet1",
    header_row: 1,
    mode: "import_once",
  });
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);

  const bindings = useQuery({
    queryKey: ["sheet-bindings"],
    queryFn: () => apiFetch<Binding[]>("/google/sheets"),
    enabled: connected,
  });

  const runPreview = useMutation({
    mutationFn: () =>
      apiFetch<Preview>("/google/sheets/preview", {
        method: "POST",
        body: {
          spreadsheet_id: form.spreadsheet_id,
          sheet_name: form.sheet_name,
          header_row: form.header_row,
        },
      }),
    onSuccess: (data) => {
      setPreview(data);
      setError(null);
    },
    onError: (exception) => {
      setPreview(null);
      setError(exception instanceof ApiClientError ? exception.message : "Could not read that sheet");
    },
  });

  const create = useMutation({
    mutationFn: () =>
      apiFetch("/google/sheets", {
        method: "POST",
        body: {
          name: form.name || form.sheet_name,
          spreadsheet_id: form.spreadsheet_id,
          sheet_name: form.sheet_name,
          header_row: form.header_row,
          column_map: preview?.inferred_column_map ?? {},
          mode: form.mode,
        },
      }),
    onSuccess: () => {
      setPreview(null);
      setForm((current) => ({ ...current, name: "", spreadsheet_id: "" }));
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["sheet-bindings"] });
    },
    onError: (exception) =>
      setError(exception instanceof ApiClientError ? exception.message : "Could not save"),
  });

  const sync = useMutation({
    mutationFn: (id: string) => apiFetch<Record<string, unknown>>(`/google/sheets/${id}/sync`, { method: "POST" }),
    onSuccess: (data) => {
      const created = Number(data.created ?? 0);
      const read = Number(data.rows_read ?? 0);
      setResult(`Read ${read} row${read === 1 ? "" : "s"} and created ${created} draft${created === 1 ? "" : "s"}.`);
      queryClient.invalidateQueries({ queryKey: ["sheet-bindings"] });
      queryClient.invalidateQueries({ queryKey: ["posts"] });
    },
    onError: (exception) =>
      setError(exception instanceof ApiClientError ? exception.message : "Sync failed"),
  });

  const remove = useMutation({
    mutationFn: (id: string) => apiFetch(`/google/sheets/${id}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["sheet-bindings"] }),
  });

  if (!connected) {
    return (
      <Card>
        <CardHeader
          title="Google Sheets"
          icon={<SheetIcon size={15} />}
          description="Schedule in bulk from a spreadsheet."
        />
        <EmptyState
          icon={<SheetIcon size={20} />}
          title="Not connected"
          description="Connect Google above to bind a spreadsheet. Each row is validated against every target platform's rules before it becomes a draft, and rows that fail are reported individually instead of failing the batch."
        />
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="Bind a spreadsheet"
          icon={<SheetIcon size={15} />}
          description="Paste the spreadsheet ID from its URL, preview the columns we detected, then save the binding."
        />

        <div className="space-y-3 p-5">
          {error ? <Alert tone="critical" title={error} icon={<AlertIcon size={14} />} /> : null}

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Binding name" hint="Only used in this list.">
              <Input
                value={form.name}
                placeholder="September campaign"
                onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
              />
            </Field>
            <Field
              label="Spreadsheet ID"
              hint="The long section between /d/ and /edit in the sheet URL."
            >
              <Input
                value={form.spreadsheet_id}
                onChange={(event) =>
                  setForm((current) => ({ ...current, spreadsheet_id: event.target.value.trim() }))
                }
              />
            </Field>
            <Field label="Tab name">
              <Input
                value={form.sheet_name}
                onChange={(event) =>
                  setForm((current) => ({ ...current, sheet_name: event.target.value }))
                }
              />
            </Field>
            <Field label="Header row" hint="Which row holds the column names.">
              <Input
                type="number"
                min={1}
                value={form.header_row}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    header_row: Math.max(1, Number(event.target.value) || 1),
                  }))
                }
              />
            </Field>
            <Field
              label="Mode"
              hint="Import once creates drafts and stops. Live source keeps a cursor and picks up new rows on a schedule."
            >
              <Select
                value={form.mode}
                onChange={(event) => setForm((current) => ({ ...current, mode: event.target.value }))}
              >
                <option value="import_once">Import once</option>
                <option value="live_source">Live source</option>
              </Select>
            </Field>
          </div>

          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              disabled={!form.spreadsheet_id}
              loading={runPreview.isPending}
              onClick={() => runPreview.mutate()}
            >
              <TableIcon size={14} />
              Preview columns
            </Button>
            <Button
              variant="primary"
              disabled={!preview}
              loading={create.isPending}
              onClick={() => create.mutate()}
            >
              <CheckIcon size={14} />
              Save binding
            </Button>
          </div>

          {preview ? (
            <div className="space-y-3 rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] p-4">
              <div className="flex flex-wrap gap-1.5">
                {columnKeys.map((key) => {
                  const index = preview.inferred_column_map[key];
                  const found = index !== undefined;
                  return (
                    <Badge key={key} tone={found ? "good" : "neutral"}>
                      {key.replace(/_/g, " ")}
                      {found ? ` → ${preview.header[index] ?? `column ${index + 1}`}` : " not found"}
                    </Badge>
                  );
                })}
              </div>

              {preview.unmapped.includes("body") ? (
                <Alert tone="critical" title="No body column" icon={<AlertIcon size={14} />}>
                  The sheet needs a column named body, caption, message, text or content. Without it
                  there is nothing to post.
                </Alert>
              ) : null}

              <div className="scroll-x">
                <table className="w-full text-[11px]">
                  <thead>
                    <tr className="border-b border-[var(--border-hairline)] text-left text-[var(--ink-muted)]">
                      {preview.header.map((cell, index) => (
                        <th key={`${cell}-${index}`} className="px-2 py-1.5 font-medium">
                          {cell || `Column ${index + 1}`}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.sample_rows.map((row, rowIndex) => (
                      <tr key={rowIndex} className="border-b border-[var(--border-hairline)] last:border-0">
                        {preview.header.map((_, cellIndex) => (
                          <td
                            key={cellIndex}
                            className="max-w-[220px] truncate px-2 py-1.5 text-[var(--ink-secondary)]"
                          >
                            {row[cellIndex] ?? ""}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </div>
      </Card>

      <Card>
        <CardHeader title="Bound sheets" icon={<TableIcon size={15} />} />

        {result ? (
          <div className="px-5 pt-4">
            <Alert tone="good" title={result} icon={<CheckIcon size={14} />} />
          </div>
        ) : null}

        {bindings.data && bindings.data.length > 0 ? (
          <ul className="divide-y divide-[var(--border-hairline)]">
            {bindings.data.map((binding) => (
              <li key={binding.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[13px] font-medium">{binding.name}</span>
                  <span className="block truncate text-[11px] text-[var(--ink-muted)]">
                    {binding.sheet_name} · row {binding.last_row_synced} reached ·{" "}
                    {binding.last_synced_at
                      ? `synced ${relativeTime(binding.last_synced_at)}`
                      : "never synced"}
                  </span>
                  {binding.last_error ? (
                    <span className="mt-0.5 inline-flex items-center gap-1 text-[11px] text-[var(--status-critical)]">
                      <AlertIcon size={11} />
                      {binding.last_error}
                    </span>
                  ) : null}
                </span>

                <Badge tone={binding.mode === "live_source" ? "good" : "neutral"}>
                  {binding.mode.replace(/_/g, " ")}
                </Badge>

                <Button
                  size="sm"
                  variant="secondary"
                  loading={sync.isPending && sync.variables === binding.id}
                  onClick={() => sync.mutate(binding.id)}
                >
                  <RetryIcon size={13} />
                  Sync now
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  loading={remove.isPending && remove.variables === binding.id}
                  onClick={() => remove.mutate(binding.id)}
                >
                  <TrashIcon size={13} />
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<SheetIcon size={20} />}
            title="No sheets bound"
            description="Bind one above to turn a spreadsheet into scheduled drafts."
          />
        )}
      </Card>
    </div>
  );
}
