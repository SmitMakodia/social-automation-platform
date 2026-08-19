"use client";

import { useState } from "react";

import { ChartFrame, RankedBars, SeriesTable, TimeSeries } from "@/components/charts";
import { SegmentedControl } from "@/components/ui";
import { compactNumber, dayLabel, percent } from "@/lib/format";
import { seriesVar } from "@/lib/platforms";

type SeriesResponse = {
  series: { key: string; label: string; color_slot: number }[];
  points: { date: string; series: string; value: number }[];
};

type PlatformRow = {
  platform: string;
  label: string;
  color_slot: number;
  posts: number;
  reach: number;
  engagements: number;
  engagement_rate: number;
  reach_per_post: number;
};

const COMPARE_METRICS = [
  { value: "reach", label: "Reach" },
  { value: "engagements", label: "Engagements" },
  { value: "posts", label: "Posts" },
] as const;

export function OverviewCharts({
  timeseries,
  platforms,
  range,
}: {
  timeseries: SeriesResponse;
  platforms: PlatformRow[];
  range: string;
}) {
  const [compare, setCompare] = useState<(typeof COMPARE_METRICS)[number]["value"]>("reach");

  const series = timeseries.series.map((item) => ({
    key: item.key,
    label: item.label,
    color: seriesVar(item.color_slot),
  }));

  const bars = platforms
    .map((row) => ({
      key: row.platform,
      label: row.label,
      value: row[compare],
      color: seriesVar(row.color_slot),
      caption: compare === "reach" ? percent(row.engagement_rate) : undefined,
    }))
    .sort((a, b) => b.value - a.value);

  return (
    <div className="space-y-4">
      <ChartFrame
        title="Reach over time"
        description={`Daily reach per platform for the last ${range}.`}
        isEmpty={timeseries.points.length === 0}
        table={<SeriesTable points={timeseries.points} series={series} />}
        height={300}
      >
        <TimeSeries
          points={timeseries.points}
          series={series}
          mode="area"
          xFormatter={(value) => dayLabel(value)}
        />
      </ChartFrame>

      <ChartFrame
        title="Platform comparison"
        description="Each platform against the same measure, sorted highest first."
        isEmpty={platforms.length === 0}
        height={Math.max(160, platforms.length * 34)}
        toolbar={
          <SegmentedControl
            size="sm"
            value={compare}
            onChange={setCompare}
            options={COMPARE_METRICS.map((metric) => ({
              value: metric.value,
              label: metric.label,
            }))}
          />
        }
        table={
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-[var(--border-hairline)] text-left text-[var(--ink-muted)]">
                <th className="py-2 pr-3 font-medium">Platform</th>
                <th className="py-2 pr-3 text-right font-medium">Posts</th>
                <th className="py-2 pr-3 text-right font-medium">Reach</th>
                <th className="py-2 pr-3 text-right font-medium">Engagements</th>
                <th className="py-2 pr-3 text-right font-medium">Rate</th>
                <th className="py-2 pr-3 text-right font-medium">Reach per post</th>
              </tr>
            </thead>
            <tbody>
              {platforms.map((row) => (
                <tr key={row.platform} className="border-b border-[var(--border-hairline)]">
                  <td className="py-1.5 pr-3">{row.label}</td>
                  <td className="tabular py-1.5 pr-3 text-right">{row.posts}</td>
                  <td className="tabular py-1.5 pr-3 text-right">{compactNumber(row.reach)}</td>
                  <td className="tabular py-1.5 pr-3 text-right">
                    {compactNumber(row.engagements)}
                  </td>
                  <td className="tabular py-1.5 pr-3 text-right">{percent(row.engagement_rate)}</td>
                  <td className="tabular py-1.5 pr-3 text-right">
                    {compactNumber(row.reach_per_post)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        }
      >
        <div className="flex h-full items-center">
          <div className="w-full">
            <RankedBars data={bars} />
          </div>
        </div>
      </ChartFrame>
    </div>
  );
}
