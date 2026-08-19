import { Composer } from "@/components/composer/composer";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Composer" };

export default async function ComposerPage({
  searchParams,
}: {
  searchParams: Promise<{ post?: string; date?: string }>;
}) {
  const params = await searchParams;
  const postId = params.post;
  const initialDay = /^\d{4}-\d{2}-\d{2}$/.test(params.date ?? "") ? params.date : undefined;

  const [accounts, capabilities, media, workspace, aiStatus] = await Promise.all([
    serverFetch<never[]>("/accounts"),
    serverFetch<never[]>("/accounts/capabilities"),
    serverFetch<{ items: never[] }>("/media?limit=40"),
    serverFetch<never>("/workspace"),
    serverFetch<never>("/ai/status"),
  ]);

  const post = postId ? await serverFetch<never>(`/posts/${postId}`) : null;

  return (
    <>
      <PageHeader
        title={post ? "Edit post" : "Composer"}
        description="One master message, per-platform variants, and validation against each platform's real rules before anything is queued."
      />
      <Composer
        accounts={accounts}
        capabilities={capabilities}
        media={media.items}
        workspace={workspace}
        aiStatus={aiStatus}
        existing={post}
        initialDay={initialDay}
      />
    </>
  );
}
