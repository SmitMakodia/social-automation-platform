import { AnalyticsBoard } from "@/components/analytics/analytics-board";
import { RangePicker } from "@/components/analytics/range-picker";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Analytics" };

export default async function AnalyticsPage({
  searchParams,
}: {
  searchParams: Promise<{ range?: string }>;
}) {
  const range = (await searchParams).range ?? "30d";

  const [
    overview,
    timeseries,
    platforms,
    bestTimes,
    leaderboard,
    contentTypes,
    reliability,
    audience,
    inbox,
    accounts,
  ] = await Promise.all([
    serverFetch<never>(`/analytics/overview?range=${range}`),
    serverFetch<never>(`/analytics/timeseries?range=${range}&metric=reach`),
    serverFetch<never[]>(`/analytics/platforms?range=${range}`),
    serverFetch<never>("/analytics/best-times"),
    serverFetch<never[]>(`/analytics/leaderboard?range=${range}&limit=10`),
    serverFetch<never[]>(`/analytics/content-types?range=${range}`),
    serverFetch<never>(`/analytics/reliability?range=${range}`),
    serverFetch<never>("/analytics/audience?range=90d"),
    serverFetch<never>(`/analytics/inbox?range=${range}`),
    serverFetch<never[]>(`/analytics/accounts?range=${range}`),
  ]);

  return (
    <>
      <PageHeader
        title="Analytics"
        description="Reach, engagement, reliability and cost, measured from append-only snapshots rather than a single current value."
        actions={<RangePicker value={range} />}
      />
      <AnalyticsBoard
        range={range}
        overview={overview}
        timeseries={timeseries}
        platforms={platforms}
        bestTimes={bestTimes}
        leaderboard={leaderboard}
        contentTypes={contentTypes}
        reliability={reliability}
        audience={audience}
        inbox={inbox}
        accounts={accounts}
      />
    </>
  );
}
