"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import {
  AlertIcon,
  CheckIcon,
  DriveIcon,
  LinkIcon,
  MediaIcon,
  PlatformIcon,
  PlayIcon,
  UploadIcon,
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
  SegmentedControl,
  Tooltip,
} from "@/components/ui";
import { LoadMore, type Page, useCursorPages } from "@/components/ui/pagination";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { bytes, duration, relativeTime } from "@/lib/format";
import { PLATFORMS, platformColor, platformLabel } from "@/lib/platforms";

type Asset = {
  id: string;
  filename: string;
  kind: string;
  mime_type: string;
  byte_size: number;
  width: number | null;
  height: number | null;
  duration_ms: number | null;
  public_url: string | null;
  usage_count: number;
  created_at: string;
  alt_text: string | null;
};

type Detail = Asset & { fitness: Record<string, { severity: string; message: string }[]> };

const MEDIA_PAGE_SIZE = 36;

export function MediaLibrary({
  initial,
  folders,
}: {
  initial: Page<Asset>;
  folders: { id: string; name: string }[];
}) {
  const queryClient = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [importUrl, setImportUrl] = useState("");
  const [error, setError] = useState<string | null>(null);

  const library = useCursorPages<Asset>({
    key: ["media", kind],
    path: kind ? `/media?kind=${kind}` : "/media",
    limit: MEDIA_PAGE_SIZE,
    initialPage: kind ? undefined : initial,
  });

  const detail = useQuery({
    queryKey: ["media-detail", selected],
    queryFn: () => apiFetch<Detail>(`/media/${selected}`),
    enabled: Boolean(selected),
  });

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch("/api/proxy/media/upload", { method: "POST", body: form });
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        throw new Error(payload?.error?.message ?? "Upload failed");
      }
      return response.json();
    },
    onSuccess: () => {
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["media"] });
    },
    onError: (exception) => setError(exception.message),
  });

  const importFromUrl = useMutation({
    mutationFn: () => apiFetch("/media/import-url", { method: "POST", body: { url: importUrl } }),
    onSuccess: () => {
      setImportUrl("");
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["media"] });
    },
    onError: (exception) =>
      setError(exception instanceof ApiClientError ? exception.message : "Import failed"),
  });

  const assets = library.items;

  return (
    <div className="space-y-4">
      {error ? <Alert tone="critical" title={error} icon={<AlertIcon size={15} />} /> : null}

      <Card>
        <div className="flex flex-wrap items-end gap-3 p-4">
          <SegmentedControl
            value={kind}
            onChange={setKind}
            options={[
              { value: "", label: "All" },
              { value: "image", label: "Images" },
              { value: "video", label: "Video" },
            ]}
          />

          <div className="ml-auto flex flex-wrap items-end gap-2">
            <div className="w-[240px]">
              <Field label="Import from a public URL">
                <Input
                  value={importUrl}
                  onChange={(event) => setImportUrl(event.target.value)}
                  placeholder="https://"
                />
              </Field>
            </div>
            <Button
              variant="secondary"
              disabled={!importUrl.startsWith("https://")}
              loading={importFromUrl.isPending}
              onClick={() => importFromUrl.mutate()}
            >
              <LinkIcon size={14} />
              Import
            </Button>
            <input
              ref={fileInput}
              type="file"
              className="hidden"
              accept="image/*,video/*"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) upload.mutate(file);
                event.target.value = "";
              }}
            />
            <Button
              variant="primary"
              loading={upload.isPending}
              onClick={() => fileInput.current?.click()}
            >
              <UploadIcon size={14} />
              Upload
            </Button>
          </div>
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Card>
          {assets.length === 0 ? (
            <EmptyState
              icon={<MediaIcon size={20} />}
              title="Nothing in the library"
              description="Upload an image or video, or import one from a public HTTPS URL."
            />
          ) : (
            <ul className="grid grid-cols-2 gap-px bg-[var(--border-hairline)] sm:grid-cols-3 xl:grid-cols-4">
              {assets.map((asset) => (
                <li key={asset.id} className="bg-[var(--surface-1)]">
                  <button
                    type="button"
                    onClick={() => setSelected(asset.id)}
                    className={`flex w-full flex-col gap-2 p-3 text-left transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)] ${
                      selected === asset.id ? "bg-[var(--brand-soft)]" : ""
                    }`}
                  >
                    <span className="grid aspect-square w-full place-items-center overflow-hidden rounded-[var(--radius-md)] bg-[var(--surface-inset)]">
                      {asset.kind === "image" && asset.public_url ? (
                        <img
                          src={asset.public_url}
                          alt={asset.alt_text ?? ""}
                          className="h-full w-full object-cover"
                          loading="lazy"
                        />
                      ) : (
                        <span className="text-[var(--ink-muted)]">
                          {asset.kind === "video" ? <PlayIcon size={22} /> : <MediaIcon size={22} />}
                        </span>
                      )}
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-[12px] font-medium">
                        {asset.filename}
                      </span>
                      <span className="block text-[10px] text-[var(--ink-muted)]">
                        {bytes(asset.byte_size)}
                        {asset.width ? ` · ${asset.width}×${asset.height}` : ""}
                        {asset.duration_ms ? ` · ${duration(asset.duration_ms)}` : ""}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          {assets.length > 0 ? (
            <LoadMore
              noun="files"
              loaded={assets.length}
              hasMore={Boolean(library.hasNextPage)}
              loading={library.isFetchingNextPage}
              onLoad={() => library.fetchNextPage()}
            />
          ) : null}
        </Card>

        <Card className="h-fit">
          <CardHeader
            title="Platform fitness"
            icon={<CheckIcon size={15} />}
            description="Whether this exact file would pass each platform's media rules."
          />
          {!selected ? (
            <EmptyState title="Pick an asset" description="Select a file to see where it fits." />
          ) : detail.isLoading ? (
            <p className="px-5 py-6 text-xs text-[var(--ink-muted)]">Checking…</p>
          ) : detail.data ? (
            <div className="space-y-3 p-5">
              <p className="truncate text-[13px] font-medium">{detail.data.filename}</p>
              <p className="text-[11px] text-[var(--ink-muted)]">
                Used in {detail.data.usage_count} post
                {detail.data.usage_count === 1 ? "" : "s"} · added{" "}
                {relativeTime(detail.data.created_at)}
              </p>

              <ul className="space-y-1.5">
                {PLATFORMS.map((platform) => {
                  const issues = detail.data!.fitness[platform] ?? [];
                  const blocking = issues.filter((issue) => issue.severity === "error");
                  return (
                    <li key={platform} className="flex items-start justify-between gap-2 text-xs">
                      <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)]">
                        <span style={{ color: platformColor(platform) }}>
                          <PlatformIcon platform={platform} size={13} />
                        </span>
                        {platformLabel(platform)}
                      </span>
                      {blocking.length === 0 ? (
                        <Badge tone="good">Fits</Badge>
                      ) : (
                        <Tooltip label={blocking.map((issue) => issue.message).join(". ")}>
                          <span>
                            <Badge tone="critical">{blocking.length} issue</Badge>
                          </span>
                        </Tooltip>
                      )}
                    </li>
                  );
                })}
              </ul>

              {detail.data.public_url ? (
                <p className="break-all rounded-[var(--radius-md)] bg-[var(--surface-3)] px-2.5 py-2 text-[10px] text-[var(--ink-muted)]">
                  {detail.data.public_url}
                </p>
              ) : null}
            </div>
          ) : null}
        </Card>
      </div>
    </div>
  );
}
