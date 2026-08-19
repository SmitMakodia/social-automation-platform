import Link from "next/link";

import { PostDetail } from "@/components/posts/post-detail";
import { ChevronLeftIcon } from "@/components/icons";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Post" };

export default async function PostPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [post, workspace] = await Promise.all([
    serverFetch<never>(`/posts/${id}`),
    serverFetch<never>("/workspace"),
  ]);

  return (
    <>
      <PageHeader
        title={(post as { title?: string }).title || "Untitled post"}
        breadcrumb={
          <Link
            href="/posts"
            className="mb-1 inline-flex items-center gap-1 text-xs text-[var(--ink-muted)] transition-colors hover:text-[var(--ink-primary)]"
          >
            <ChevronLeftIcon size={13} />
            All posts
          </Link>
        }
      />
      <PostDetail post={post} workspace={workspace} />
    </>
  );
}
