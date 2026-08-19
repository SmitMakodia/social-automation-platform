"use client";

import { useInfiniteQuery } from "@tanstack/react-query";

import { ChevronDownIcon, TableIcon } from "@/components/icons";
import { Button, Spinner } from "@/components/ui";
import { apiFetch } from "@/lib/api-client";

export type Page<T> = { items: T[]; next_cursor: string | null; has_more: boolean };

export function useCursorPages<T>({
  key,
  path,
  limit = 25,
  enabled = true,
  initialPage,
  refetchInterval,
}: {
  key: unknown[];
  path: string;
  limit?: number;
  enabled?: boolean;
  initialPage?: Page<T>;
  refetchInterval?: number;
}) {
  const query = useInfiniteQuery({
    queryKey: [...key, limit],
    enabled,
    refetchInterval,
    initialPageParam: null as string | null,
    initialData: initialPage
      ? { pages: [initialPage], pageParams: [null as string | null] }
      : undefined,
    queryFn: ({ pageParam }) => {
      const separator = path.includes("?") ? "&" : "?";
      const cursor = pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : "";
      return apiFetch<Page<T>>(`${path}${separator}limit=${limit}${cursor}`);
    },
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : undefined),
  });

  const items = (query.data?.pages ?? []).flatMap((page) => page.items);

  return { ...query, items, loaded: items.length };
}

export function LoadMore({
  onLoad,
  hasMore,
  loading,
  loaded,
  noun = "rows",
}: {
  onLoad: () => void;
  hasMore: boolean;
  loading: boolean;
  loaded: number;
  noun?: string;
}) {
  return (
    <div className="flex items-center justify-between gap-3 border-t border-[var(--border-hairline)] px-5 py-3">
      <span className="inline-flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)]">
        <TableIcon size={12} />
        <span className="tabular">{loaded}</span> {noun} loaded
        {hasMore ? "" : ", that is everything"}
      </span>
      {hasMore ? (
        <Button size="sm" variant="secondary" onClick={onLoad} loading={loading}>
          {loading ? null : <ChevronDownIcon size={13} />}
          Load more
        </Button>
      ) : null}
    </div>
  );
}

export function PageSpinner() {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-xs text-[var(--ink-muted)]">
      <Spinner />
      Loading
    </div>
  );
}
