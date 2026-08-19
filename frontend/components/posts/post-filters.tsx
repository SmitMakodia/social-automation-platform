"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, useTransition } from "react";

import { FilterIcon, SearchIcon } from "@/components/icons";
import { Button, Card, Input, Select } from "@/components/ui";
import { PLATFORMS, platformLabel, STATUS_LABEL } from "@/lib/platforms";

const STATUSES = [
  "draft",
  "in_review",
  "changes_requested",
  "approved",
  "scheduled",
  "publishing",
  "published",
  "partially_failed",
  "failed",
  "cancelled",
];

export function PostFilters({
  status,
  platform,
  search,
}: {
  status: string;
  platform: string;
  search: string;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, startTransition] = useTransition();
  const [term, setTerm] = useState(search);

  function apply(next: Record<string, string>) {
    const query = new URLSearchParams(params.toString());
    for (const [key, value] of Object.entries(next)) {
      if (value) query.set(key, value);
      else query.delete(key);
    }
    startTransition(() => router.push(`${pathname}?${query.toString()}`));
  }

  return (
    <Card className={pending ? "opacity-70 transition-opacity" : "transition-opacity"}>
      <div className="flex flex-wrap items-end gap-3 p-4">
        <div className="min-w-[180px] flex-1">
          <label className="mb-1 block text-[11px] font-medium text-[var(--ink-secondary)]">
            Search
          </label>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              apply({ search: term });
            }}
            className="relative"
          >
            <span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-muted)]">
              <SearchIcon size={14} />
            </span>
            <Input
              value={term}
              onChange={(event) => setTerm(event.target.value)}
              placeholder="Search message text"
              className="pl-8"
            />
          </form>
        </div>

        <div className="w-[170px]">
          <label className="mb-1 block text-[11px] font-medium text-[var(--ink-secondary)]">
            Status
          </label>
          <Select value={status} onChange={(event) => apply({ status: event.target.value })}>
            <option value="">All statuses</option>
            {STATUSES.map((value) => (
              <option key={value} value={value}>
                {STATUS_LABEL[value] ?? value}
              </option>
            ))}
          </Select>
        </div>

        <div className="w-[170px]">
          <label className="mb-1 block text-[11px] font-medium text-[var(--ink-secondary)]">
            Platform
          </label>
          <Select value={platform} onChange={(event) => apply({ platform: event.target.value })}>
            <option value="">All platforms</option>
            {PLATFORMS.map((value) => (
              <option key={value} value={value}>
                {platformLabel(value)}
              </option>
            ))}
          </Select>
        </div>

        {status || platform || search ? (
          <Button
            variant="ghost"
            size="md"
            onClick={() => {
              setTerm("");
              apply({ status: "", platform: "", search: "" });
            }}
          >
            <FilterIcon size={14} />
            Clear
          </Button>
        ) : null}
      </div>
    </Card>
  );
}
