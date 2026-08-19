"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  ChevronRightIcon,
  DriveIcon,
  MediaIcon,
  PlayIcon,
  SearchIcon,
  UploadIcon,
} from "@/components/icons";
import { Alert, Badge, Button, Card, CardHeader, EmptyState, Input } from "@/components/ui";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { bytes, relativeTime } from "@/lib/format";

const FOLDER_MIME = "application/vnd.google-apps.folder";

type DriveFile = {
  id: string;
  name: string;
  mimeType: string;
  size?: string;
  thumbnailLink?: string;
  modifiedTime?: string;
};

type Crumb = { id: string | null; name: string };

export function DriveBrowser({ connected }: { connected: boolean }) {
  const queryClient = useQueryClient();
  const [trail, setTrail] = useState<Crumb[]>([{ id: null, name: "My Drive" }]);
  const [search, setSearch] = useState("");
  const [applied, setApplied] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [imported, setImported] = useState<string[]>([]);

  const current = trail[trail.length - 1] ?? { id: null, name: "My Drive" };

  const listing = useQuery({
    queryKey: ["drive", current.id, applied],
    enabled: connected,
    queryFn: () => {
      const params = new URLSearchParams();
      if (current.id) params.set("folder_id", current.id);
      if (applied) params.set("query", applied);
      const suffix = params.toString();
      return apiFetch<{ files: DriveFile[]; nextPageToken?: string }>(
        suffix ? `/google/drive?${suffix}` : "/google/drive",
      );
    },
  });

  const importFile = useMutation({
    mutationFn: (fileId: string) =>
      apiFetch<{ id: string; filename: string }>("/google/drive/import", {
        method: "POST",
        body: { file_id: fileId },
      }),
    onSuccess: (asset, fileId) => {
      setError(null);
      setImported((current) => [...current, fileId]);
      queryClient.invalidateQueries({ queryKey: ["media"] });
    },
    onError: (exception) =>
      setError(exception instanceof ApiClientError ? exception.message : "Import failed"),
  });

  if (!connected) {
    return (
      <Card>
        <CardHeader
          title="Google Drive"
          icon={<DriveIcon size={15} />}
          description="Pull images and video straight out of Drive."
        />
        <EmptyState
          icon={<DriveIcon size={20} />}
          title="Not connected"
          description="Connect Google above, then browse Drive here. Files are copied into the media library and re-hosted behind a signed URL, which is what Instagram and Threads need in order to fetch them."
        />
      </Card>
    );
  }

  const files = listing.data?.files ?? [];

  return (
    <Card>
      <CardHeader
        title="Google Drive"
        icon={<DriveIcon size={15} />}
        description="Browsing is proxied through the backend, so the browser never holds a Google token."
      />

      <div className="space-y-3 border-b border-[var(--border-hairline)] p-4">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            setApplied(search.trim());
          }}
          className="flex gap-2"
        >
          <Input
            value={search}
            placeholder="Search file names"
            onChange={(event) => setSearch(event.target.value)}
          />
          <Button type="submit" variant="secondary">
            <SearchIcon size={14} />
            Search
          </Button>
        </form>

        <nav className="flex flex-wrap items-center gap-1 text-[11px]">
          {trail.map((crumb, index) => (
            <span key={`${crumb.id ?? "root"}-${index}`} className="inline-flex items-center gap-1">
              {index > 0 ? (
                <span className="text-[var(--ink-muted)]">
                  <ChevronRightIcon size={11} />
                </span>
              ) : null}
              <button
                type="button"
                onClick={() => setTrail((current) => current.slice(0, index + 1))}
                className={
                  index === trail.length - 1
                    ? "font-medium"
                    : "text-[var(--ink-muted)] transition-colors hover:text-[var(--brand)]"
                }
              >
                {crumb.name}
              </button>
            </span>
          ))}
        </nav>
      </div>

      {error ? (
        <div className="px-4 pt-3">
          <Alert tone="critical" title={error} />
        </div>
      ) : null}

      {listing.isPending ? (
        <p className="px-5 py-10 text-center text-xs text-[var(--ink-muted)]">Loading Drive…</p>
      ) : listing.isError ? (
        <div className="p-4">
          <Alert
            tone="critical"
            title="Drive could not be read"
            icon={<DriveIcon size={14} />}
          >
            {listing.error instanceof ApiClientError
              ? listing.error.message
              : "Reconnect Google and try again."}
          </Alert>
        </div>
      ) : files.length === 0 ? (
        <EmptyState
          icon={<MediaIcon size={20} />}
          title="Nothing here"
          description="This folder has no images or video that the platform can use."
        />
      ) : (
        <ul className="divide-y divide-[var(--border-hairline)]">
          {files.map((file) => {
            const isFolder = file.mimeType === FOLDER_MIME;
            const isVideo = file.mimeType.startsWith("video/");
            return (
              <li key={file.id} className="flex items-center gap-3 px-5 py-2.5">
                <span className="grid h-8 w-8 shrink-0 place-items-center overflow-hidden rounded-[var(--radius-md)] bg-[var(--surface-3)] text-[var(--ink-muted)]">
                  {isFolder ? (
                    <DriveIcon size={14} />
                  ) : isVideo ? (
                    <PlayIcon size={14} />
                  ) : (
                    <MediaIcon size={14} />
                  )}
                </span>

                <span className="min-w-0 flex-1">
                  {isFolder ? (
                    <button
                      type="button"
                      onClick={() =>
                        setTrail((current) => [...current, { id: file.id, name: file.name }])
                      }
                      className="block max-w-full truncate text-left text-[12px] font-medium transition-colors hover:text-[var(--brand)]"
                    >
                      {file.name}
                    </button>
                  ) : (
                    <span className="block truncate text-[12px] font-medium">{file.name}</span>
                  )}
                  <span className="block text-[11px] text-[var(--ink-muted)]">
                    {isFolder ? "Folder" : file.size ? bytes(Number(file.size)) : file.mimeType}
                    {file.modifiedTime ? ` · changed ${relativeTime(file.modifiedTime)}` : ""}
                  </span>
                </span>

                {isFolder ? null : imported.includes(file.id) ? (
                  <Badge tone="good">In library</Badge>
                ) : (
                  <Button
                    size="sm"
                    variant="ghost"
                    loading={importFile.isPending && importFile.variables === file.id}
                    onClick={() => importFile.mutate(file.id)}
                  >
                    <UploadIcon size={13} />
                    Import
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
