import { AutomationList } from "@/components/automation/automation-list";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Automations" };

export default async function AutomationsPage() {
  const [automations, catalog] = await Promise.all([
    serverFetch<never[]>("/automations"),
    serverFetch<never>("/automations/node-catalog"),
  ]);

  return (
    <>
      <PageHeader
        title="Automations"
        description="Design the reply and moderation flow. The engine refuses actions a platform does not support, and converts a send outside the messaging window into a human draft."
      />
      <AutomationList initial={automations} catalog={catalog} />
    </>
  );
}
