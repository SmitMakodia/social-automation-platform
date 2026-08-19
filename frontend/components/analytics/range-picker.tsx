"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTransition } from "react";

import { SegmentedControl } from "@/components/ui";

const RANGES = [
  { value: "7d", label: "7d" },
  { value: "30d", label: "30d" },
  { value: "90d", label: "90d" },
  { value: "mtd", label: "MTD" },
] as const;

export function RangePicker({ value, param = "range" }: { value: string; param?: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [pending, startTransition] = useTransition();

  function change(next: string) {
    const params = new URLSearchParams(searchParams.toString());
    params.set(param, next);
    startTransition(() => router.push(`${pathname}?${params.toString()}`));
  }

  return (
    <div className={pending ? "opacity-60 transition-opacity" : "transition-opacity"}>
      <SegmentedControl
        value={value}
        onChange={change}
        options={RANGES.map((range) => ({ value: range.value, label: range.label }))}
      />
    </div>
  );
}
