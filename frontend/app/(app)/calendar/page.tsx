import { CalendarBoard } from "@/components/calendar/calendar-board";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Calendar" };

export default async function CalendarPage() {
  const [items, workspace] = await Promise.all([
    serverFetch<never[]>("/posts/calendar"),
    serverFetch<never>("/workspace"),
  ]);

  return (
    <>
      <PageHeader
        title="Calendar"
        description="Every scheduled and published target, coloured by platform. Drag a scheduled item to move it."
      />
      <CalendarBoard items={items} workspace={workspace} />
    </>
  );
}
