import { InboxBoard } from "@/components/inbox/inbox-board";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Inbox" };

export default async function InboxPage() {
  const [conversations, canned] = await Promise.all([
    serverFetch<never>("/inbox?status=open&limit=30"),
    serverFetch<never[]>("/inbox/canned-replies"),
  ]);

  return (
    <>
      <PageHeader
        title="Unified inbox"
        description="Comments and direct messages from every platform, with each one's messaging window tracked so a reply is never sent illegally."
      />
      <InboxBoard initial={conversations} canned={canned} />
    </>
  );
}
