"use client";

import { useEffect, useState } from "react";

import { CheckIcon, CopyIcon } from "@/components/icons";
import { cn } from "@/lib/cn";

async function writeToClipboard(value: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value);
      return true;
    }
  } catch {
    // fall through to the textarea fallback
  }

  try {
    const holder = document.createElement("textarea");
    holder.value = value;
    holder.setAttribute("readonly", "");
    holder.style.position = "fixed";
    holder.style.opacity = "0";
    document.body.appendChild(holder);
    holder.select();
    const copied = document.execCommand("copy");
    document.body.removeChild(holder);
    return copied;
  } catch {
    return false;
  }
}

export function CopyField({
  label,
  value,
  onCopied,
  className,
}: {
  label: string;
  value: string;
  onCopied?: () => void;
  className?: string;
}) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(() => {
    if (state === "idle") return;
    const timer = window.setTimeout(() => setState("idle"), 1800);
    return () => window.clearTimeout(timer);
  }, [state]);

  async function copy() {
    const ok = await writeToClipboard(value);
    setState(ok ? "copied" : "failed");
    if (ok) onCopied?.();
  }

  return (
    <button
      type="button"
      onClick={copy}
      aria-label={`Copy ${label}: ${value}`}
      className={cn(
        "group flex w-full items-center justify-between gap-3 rounded-[var(--radius-md)] border px-3 py-2 text-left transition-all duration-[var(--duration-fast)] ease-[var(--ease-out)] active:scale-[0.99]",
        state === "copied"
          ? "border-[var(--status-good)] bg-[color-mix(in_srgb,var(--status-good)_10%,transparent)]"
          : state === "failed"
            ? "border-[var(--status-critical)]"
            : "border-[var(--border-hairline)] bg-[var(--surface-2)] hover:border-[var(--brand)] hover:bg-[var(--surface-3)]",
        className,
      )}
    >
      <span className="min-w-0">
        <span className="block text-[10px] uppercase tracking-wide text-[var(--ink-muted)]">
          {label}
        </span>
        <span className="tabular block truncate text-[13px] font-medium">{value}</span>
      </span>
      <span
        className={cn(
          "flex shrink-0 items-center gap-1.5 text-[11px] font-medium transition-colors",
          state === "copied"
            ? "text-[var(--status-good)]"
            : state === "failed"
              ? "text-[var(--status-critical)]"
              : "text-[var(--ink-muted)] group-hover:text-[var(--brand)]",
        )}
      >
        {state === "copied" ? (
          <>
            <CheckIcon size={13} />
            Copied
          </>
        ) : state === "failed" ? (
          "Select and copy"
        ) : (
          <>
            <CopyIcon size={13} />
            Copy
          </>
        )}
      </span>
    </button>
  );
}
