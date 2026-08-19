"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";

import {
  AlertIcon,
  CheckIcon,
  DriveIcon,
  LinkIcon,
  TableIcon,
  UploadIcon,
} from "@/components/icons";
import { DriveBrowser } from "@/components/google/drive-browser";
import { SheetBindings } from "@/components/google/sheet-bindings";
import { Alert, Badge, Button, Card, CardHeader, SegmentedControl } from "@/components/ui";
import { CopyField } from "@/components/ui/copy-field";
import { apiFetch, ApiClientError } from "@/lib/api-client";

type Status = {
  configured: boolean;
  connected: boolean;
  email: string | null;
  scopes: string[];
  redirect_uri: string;
  column_keys: string[];
};

type CsvDryRun = {
  dry_run: boolean;
  would_create?: number;
  created?: number;
  rejected: { row: number; reason: string }[];
  preview?: { title: string; body: string; scheduled_at: string | null; platforms: number }[];
};

export function SourcesBoard({ initial }: { initial: Status }) {
  const [tab, setTab] = useState("drive");
  const [error, setError] = useState<string | null>(null);
  const [csv, setCsv] = useState<CsvDryRun | null>(null);
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const status = useQuery({
    queryKey: ["google-status"],
    queryFn: () => apiFetch<Status>("/google/status"),
    initialData: initial,
  });

  const connect = useMutation({
    mutationFn: () => apiFetch<{ authorize_url: string }>("/google/connect", { method: "POST" }),
    onSuccess: (data) => window.location.assign(data.authorize_url),
    onError: (exception) =>
      setError(exception instanceof ApiClientError ? exception.message : "Could not start connect"),
  });

  const uploadCsv = useMutation({
    mutationFn: async ({ file, dryRun }: { file: File; dryRun: boolean }) => {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch(`/api/proxy/google/bulk/csv?dry_run=${dryRun}`, {
        method: "POST",
        body: form,
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        throw new Error(payload?.error?.message ?? "Upload failed");
      }
      return (await response.json()) as CsvDryRun;
    },
    onSuccess: (data) => {
      setCsv(data);
      setError(null);
      if (!data.dry_run) setPendingFile(null);
    },
    onError: (exception) => setError(exception.message),
  });

  const current = status.data;

  return (
    <div className="space-y-4">
      {error ? <Alert tone="critical" title={error} icon={<AlertIcon size={15} />} /> : null}

      <Card>
        <CardHeader
          title="Google connection"
          icon={<LinkIcon size={15} />}
          description="One connection covers Drive and Sheets. Tokens stay on the server, encrypted."
          action={
            current.connected ? (
              <Badge tone="good">
                <CheckIcon size={11} />
                {current.email ?? "Connected"}
              </Badge>
            ) : (
              <Button
                variant="primary"
                size="sm"
                disabled={!current.configured}
                loading={connect.isPending}
                onClick={() => connect.mutate()}
              >
                <DriveIcon size={14} />
                Connect Google
              </Button>
            )
          }
        />

        <div className="space-y-3 p-5">
          {!current.configured ? (
            <Alert tone="warning" title="Credentials missing" icon={<AlertIcon size={14} />}>
              Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env and restart the backend. Add the
              redirect URI below to the OAuth client in Google Cloud Console first, or the consent
              screen will reject the request.
            </Alert>
          ) : null}

          <CopyField label="Redirect URI" value={current.redirect_uri} />

          {current.scopes.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {current.scopes.map((scope) => (
                <Badge key={scope} tone="neutral">
                  {scope.split("/").pop()}
                </Badge>
              ))}
            </div>
          ) : null}
        </div>
      </Card>

      <SegmentedControl
        value={tab}
        onChange={setTab}
        options={[
          { value: "drive", label: "Drive", icon: <DriveIcon size={12} /> },
          { value: "sheets", label: "Sheets", icon: <TableIcon size={12} /> },
          { value: "csv", label: "CSV upload", icon: <UploadIcon size={12} /> },
        ]}
      />

      {tab === "drive" ? <DriveBrowser connected={current.connected} /> : null}

      {tab === "sheets" ? (
        <SheetBindings connected={current.connected} columnKeys={current.column_keys} />
      ) : null}

      {tab === "csv" ? (
        <Card>
          <CardHeader
            title="Bulk upload from CSV"
            icon={<UploadIcon size={15} />}
            description="Same validator as Sheets, no Google connection needed. Every row is checked before anything is created."
          />

          <div className="space-y-3 p-5">
            <input
              ref={fileInput}
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                setPendingFile(file);
                uploadCsv.mutate({ file, dryRun: true });
                event.target.value = "";
              }}
            />

            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                loading={uploadCsv.isPending}
                onClick={() => fileInput.current?.click()}
              >
                <UploadIcon size={14} />
                {pendingFile ? "Choose another file" : "Choose a CSV"}
              </Button>
              {csv?.dry_run && pendingFile && (csv.would_create ?? 0) > 0 ? (
                <Button
                  variant="primary"
                  loading={uploadCsv.isPending}
                  onClick={() => uploadCsv.mutate({ file: pendingFile, dryRun: false })}
                >
                  <CheckIcon size={14} />
                  Create {csv.would_create} draft{csv.would_create === 1 ? "" : "s"}
                </Button>
              ) : null}
            </div>

            {csv && !csv.dry_run ? (
              <Alert tone="good" title={`Created ${csv.created ?? 0} drafts`} icon={<CheckIcon size={14} />}>
                They are in Posts as drafts, so nothing publishes until you schedule them.
              </Alert>
            ) : null}

            {csv?.dry_run ? (
              <div className="space-y-3 rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] p-4">
                <p className="text-[12px] font-medium">
                  {csv.would_create} row{csv.would_create === 1 ? "" : "s"} would become drafts
                  {csv.rejected.length > 0 ? `, ${csv.rejected.length} rejected` : ""}
                </p>

                {csv.preview && csv.preview.length > 0 ? (
                  <ul className="space-y-1.5">
                    {csv.preview.map((row, index) => (
                      <li key={index} className="text-[11px]">
                        <span className="font-medium">{row.title || "Untitled"}</span>
                        <span className="text-[var(--ink-muted)]">
                          {" "}
                          · {row.platforms} destination{row.platforms === 1 ? "" : "s"}
                          {row.scheduled_at ? ` · ${row.scheduled_at.slice(0, 16).replace("T", " ")}` : " · no date"}
                        </span>
                        <span className="block truncate text-[var(--ink-muted)]">{row.body}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}

                {csv.rejected.length > 0 ? (
                  <ul className="space-y-1 border-t border-[var(--border-hairline)] pt-2">
                    {csv.rejected.slice(0, 10).map((row) => (
                      <li
                        key={row.row}
                        className="inline-flex items-start gap-1.5 text-[11px] text-[var(--status-critical)]"
                      >
                        <AlertIcon size={11} />
                        Row {row.row}: {row.reason}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}
          </div>
        </Card>
      ) : null}
    </div>
  );
}
