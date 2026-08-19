import Link from "next/link";

import { ComposeIcon } from "@/components/icons";
import { PageHeader } from "@/components/layout/app-shell";
import { PostFilters } from "@/components/posts/post-filters";
import { PostList, type PostSummary } from "@/components/posts/post-list";
import type { Page } from "@/components/ui/pagination";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Posts" };

const LIMIT = 25;

export default async function PostsPage({
  searchParams,
}: {
  searchParams: Promise<{ status?: string; platform?: string; search?: string }>;
}) {
  const params = await searchParams;
  const filters = new URLSearchParams();
  if (params.status) filters.set("status", params.status);
  if (params.platform) filters.set("platform", params.platform);
  if (params.search) filters.set("search", params.search);

  const query = filters.toString();
  const first = await serverFetch<Page<PostSummary>>(
    `/posts?${query ? `${query}&` : ""}limit=${LIMIT}`,
  );

  return (
    <>
      <PageHeader
        title="Posts"
        description="Every post and the state of each platform target underneath it."
        actions={
          <Link
            href="/composer"
            className="inline-flex h-9 items-center gap-2 rounded-[var(--radius-md)] bg-[var(--brand)] px-3.5 text-[13px] font-medium text-[var(--brand-contrast)] transition-colors hover:bg-[var(--brand-hover)]"
          >
            <ComposeIcon size={15} />
            Compose post
          </Link>
        }
      />

      <PostFilters
        status={params.status ?? ""}
        platform={params.platform ?? ""}
        search={params.search ?? ""}
      />

      <PostList initial={first} query={query} limit={LIMIT} />
    </>
  );
}
