import Link from "next/link";

import { OverviewCharts } from "@/components/analytics/overview-charts";
import { StatTile } from "@/components/charts";
import { RangePicker } from "@/components/analytics/range-picker";
import {
  AlertIcon,
  ArrowUpRightIcon,
  CalendarIcon,
  ComposeIcon,
  DollarIcon,
  GaugeIcon,
  InboxIcon,
  LinkBreakIcon,
  PlatformIcon,
  RetryIcon,
} from "@/components/icons";
import { PageHeader } from "@/components/layout/app-shell";
import { Alert, Badge, Button, Card, CardHeader, EmptyState, Meter, Pill } from "@/components/ui";
import { serverFetch } from "@/lib/api-server";
import { compactNumber, dateTime, relativeTime, usd } from "@/lib/format";
import { platformColor, platformLabel, STATUS_LABEL, STATUS_TONE } from "@/lib/platforms";

export const dynamic = "force-dynamic";

type Overview = {
  range: { start: string; end: string; days: number };
  tiles: {
    key: string;
    label: string;
    value: number;
    previous: number;
    delta: { percent: number | null; direction: string };
    format: string;
  }[];
  followers: number;
  follower_delta: number;
  scheduled_count: number;
  failed_count: number;
  open_conversations: number;
  publish_success_rate: number;
};

type SeriesResponse = {
  series: { key: string; label: string; color_slot: number }[];
  points: { date: string; series: string; value: number }[];
};

type PlatformRow = {
  platform: string;
  label: string;
  color_slot: number;
  posts: number;
  failed: number;
  reach: number;
  engagements: number;
  engagement_rate: number;
  follower_delta: number;
  reach_per_post: number;
};

type Account = {
  id: string;
  platform: string;
  handle: string;
  health: string;
  is_mock: boolean;
  is_enabled: boolean;
  token_state: string;
  missing_scopes: string[];
};

type CalendarItem = {
  post_id: string;
  target_id: string;
  title: string;
  platform: string;
  status: string;
  scheduled_at: string;
};

type Costs = {
  billing_period: string;
  total_usd: number;
  platforms: { platform: string; label: string; cost_usd: number; budget_usd: number; units: number }[];
};

export default async function OverviewPage({
  searchParams,
}: {
  searchParams: Promise<{ range?: string }>;
}) {
  const range = (await searchParams).range ?? "30d";

  const [overview, timeseries, platforms, accounts, calendar, costs] = await Promise.all([
    serverFetch<Overview>(`/analytics/overview?range=${range}`),
    serverFetch<SeriesResponse>(`/analytics/timeseries?range=${range}&metric=reach`),
    serverFetch<PlatformRow[]>(`/analytics/platforms?range=${range}`),
    serverFetch<Account[]>("/accounts"),
    serverFetch<CalendarItem[]>("/posts/calendar"),
    serverFetch<Costs>("/analytics/costs"),
  ]);

  const degraded = accounts.filter(
    (account) => account.health !== "healthy" || !account.is_enabled,
  );
  const upcoming = calendar
    .filter((item) => item.status === "scheduled" && new Date(item.scheduled_at) > new Date())
    .slice(0, 6);

  const sparkByPlatform = new Map<string, number[]>();
  for (const point of timeseries.points) {
    const list = sparkByPlatform.get(point.series) ?? [];
    list.push(point.value);
    sparkByPlatform.set(point.series, list);
  }
  const totalSpark = timeseries.points.reduce<Map<string, number>>((acc, point) => {
    acc.set(point.date, (acc.get(point.date) ?? 0) + point.value);
    return acc;
  }, new Map());

  return (
    <>
      <PageHeader
        title="Overview"
        description={`${overview.range.start} to ${overview.range.end}, compared with the previous ${overview.range.days} days.`}
        actions={
          <>
            <RangePicker value={range} />
            <Link
              href="/composer"
              className="inline-flex h-9 items-center gap-2 rounded-[var(--radius-md)] bg-[var(--brand)] px-3.5 text-[13px] font-medium text-[var(--brand-contrast)] transition-colors duration-[var(--duration-fast)] hover:bg-[var(--brand-hover)]"
            >
              <ComposeIcon size={15} />
              Compose post
            </Link>
          </>
        }
      />

      {degraded.length ? (
        <Alert
          tone={degraded.some((a) => a.health === "needs_reconnect") ? "critical" : "warning"}
          title={`${degraded.length} account${degraded.length === 1 ? "" : "s"} need attention`}
          icon={<LinkBreakIcon size={16} />}
          action={
            <Link href="/accounts">
              <Button size="sm" variant="secondary">
                Open connection center
              </Button>
            </Link>
          }
        >
          <div className="flex flex-wrap gap-1.5">
            {degraded.map((account) => (
              <Badge key={account.id} tone={STATUS_TONE[account.health] ?? "warning"}>
                {platformLabel(account.platform)} · {STATUS_LABEL[account.health] ?? account.health}
              </Badge>
            ))}
          </div>
        </Alert>
      ) : null}

      <section className="mt-4 grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
        {overview.tiles.map((tile) => (
          <StatTile
            key={tile.key}
            label={tile.label}
            value={tile.value}
            delta={tile.delta}
            format={tile.format === "percent" ? "percent" : "number"}
            spark={tile.key === "reach" ? [...totalSpark.values()] : undefined}
          />
        ))}
      </section>

      <section className="mt-4 grid gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <OverviewCharts timeseries={timeseries} platforms={platforms} range={range} />
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader
              title="Reliability"
              icon={<GaugeIcon size={15} />}
              description="Publishes that landed on the first pass."
              action={
                <Link href="/analytics#reliability">
                  <Button size="sm" variant="ghost">
                    <ArrowUpRightIcon size={13} />
                  </Button>
                </Link>
              }
            />
            <div className="space-y-4 p-5">
              <Meter
                value={overview.publish_success_rate * 100}
                max={100}
                tone={overview.publish_success_rate > 0.95 ? "good" : "serious"}
                label="Publish success rate"
                caption={`${(overview.publish_success_rate * 100).toFixed(1)}%`}
              />
              <div className="grid grid-cols-3 gap-3 text-center">
                <MiniStat label="Scheduled" value={overview.scheduled_count} href="/posts?status=scheduled" />
                <MiniStat
                  label="Failed"
                  value={overview.failed_count}
                  href="/posts?status=failed"
                  tone={overview.failed_count ? "critical" : undefined}
                />
                <MiniStat label="Open threads" value={overview.open_conversations} href="/inbox" />
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Spend this period"
              icon={<DollarIcon size={15} />}
              description={`Billing period ${costs.billing_period}. Only X charges per action.`}
            />
            <div className="space-y-3 p-5">
              <p className="tabular text-2xl font-semibold leading-none">{usd(costs.total_usd)}</p>
              {costs.platforms.length ? (
                costs.platforms
                  .filter((row) => row.budget_usd > 0 || row.cost_usd > 0)
                  .map((row) => (
                    <Meter
                      key={row.platform}
                      value={row.cost_usd}
                      max={row.budget_usd || row.cost_usd || 1}
                      tone={
                        row.budget_usd && row.cost_usd / row.budget_usd > 0.8 ? "critical" : "brand"
                      }
                      label={row.label}
                      caption={
                        row.budget_usd
                          ? `${usd(row.cost_usd)} of ${usd(row.budget_usd)}`
                          : usd(row.cost_usd)
                      }
                    />
                  ))
              ) : (
                <p className="text-xs leading-relaxed text-[var(--ink-muted)]">
                  Nothing published through a paid API yet. X is priced per post, and a post
                  containing a link costs about thirteen times a plain one.
                </p>
              )}
            </div>
          </Card>
        </div>
      </section>

      <section className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Next out the door"
            icon={<CalendarIcon size={15} />}
            description="The next scheduled targets across every platform."
            action={
              <Link href="/calendar">
                <Button size="sm" variant="ghost">
                  Calendar
                </Button>
              </Link>
            }
          />
          {upcoming.length ? (
            <ul className="divide-y divide-[var(--border-hairline)]">
              {upcoming.map((item) => (
                <li key={item.target_id}>
                  <Link
                    href={`/posts/${item.post_id}`}
                    className="flex items-center gap-3 px-5 py-3 transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)]"
                  >
                    <span style={{ color: platformColor(item.platform) }}>
                      <PlatformIcon platform={item.platform} size={17} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[13px] font-medium">{item.title}</span>
                      <span className="block text-xs text-[var(--ink-muted)]">
                        {platformLabel(item.platform)} · {dateTime(item.scheduled_at)}
                      </span>
                    </span>
                    <Badge tone="good">{relativeTime(item.scheduled_at)}</Badge>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              icon={<CalendarIcon size={20} />}
              title="Nothing scheduled"
              description="Compose a post and schedule it to see the queue fill up here."
              action={
                <Link href="/composer">
                  <Button variant="primary" size="sm">
                    Compose post
                  </Button>
                </Link>
              }
            />
          )}
        </Card>

        <Card>
          <CardHeader
            title="Connected accounts"
            icon={<InboxIcon size={15} />}
            description="Token state and scope health per account."
            action={
              <Link href="/accounts">
                <Button size="sm" variant="ghost">
                  Manage
                </Button>
              </Link>
            }
          />
          {accounts.length ? (
            <ul className="grid grid-cols-1 gap-px bg-[var(--border-hairline)] sm:grid-cols-2">
              {accounts.map((account) => (
                <li key={account.id} className="bg-[var(--surface-1)]">
                  <Link
                    href={`/accounts#${account.id}`}
                    className="flex items-center gap-2.5 px-4 py-3 transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)]"
                  >
                    <span style={{ color: platformColor(account.platform) }}>
                      <PlatformIcon platform={account.platform} size={17} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[13px] font-medium">
                        {account.handle}
                      </span>
                      <span className="block text-[11px] text-[var(--ink-muted)]">
                        {STATUS_LABEL[account.token_state] ?? account.token_state}
                        {account.is_mock ? " · simulated" : ""}
                      </span>
                    </span>
                    <Badge tone={STATUS_TONE[account.health] ?? "neutral"}>
                      {STATUS_LABEL[account.health] ?? account.health}
                    </Badge>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              icon={<LinkBreakIcon size={20} />}
              title="No accounts connected"
              description="Connect a platform to start publishing. Simulated accounts work without credentials."
              action={
                <Link href="/accounts">
                  <Button variant="primary" size="sm">
                    Connect an account
                  </Button>
                </Link>
              }
            />
          )}
        </Card>
      </section>
    </>
  );
}

function MiniStat({
  label,
  value,
  href,
  tone,
}: {
  label: string;
  value: number;
  href: string;
  tone?: "critical";
}) {
  return (
    <Link
      href={href}
      className="rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-2 py-2.5 transition-colors duration-[var(--duration-fast)] hover:border-[var(--border-strong)]"
    >
      <span
        className="tabular block text-lg font-semibold leading-none"
        style={tone === "critical" && value > 0 ? { color: "var(--status-critical)" } : undefined}
      >
        {compactNumber(value)}
      </span>
      <span className="mt-1 block text-[11px] text-[var(--ink-muted)]">{label}</span>
    </Link>
  );
}
