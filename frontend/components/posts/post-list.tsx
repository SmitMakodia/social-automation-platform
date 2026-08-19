"use client";

import Link from "next/link";

import { PlatformIcon, QueueIcon } from "@/components/icons";
import { Badge, Card, EmptyState } from "@/components/ui";
import { LoadMore, type Page, useCursorPages } from "@/components/ui/pagination";
import { dateTime, relativeTime } from "@/lib/format";
import { platformColor, platformLabel, STATUS_LABEL, STATUS_TONE } from "@/lib/platforms";

export type PostSummary = {
  id: string;
  title: string;
  status: string;
  scheduled_at: string | null;
  published_at: string | null;
  platforms: string[];
  target_count: number;
  failed_count: number;
  created_at: string;
};

export function PostList({
  initial,
  query,
  limit,
}: {
  initial: Page<PostSummary>;
  query: string;
  limit: number;
}) {
  const posts = useCursorPages<PostSummary>({
    key: ["posts", query],
    path: query ? `/posts?${query}` : "/posts",
    limit,
    initialPage: initial,
  });

  return (
    <Card className="mt-4 overflow-hidden">
      {posts.items.length === 0 ? (
        <EmptyState
          icon={<QueueIcon size={20} />}
          title="No posts match this view"
          description="Change the filters, or compose the first post for this workspace."
        />
      ) : (
        <>
          <ul className="divide-y divide-[var(--border-hairline)]">
            {posts.items.map((post) => (
              <li key={post.id}>
                <Link
                  href={`/posts/${post.id}`}
                  className="flex flex-wrap items-center gap-3 px-5 py-3.5 transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)]"
                >
                  <span className="flex min-w-0 flex-1 flex-col gap-1">
                    <span className="truncate text-[13px] font-medium">
                      {post.title || "Untitled post"}
                    </span>
                    <span className="text-xs text-[var(--ink-muted)]">
                      {post.published_at
                        ? `Published ${relativeTime(post.published_at)}`
                        : post.scheduled_at
                          ? `Scheduled for ${dateTime(post.scheduled_at)}`
                          : `Created ${relativeTime(post.created_at)}`}
                    </span>
                  </span>

                  <span className="flex items-center gap-1.5">
                    {post.platforms.map((platform) => (
                      <span
                        key={platform}
                        style={{ color: platformColor(platform) }}
                        title={platformLabel(platform)}
                      >
                        <PlatformIcon platform={platform} size={15} />
                      </span>
                    ))}
                  </span>

                  {post.failed_count > 0 ? (
                    <Badge tone="critical">
                      {post.failed_count} of {post.target_count} failed
                    </Badge>
                  ) : null}

                  <Badge tone={STATUS_TONE[post.status] ?? "neutral"}>
                    {STATUS_LABEL[post.status] ?? post.status}
                  </Badge>
                </Link>
              </li>
            ))}
          </ul>

          <LoadMore
            noun="posts"
            loaded={posts.items.length}
            hasMore={Boolean(posts.hasNextPage)}
            loading={posts.isFetchingNextPage}
            onLoad={() => posts.fetchNextPage()}
          />
        </>
      )}
    </Card>
  );
}
