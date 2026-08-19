"use client";

import Link from "next/link";
import { useState } from "react";

import {
  ChartFrame,
  DonutBreakdown,
  GroupedBars,
  Heatmap,
  RankedBars,
  SeriesTable,
  StatTile,
  TimeSeries,
} from "@/components/charts";
import {
  AlertIcon,
  ClockIcon,
  GaugeIcon,
  InfoIcon,
  LinkIcon,
  PlatformIcon,
  SparkIcon,
} from "@/components/icons";
import { Alert, Badge, Card, CardHeader, EmptyState, Meter, SegmentedControl, Tooltip } from "@/components/ui";
import { compactNumber, dayLabel, duration, hourLabel, latency, percent, WEEKDAYS } from "@/lib/format";
import { ERROR_CLASS_LABEL, platformColor, platformLabel, seriesVar } from "@/lib/platforms";

const METRICS = [
  { value: "reach", label: "Reach" },
  { value: "impressions", label: "Impressions" },
  { value: "likes", label: "Likes" },
  { value: "comments", label: "Comments" },
  { value: "clicks", label: "Clicks" },
] as const;

export function AnalyticsBoard({
  range,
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
}: {
  range: string;
  overview: never;
  timeseries: never;
  platforms: never[];
  bestTimes: never;
  leaderboard: never[];
  contentTypes: never[];
  reliability: never;
  audience: never;
  inbox: never;
  accounts: never[];
}) {
  const [metric, setMetric] = useState<(typeof METRICS)[number]["value"]>("reach");

  const ov = overview as unknown as {
    tiles: { key: string; label: string; value: number; delta: { percent: number | null; direction: string }; format: string }[];
    followers: number;
    follower_delta: number;
  };
  const ts = timeseries as unknown as {
    series: { key: string; label: string; color_slot: number }[];
    points: { date: string; series: string; value: number }[];
  };
  const plat = platforms as unknown as {
    platform: string;
    label: string;
    color_slot: number;
    posts: number;
    reach: number;
    engagements: number;
    engagement_rate: number;
    follower_delta: number;
    reach_per_post: number;
  }[];
  const bt = bestTimes as unknown as {
    timezone: string;
    has_enough_data: boolean;
    method: string;
    minimum_samples: number;
    recommendations: { weekday: number; hour: number; samples: number; mean_engagement_rate: number }[];
    grid: { weekday: number; hour: number; samples: number; value: number; confident: boolean }[];
  };
  const lb = leaderboard as unknown as {
    post_id: string;
    target_id: string;
    title: string;
    platform: string;
    permalink: string | null;
    reach: number;
    engagement_rate: number;
    versus_average: number | null;
  }[];
  const ct = contentTypes as unknown as { label: string; posts: number; engagement_rate: number; reach: number }[];
  const rel = reliability as unknown as {
    by_status: Record<string, number>;
    success_rate: number;
    error_classes: { error_class: string; count: number }[];
    latency_ms: { average: number; p95: number; max: number };
    average_attempts_to_publish: number;
  };
  const aud = audience as unknown as { points: { date: string; series: string; value: number }[] };
  const ib = inbox as unknown as {
    messages_sent: Record<string, number>;
    automated_share: number;
    human_share: number;
    average_first_response_seconds: number;
    intents: { intent: string; count: number }[];
  };
  const acc = accounts as unknown as {
    account_id: string;
    handle: string;
    platform: string;
    posts: number;
    reach: number;
    followers: number;
    follower_delta: number;
  }[];

  const series = ts.series.map((item) => ({
    key: item.key,
    label: item.label,
    color: seriesVar(item.color_slot),
  }));

  const audienceSeries = [...new Set(aud.points.map((point) => point.series))].map((platform) => ({
    key: platform,
    label: platformLabel(platform),
    color: platformColor(platform),
  }));

  const best = lb[0];

  return (
    <div className="space-y-4">
      <section className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
        {ov.tiles.map((tile) => (
          <StatTile
            key={tile.key}
            label={tile.label}
            value={tile.value}
            delta={tile.delta}
            format={tile.format === "percent" ? "percent" : "number"}
          />
        ))}
      </section>

      {best && best.versus_average && best.versus_average > 1.5 ? (
        <Alert tone="good" title="Standout post this period" icon={<SparkIcon size={16} />}>
          <Link href={`/posts/${best.post_id}`} className="underline underline-offset-2">
            {best.title}
          </Link>{" "}
          on {platformLabel(best.platform)} reached {compactNumber(best.reach)} people and engaged{" "}
          {best.versus_average.toFixed(1)}× better than the workspace average.
        </Alert>
      ) : null}

      <ChartFrame
        title="Performance over time"
        description="One line per platform. Click a legend entry to isolate it."
        isEmpty={ts.points.length === 0}
        table={<SeriesTable points={ts.points} series={series} />}
        height={320}
        toolbar={
          <SegmentedControl
            size="sm"
            value={metric}
            onChange={setMetric}
            options={METRICS.map((item) => ({ value: item.value, label: item.label }))}
          />
        }
      >
        <TimeSeries points={ts.points} series={series} xFormatter={(value) => dayLabel(value)} />
      </ChartFrame>

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartFrame
          title="Platform comparison"
          description="Reach and engagement rate side by side."
          isEmpty={plat.length === 0}
          height={Math.max(180, plat.length * 34)}
        >
          <div className="flex h-full items-center">
            <div className="w-full">
              <RankedBars
                data={plat.map((row) => ({
                  key: row.platform,
                  label: row.label,
                  value: row.reach,
                  color: seriesVar(row.color_slot),
                  caption: percent(row.engagement_rate),
                }))}
              />
            </div>
          </div>
        </ChartFrame>

        <ChartFrame
          title="Content type performance"
          description="Whether media helps, measured on the same posts."
          isEmpty={ct.length === 0}
          height={260}
        >
          <GroupedBars
            rows={ct.map((row) => ({
              label: row.label,
              posts: row.posts,
              reach: Math.round(row.reach),
            }))}
            series={[
              { key: "reach", label: "Average reach", color: "var(--series-1)" },
              { key: "posts", label: "Posts", color: "var(--series-3)" },
            ]}
          />
        </ChartFrame>
      </div>

      <Card>
        <CardHeader
          title="Best time to post"
          icon={<ClockIcon size={15} />}
          description={bt.method}
          action={
            <Badge tone={bt.has_enough_data ? "good" : "warning"}>
              {bt.has_enough_data
                ? `${bt.recommendations.length} confident slots`
                : `Needs ${bt.minimum_samples} posts per slot`}
            </Badge>
          }
        />
        {bt.grid.length === 0 ? (
          <EmptyState
            icon={<ClockIcon size={20} />}
            title="Not enough published history yet"
            description="Once posts have published at a range of times, the grid fills in and confident slots are highlighted."
          />
        ) : (
          <>
            <Heatmap
              cells={bt.grid.map((cell) => ({
                row: cell.weekday,
                column: cell.hour,
                value: cell.value,
                samples: cell.samples,
                confident: cell.confident,
              }))}
              rowLabels={WEEKDAYS}
              columnLabels={Array.from({ length: 24 }, (_, hour) => hourLabel(hour))}
            />
            {bt.recommendations.length ? (
              <div className="flex flex-wrap gap-2 border-t border-[var(--border-hairline)] px-5 py-3">
                {bt.recommendations.map((slot) => (
                  <Tooltip
                    key={`${slot.weekday}-${slot.hour}`}
                    label={`${slot.samples} posts, mean engagement ${percent(slot.mean_engagement_rate)}. Ranked by a Wilson lower bound so one lucky post cannot win.`}
                  >
                    <span className="inline-flex items-center gap-1.5 rounded-[var(--radius-pill)] border border-[var(--brand)] bg-[var(--brand-soft)] px-2.5 py-1 text-[11px] font-medium text-[var(--brand-ink)]">
                      <ClockIcon size={12} />
                      {WEEKDAYS[slot.weekday]} {hourLabel(slot.hour)}
                    </span>
                  </Tooltip>
                ))}
                <span className="self-center text-[11px] text-[var(--ink-muted)]">
                  Times in {bt.timezone}
                </span>
              </div>
            ) : null}
          </>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Top posts"
            icon={<SparkIcon size={15} />}
            description="Highest engagement rate at the latest snapshot."
          />
          {lb.length === 0 ? (
            <EmptyState title="No published posts in this range" />
          ) : (
            <div className="scroll-x">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-[var(--border-hairline)] text-left text-[var(--ink-muted)]">
                    <th className="px-5 py-2 font-medium">Post</th>
                    <th className="px-3 py-2 text-right font-medium">Reach</th>
                    <th className="px-3 py-2 text-right font-medium">Rate</th>
                    <th className="px-5 py-2 text-right font-medium">vs average</th>
                  </tr>
                </thead>
                <tbody>
                  {lb.map((row) => (
                    <tr
                      key={row.target_id}
                      className="border-b border-[var(--border-hairline)] last:border-0 hover:bg-[var(--surface-3)]"
                    >
                      <td className="px-5 py-2.5">
                        <Link href={`/posts/${row.post_id}`} className="flex items-center gap-2">
                          <span style={{ color: platformColor(row.platform) }}>
                            <PlatformIcon platform={row.platform} size={14} />
                          </span>
                          <span className="max-w-[320px] truncate">{row.title}</span>
                        </Link>
                      </td>
                      <td className="tabular px-3 py-2.5 text-right">{compactNumber(row.reach)}</td>
                      <td className="tabular px-3 py-2.5 text-right">
                        {percent(row.engagement_rate)}
                      </td>
                      <td className="tabular px-5 py-2.5 text-right">
                        {row.versus_average ? (
                          <span
                            style={{
                              color:
                                row.versus_average >= 1
                                  ? "var(--delta-up)"
                                  : "var(--ink-muted)",
                            }}
                          >
                            {row.versus_average.toFixed(2)}×
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card id="reliability">
          <CardHeader
            title="Publish reliability"
            icon={<GaugeIcon size={15} />}
            description="What happened to every target created in this range."
          />
          <div className="space-y-4 p-5">
            <Meter
              value={rel.success_rate * 100}
              max={100}
              tone={rel.success_rate > 0.95 ? "good" : rel.success_rate > 0.8 ? "warning" : "critical"}
              label="Success rate"
              caption={percent(rel.success_rate, 1)}
            />
            <dl className="grid grid-cols-2 gap-3 text-xs">
              <Stat label="Average latency" value={latency(rel.latency_ms.average)} />
              <Stat label="95th percentile" value={latency(rel.latency_ms.p95)} />
              <Stat label="Attempts per publish" value={rel.average_attempts_to_publish.toFixed(2)} />
              <Stat label="Slowest" value={latency(rel.latency_ms.max)} />
            </dl>

            {rel.error_classes.length ? (
              <div>
                <p className="mb-2 text-[11px] font-medium text-[var(--ink-secondary)]">
                  Failures by class
                </p>
                <ul className="space-y-1.5">
                  {rel.error_classes.map((row) => (
                    <li key={row.error_class} className="flex items-center justify-between text-xs">
                      <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)]">
                        <AlertIcon size={12} />
                        {ERROR_CLASS_LABEL[row.error_class] ?? row.error_class}
                      </span>
                      <span className="tabular font-medium">{row.count}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <p className="text-xs text-[var(--ink-muted)]">
                No failed attempts recorded in this range.
              </p>
            )}
          </div>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartFrame
          title="Audience growth"
          description="Followers per platform over the last 90 days."
          isEmpty={aud.points.length === 0}
          height={280}
        >
          <TimeSeries
            points={aud.points}
            series={audienceSeries}
            xFormatter={(value) => dayLabel(value)}
          />
        </ChartFrame>

        <Card>
          <CardHeader
            title="Conversations"
            icon={<InfoIcon size={15} />}
            description="How much of the inbox is answered by automation versus a person."
          />
          <div className="space-y-4 p-5">
            <DonutBreakdown
              total={Object.values(ib.messages_sent).reduce((sum, value) => sum + value, 0)}
              centerLabel="replies sent"
              data={[
                {
                  key: "human",
                  label: "Human",
                  value: ib.messages_sent.human ?? 0,
                  color: "var(--series-1)",
                },
                {
                  key: "automation",
                  label: "Automation",
                  value: ib.messages_sent.automation ?? 0,
                  color: "var(--series-3)",
                },
                {
                  key: "ai",
                  label: "AI drafted",
                  value: ib.messages_sent.ai ?? 0,
                  color: "var(--series-7)",
                },
              ]}
            />
            <dl className="grid grid-cols-2 gap-3 text-xs">
              <Stat
                label="Average first response"
                value={duration(ib.average_first_response_seconds * 1000)}
              />
              <Stat label="Automated share" value={percent(ib.automated_share, 1)} />
            </dl>
            {ib.intents.length ? (
              <div>
                <p className="mb-2 text-[11px] font-medium text-[var(--ink-secondary)]">
                  What people are asking
                </p>
                <RankedBars
                  maxLabelWidth={140}
                  format={(value) => String(value)}
                  data={ib.intents.slice(0, 5).map((row, index) => ({
                    key: row.intent,
                    label: row.intent.replace(/_/g, " "),
                    value: row.count,
                    color: seriesVar((index % 8) + 1),
                  }))}
                />
              </div>
            ) : null}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Per account"
          icon={<LinkIcon size={15} />}
          description="Publishing volume and audience movement for each connected account."
        />
        <div className="scroll-x">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-[var(--border-hairline)] text-left text-[var(--ink-muted)]">
                <th className="px-5 py-2 font-medium">Account</th>
                <th className="px-3 py-2 text-right font-medium">Posts</th>
                <th className="px-3 py-2 text-right font-medium">Reach</th>
                <th className="px-3 py-2 text-right font-medium">Followers</th>
                <th className="px-5 py-2 text-right font-medium">Change</th>
              </tr>
            </thead>
            <tbody>
              {acc.map((row) => (
                <tr key={row.account_id} className="border-b border-[var(--border-hairline)] last:border-0">
                  <td className="px-5 py-2.5">
                    <span className="flex items-center gap-2">
                      <span style={{ color: platformColor(row.platform) }}>
                        <PlatformIcon platform={row.platform} size={14} />
                      </span>
                      {row.handle}
                    </span>
                  </td>
                  <td className="tabular px-3 py-2.5 text-right">{row.posts}</td>
                  <td className="tabular px-3 py-2.5 text-right">{compactNumber(row.reach)}</td>
                  <td className="tabular px-3 py-2.5 text-right">{compactNumber(row.followers)}</td>
                  <td
                    className="tabular px-5 py-2.5 text-right"
                    style={{
                      color:
                        row.follower_delta > 0
                          ? "var(--delta-up)"
                          : row.follower_delta < 0
                            ? "var(--delta-down)"
                            : "var(--ink-muted)",
                    }}
                  >
                    {row.follower_delta > 0 ? "+" : ""}
                    {compactNumber(row.follower_delta)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[11px] text-[var(--ink-muted)]">{label}</dt>
      <dd className="tabular mt-0.5 text-[13px] font-medium">{value}</dd>
    </div>
  );
}
