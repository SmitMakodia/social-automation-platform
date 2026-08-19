"use client";

import { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as RTooltip,
  XAxis,
  YAxis,
} from "recharts";

import { ChartIcon, TableIcon, TrendDownIcon, TrendUpIcon } from "@/components/icons";
import { Card, EmptyState, SegmentedControl } from "@/components/ui";
import { cn } from "@/lib/cn";
import { compactNumber, fullNumber, percent, signedPercent } from "@/lib/format";

const GRID = "var(--grid-line)";
const AXIS = "var(--axis-line)";
const MUTED = "var(--ink-muted)";

const AXIS_STYLE = {
  fontSize: 11,
  fill: MUTED,
  fontVariantNumeric: "tabular-nums" as const,
};

export type Series = { key: string; label: string; color: string };
export type Point = { date: string; series: string; value: number };

function pivot(points: Point[], series: Series[]) {
  const byDate = new Map<string, Record<string, number | string>>();
  for (const point of points) {
    const row = byDate.get(point.date) ?? { date: point.date };
    row[point.series] = point.value;
    byDate.set(point.date, row);
  }
  const rows = [...byDate.values()].sort((a, b) =>
    String(a.date).localeCompare(String(b.date)),
  );
  for (const row of rows) {
    for (const item of series) if (row[item.key] === undefined) row[item.key] = 0;
  }
  return rows;
}

export function ChartFrame({
  title,
  description,
  toolbar,
  children,
  table,
  isEmpty,
  emptyMessage,
  height = 280,
}: {
  title: string;
  description?: string;
  toolbar?: React.ReactNode;
  children: React.ReactNode;
  table?: React.ReactNode;
  isEmpty?: boolean;
  emptyMessage?: string;
  height?: number;
}) {
  const [view, setView] = useState<"chart" | "table">("chart");

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 px-5 py-4">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold tracking-tight">{title}</h3>
          {description ? (
            <p className="mt-0.5 text-xs leading-relaxed text-[var(--ink-secondary)]">
              {description}
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {toolbar}
          {table ? (
            <SegmentedControl
              size="sm"
              value={view}
              onChange={setView}
              options={[
                { value: "chart", label: "Chart", icon: <ChartIcon size={12} /> },
                { value: "table", label: "Table", icon: <TableIcon size={12} /> },
              ]}
            />
          ) : null}
        </div>
      </div>
      <div className="px-2 pb-4">
        {isEmpty ? (
          <EmptyState
            icon={<ChartIcon size={20} />}
            title="Nothing to chart yet"
            description={emptyMessage ?? "Publish some posts and metrics will appear here."}
          />
        ) : view === "chart" ? (
          <div style={{ height }}>{children}</div>
        ) : (
          <div className="scroll-x px-3">{table}</div>
        )}
      </div>
    </Card>
  );
}

export function Legend({ series, active, onToggle }: { series: Series[]; active?: Set<string>; onToggle?: (key: string) => void }) {
  if (series.length < 2) return null;
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-5 pb-1">
      {series.map((item) => {
        const isActive = !active || active.has(item.key);
        return (
          <li key={item.key}>
            <button
              type="button"
              onClick={() => onToggle?.(item.key)}
              disabled={!onToggle}
              className={cn(
                "inline-flex items-center gap-1.5 text-xs transition-opacity duration-[var(--duration-fast)]",
                onToggle && "hover:opacity-100",
                isActive ? "text-[var(--ink-secondary)]" : "text-[var(--ink-muted)] opacity-45",
              )}
            >
              <span
                aria-hidden
                className="inline-block h-2.5 w-2.5 rounded-sm"
                style={{ background: item.color }}
              />
              {item.label}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function TooltipCard({
  label,
  rows,
  formatter,
}: {
  label: string;
  rows: { key: string; label: string; color: string; value: number }[];
  formatter: (value: number) => string;
}) {
  return (
    <div className="rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3 py-2 shadow-[var(--shadow-2)]">
      <p className="mb-1.5 text-[11px] font-medium text-[var(--ink-muted)]">{label}</p>
      <ul className="space-y-1">
        {rows.map((row) => (
          <li key={row.key} className="flex items-center justify-between gap-4 text-xs">
            <span className="inline-flex items-center gap-1.5 text-[var(--ink-secondary)]">
              <span
                aria-hidden
                className="inline-block h-2 w-2 rounded-sm"
                style={{ background: row.color }}
              />
              {row.label}
            </span>
            <span className="tabular font-medium text-[var(--ink-primary)]">
              {formatter(row.value)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function TimeSeries({
  points,
  series,
  format = compactNumber,
  mode = "line",
  xFormatter,
}: {
  points: Point[];
  series: Series[];
  format?: (value: number) => string;
  mode?: "line" | "area";
  xFormatter?: (value: string) => string;
}) {
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const visible = series.filter((item) => !hidden.has(item.key));
  const rows = useMemo(() => pivot(points, series), [points, series]);

  function toggle(key: string) {
    setHidden((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else if (current.size < series.length - 1) next.add(key);
      return next;
    });
  }

  const Chart = mode === "area" ? AreaChart : LineChart;

  return (
    <div className="flex h-full flex-col">
      <Legend
        series={series}
        active={new Set(visible.map((item) => item.key))}
        onToggle={toggle}
      />
      <div className="min-h-0 flex-1">
        <ResponsiveContainer width="100%" height="100%">
          <Chart data={rows} margin={{ top: 8, right: 16, bottom: 4, left: 4 }}>
            <CartesianGrid stroke={GRID} strokeDasharray="0" vertical={false} />
            <XAxis
              dataKey="date"
              tick={AXIS_STYLE}
              tickLine={false}
              axisLine={{ stroke: AXIS }}
              minTickGap={28}
              tickFormatter={xFormatter}
            />
            <YAxis
              tick={AXIS_STYLE}
              tickLine={false}
              axisLine={false}
              width={44}
              tickFormatter={(value: number) => format(value)}
            />
            <RTooltip
              cursor={{ stroke: AXIS, strokeWidth: 1 }}
              content={({ active, payload, label }) => {
                if (!active || !payload?.length) return null;
                return (
                  <TooltipCard
                    label={xFormatter ? xFormatter(String(label)) : String(label)}
                    formatter={format}
                    rows={payload
                      .map((entry) => {
                        const match = series.find((item) => item.key === entry.dataKey);
                        return match
                          ? {
                              key: match.key,
                              label: match.label,
                              color: match.color,
                              value: Number(entry.value ?? 0),
                            }
                          : null;
                      })
                      .filter(Boolean)
                      .sort((a, b) => b!.value - a!.value) as never}
                  />
                );
              }}
            />
            {visible.map((item) =>
              mode === "area" ? (
                <Area
                  key={item.key}
                  type="monotone"
                  dataKey={item.key}
                  stroke={item.color}
                  strokeWidth={2}
                  fill={item.color}
                  fillOpacity={0.12}
                  dot={false}
                  activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface-1)" }}
                />
              ) : (
                <Line
                  key={item.key}
                  type="monotone"
                  dataKey={item.key}
                  stroke={item.color}
                  strokeWidth={2}
                  dot={false}
                  activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface-1)" }}
                />
              ),
            )}
          </Chart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function RankedBars({
  data,
  format = compactNumber,
  maxLabelWidth = 132,
}: {
  data: { key: string; label: string; value: number; color: string; caption?: string }[];
  format?: (value: number) => string;
  maxLabelWidth?: number;
}) {
  const max = Math.max(...data.map((item) => item.value), 1);

  return (
    <ul className="space-y-2.5 px-5 py-1">
      {data.map((item) => (
        <li key={item.key} className="grid items-center gap-3" style={{ gridTemplateColumns: `${maxLabelWidth}px 1fr auto` }}>
          <span className="flex items-center gap-2 truncate text-xs text-[var(--ink-secondary)]">
            <span
              aria-hidden
              className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm"
              style={{ background: item.color }}
            />
            <span className="truncate">{item.label}</span>
          </span>
          <span className="h-4 w-full overflow-hidden rounded-r-[4px] bg-[var(--surface-3)]">
            <span
              className="block h-full rounded-r-[4px] transition-[width] duration-[var(--duration-slow)] ease-[var(--ease-out)]"
              style={{ width: `${(item.value / max) * 100}%`, background: item.color }}
            />
          </span>
          <span className="tabular whitespace-nowrap text-xs font-medium">
            {format(item.value)}
            {item.caption ? (
              <span className="ml-1.5 font-normal text-[var(--ink-muted)]">{item.caption}</span>
            ) : null}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function GroupedBars({
  rows,
  series,
  format = compactNumber,
}: {
  rows: Record<string, string | number>[];
  series: Series[];
  format?: (value: number) => string;
}) {
  return (
    <div className="flex h-full flex-col">
      <Legend series={series} />
      <div className="min-h-0 flex-1">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 8, right: 16, bottom: 4, left: 4 }} barGap={2}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="label" tick={AXIS_STYLE} tickLine={false} axisLine={{ stroke: AXIS }} />
            <YAxis
              tick={AXIS_STYLE}
              tickLine={false}
              axisLine={false}
              width={44}
              tickFormatter={(value: number) => format(value)}
            />
            <RTooltip
              cursor={{ fill: "var(--surface-3)", opacity: 0.5 }}
              content={({ active, payload, label }) => {
                if (!active || !payload?.length) return null;
                return (
                  <TooltipCard
                    label={String(label)}
                    formatter={format}
                    rows={payload
                      .map((entry) => {
                        const match = series.find((item) => item.key === entry.dataKey);
                        return match
                          ? {
                              key: match.key,
                              label: match.label,
                              color: match.color,
                              value: Number(entry.value ?? 0),
                            }
                          : null;
                      })
                      .filter(Boolean) as never}
                  />
                );
              }}
            />
            {series.map((item) => (
              <Bar
                key={item.key}
                dataKey={item.key}
                fill={item.color}
                radius={[4, 4, 0, 0]}
                maxBarSize={38}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function Sparkline({
  values,
  color = "var(--brand)",
  width = 88,
  height = 26,
}: {
  values: number[];
  color?: string;
  width?: number;
  height?: number;
}) {
  if (values.length < 2) {
    return <span className="inline-block" style={{ width, height }} aria-hidden />;
  }

  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const step = width / (values.length - 1);

  const points = values.map((value, index) => {
    const x = index * step;
    const y = height - 2 - ((value - min) / span) * (height - 4);
    return [x, y] as const;
  });

  const path = points.map(([x, y], index) => `${index === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const last = points[points.length - 1]!;

  return (
    <svg width={width} height={height} aria-hidden className="overflow-visible">
      <path d={path} fill="none" stroke={color} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={last[0]} cy={last[1]} r={2.5} fill={color} stroke="var(--surface-1)" strokeWidth={1.5} />
    </svg>
  );
}

export function StatTile({
  label,
  value,
  delta,
  format = "number",
  spark,
  sparkColor,
  href,
  caption,
}: {
  label: string;
  value: number;
  delta?: { percent: number | null; direction: string } | null;
  format?: "number" | "percent";
  spark?: number[];
  sparkColor?: string;
  href?: string;
  caption?: string;
}) {
  const display = format === "percent" ? percent(value) : compactNumber(value);
  const direction = delta?.direction ?? "flat";
  const tone =
    direction === "up"
      ? "var(--delta-up)"
      : direction === "down"
        ? "var(--delta-down)"
        : "var(--ink-muted)";

  const body = (
    <>
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs font-medium text-[var(--ink-secondary)]">{label}</p>
        {spark && spark.length > 1 ? (
          <Sparkline values={spark} color={sparkColor ?? "var(--brand)"} />
        ) : null}
      </div>
      <p className="tabular mt-2 text-[26px] font-semibold leading-none tracking-tight">
        {display}
      </p>
      <div className="mt-2 flex items-center gap-1.5 text-xs" style={{ color: tone }}>
        {direction === "up" ? (
          <TrendUpIcon size={13} />
        ) : direction === "down" ? (
          <TrendDownIcon size={13} />
        ) : null}
        <span className="tabular font-medium">
          {delta?.percent === null || delta?.percent === undefined
            ? "No prior period"
            : signedPercent(delta.percent)}
        </span>
        {caption ? <span className="text-[var(--ink-muted)]">{caption}</span> : null}
      </div>
    </>
  );

  if (href) {
    return (
      <a
        href={href}
        className="block rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-1)] p-4 shadow-[var(--shadow-1)] transition-[transform,box-shadow,border-color] duration-[var(--duration-base)] ease-[var(--ease-out)] hover:-translate-y-0.5 hover:border-[var(--border-strong)] hover:shadow-[var(--shadow-2)]"
      >
        {body}
      </a>
    );
  }

  return (
    <div className="rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-1)] p-4 shadow-[var(--shadow-1)]">
      {body}
    </div>
  );
}

const SEQ_STEPS = [
  "var(--seq-100)",
  "var(--seq-200)",
  "var(--seq-300)",
  "var(--seq-400)",
  "var(--seq-500)",
  "var(--seq-600)",
  "var(--seq-700)",
];

export function Heatmap({
  cells,
  rowLabels,
  columnLabels,
  format = percent,
  emptyLabel = "No data",
}: {
  cells: { row: number; column: number; value: number; samples: number; confident: boolean }[];
  rowLabels: string[];
  columnLabels: string[];
  format?: (value: number) => string;
  emptyLabel?: string;
}) {
  const lookup = new Map(cells.map((cell) => [`${cell.row}:${cell.column}`, cell]));
  const max = Math.max(...cells.map((cell) => cell.value), 0.0001);

  return (
    <div className="scroll-x px-5 pb-2">
      <table className="w-full border-separate" style={{ borderSpacing: 2 }}>
        <thead>
          <tr>
            <th className="w-9" />
            {columnLabels.map((label, index) => (
              <th
                key={label}
                className="pb-1 text-[10px] font-normal text-[var(--ink-muted)]"
                scope="col"
              >
                {index % 3 === 0 ? label : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rowLabels.map((rowLabel, rowIndex) => (
            <tr key={rowLabel}>
              <th
                scope="row"
                className="pr-2 text-right text-[10px] font-normal text-[var(--ink-muted)]"
              >
                {rowLabel}
              </th>
              {columnLabels.map((columnLabel, columnIndex) => {
                const cell = lookup.get(`${rowIndex}:${columnIndex}`);
                const ratio = cell ? cell.value / max : 0;
                const step = cell ? (SEQ_STEPS[Math.min(6, Math.round(ratio * 6))] ?? SEQ_STEPS[0]) : undefined;
                return (
                  <td key={columnLabel} className="p-0">
                    <div
                      title={
                        cell
                          ? `${rowLabel} ${columnLabel}: ${format(cell.value)} from ${cell.samples} post${cell.samples === 1 ? "" : "s"}${cell.confident ? "" : " (not enough data)"}`
                          : `${rowLabel} ${columnLabel}: ${emptyLabel}`
                      }
                      className={cn(
                        "h-6 w-full min-w-[16px] rounded-[3px] transition-transform duration-[var(--duration-fast)] hover:scale-110",
                        !cell && "bg-[var(--surface-3)]",
                        cell && !cell.confident && "opacity-45",
                      )}
                      style={cell ? { background: step } : undefined}
                    />
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 flex items-center gap-2 text-[10px] text-[var(--ink-muted)]">
        <span>Lower</span>
        {SEQ_STEPS.map((step) => (
          <span
            key={step}
            aria-hidden
            className="h-2.5 w-5 rounded-[2px]"
            style={{ background: step }}
          />
        ))}
        <span>Higher</span>
        <span className="ml-3 inline-flex items-center gap-1.5">
          <span aria-hidden className="h-2.5 w-5 rounded-[2px] bg-[var(--seq-400)] opacity-45" />
          Not enough samples
        </span>
      </div>
    </div>
  );
}

export function DonutBreakdown({
  data,
  total,
  centerLabel,
}: {
  data: { key: string; label: string; value: number; color: string }[];
  total: number;
  centerLabel: string;
}) {
  const size = 148;
  const stroke = 18;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;

  return (
    <div className="flex flex-wrap items-center justify-center gap-6 px-5 py-2">
      <svg width={size} height={size} className="shrink-0" role="img" aria-label={centerLabel}>
        <g transform={`translate(${size / 2} ${size / 2}) rotate(-90)`}>
          <circle r={radius} fill="none" stroke="var(--surface-3)" strokeWidth={stroke} />
          {data.map((item) => {
            const fraction = total > 0 ? item.value / total : 0;
            const length = fraction * circumference;
            const element = (
              <circle
                key={item.key}
                r={radius}
                fill="none"
                stroke={item.color}
                strokeWidth={stroke}
                strokeDasharray={`${Math.max(0, length - 2)} ${circumference - Math.max(0, length - 2)}`}
                strokeDashoffset={-offset}
              />
            );
            offset += length;
            return element;
          })}
        </g>
        <text
          x="50%"
          y="47%"
          textAnchor="middle"
          className="tabular"
          style={{ fontSize: 22, fontWeight: 600, fill: "var(--ink-primary)" }}
        >
          {compactNumber(total)}
        </text>
        <text
          x="50%"
          y="61%"
          textAnchor="middle"
          style={{ fontSize: 10, fill: "var(--ink-muted)" }}
        >
          {centerLabel}
        </text>
      </svg>
      <ul className="min-w-[150px] space-y-2">
        {data.map((item) => (
          <li key={item.key} className="flex items-center justify-between gap-4 text-xs">
            <span className="inline-flex items-center gap-2 text-[var(--ink-secondary)]">
              <span
                aria-hidden
                className="inline-block h-2.5 w-2.5 rounded-sm"
                style={{ background: item.color }}
              />
              {item.label}
            </span>
            <span className="tabular font-medium">{fullNumber(item.value)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function SeriesTable({
  points,
  series,
  format = fullNumber,
}: {
  points: Point[];
  series: Series[];
  format?: (value: number) => string;
}) {
  const rows = useMemo(() => pivot(points, series), [points, series]);
  return (
    <table className="w-full text-xs">
      <thead>
        <tr className="border-b border-[var(--border-hairline)] text-left text-[var(--ink-muted)]">
          <th className="py-2 pr-3 font-medium">Date</th>
          {series.map((item) => (
            <th key={item.key} className="py-2 pr-3 text-right font-medium">
              {item.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={String(row.date)} className="border-b border-[var(--border-hairline)]">
            <td className="tabular py-1.5 pr-3 text-[var(--ink-secondary)]">{String(row.date)}</td>
            {series.map((item) => (
              <td key={item.key} className="tabular py-1.5 pr-3 text-right">
                {format(Number(row[item.key] ?? 0))}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
