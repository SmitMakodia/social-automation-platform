"use client";

import { useEffect, useState } from "react";

import { MonitorIcon, MoonIcon, SunIcon } from "@/components/icons";
import { cn } from "@/lib/cn";
import { applyTheme, readStoredTheme, type ThemeMode } from "@/lib/theme";

const OPTIONS: { mode: ThemeMode; label: string; Icon: typeof SunIcon }[] = [
  { mode: "light", label: "Light theme", Icon: SunIcon },
  { mode: "system", label: "Match system theme", Icon: MonitorIcon },
  { mode: "dark", label: "Dark theme", Icon: MoonIcon },
];

export function ThemeToggle() {
  const [mode, setMode] = useState<ThemeMode>("system");
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMode(readStoredTheme());
    setMounted(true);
  }, []);

  function select(next: ThemeMode) {
    setMode(next);
    applyTheme(next);
  }

  return (
    <div
      role="radiogroup"
      aria-label="Color theme"
      className="inline-flex items-center gap-0.5 rounded-[var(--radius-pill)] border border-[var(--border-hairline)] bg-[var(--surface-1)] p-0.5"
    >
      {OPTIONS.map(({ mode: option, label, Icon }) => {
        const active = mounted && mode === option;
        return (
          <button
            key={option}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={label}
            title={label}
            onClick={() => select(option)}
            className={cn(
              "grid h-7 w-7 place-items-center rounded-[var(--radius-pill)] transition-colors duration-[var(--duration-fast)]",
              active
                ? "bg-[var(--brand)] text-[var(--brand-contrast)]"
                : "text-[var(--ink-muted)] hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]",
            )}
          >
            <Icon size={14} />
          </button>
        );
      })}
    </div>
  );
}
