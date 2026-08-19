import { PageHeader } from "@/components/layout/app-shell";
import { SetupBoard } from "@/components/settings/setup-board";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Setup" };

export default async function SettingsPage() {
  const [settings, platforms, members, ai, session] = await Promise.all([
    serverFetch<never>("/settings"),
    serverFetch<never[]>("/settings/platforms"),
    serverFetch<never[]>("/workspace/members"),
    serverFetch<never>("/ai/status"),
    serverFetch<never>("/auth/session"),
  ]);

  return (
    <>
      <PageHeader
        title="Setup"
        description="Every variable the platform needs, grouped by where it comes from. Changes autosave."
      />
      <SetupBoard
        settings={settings}
        platforms={platforms}
        members={members}
        ai={ai}
        session={session}
      />
    </>
  );
}
