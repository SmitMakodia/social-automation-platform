import { redirect } from "next/navigation";

import { AppShell } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

type Session = {
  user: { id: string; email: string; full_name: string };
  workspaces: { workspace: { id: string; name: string; slug: string }; role: string }[];
  active_workspace_id: string | null;
  permissions: string[];
};

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  let session: Session;
  try {
    session = await serverFetch<Session>("/auth/session");
  } catch {
    redirect("/login");
  }

  return <AppShell session={session}>{children}</AppShell>;
}
