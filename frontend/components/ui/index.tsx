"use client";

import * as TabsPrimitive from "@radix-ui/react-tabs";
import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import type { ButtonHTMLAttributes, HTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { forwardRef } from "react";

import { cn } from "@/lib/cn";

type Tone = "good" | "warning" | "serious" | "critical" | "neutral" | "brand";

const TONE_VAR: Record<Tone, string> = {
  good: "var(--status-good)",
  warning: "var(--status-warning)",
  serious: "var(--status-serious)",
  critical: "var(--status-critical)",
  neutral: "var(--status-neutral)",
  brand: "var(--brand)",
};

export function Card({
  className,
  interactive,
  ...props
}: HTMLAttributes<HTMLDivElement> & { interactive?: boolean }) {
  return (
    <div
      className={cn(
        "rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-1)] shadow-[var(--shadow-1)]",
        interactive &&
          "transition-[transform,box-shadow,border-color] duration-[var(--duration-base)] ease-[var(--ease-out)] hover:-translate-y-0.5 hover:border-[var(--border-strong)] hover:shadow-[var(--shadow-2)]",
        className,
      )}
      {...props}
    />
  );
}

export function CardHeader({
  title,
  description,
  action,
  icon,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  icon?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-hairline)] px-5 py-4",
        className,
      )}
    >
      <div className="flex min-w-0 items-start gap-2.5">
        {icon ? <span className="mt-0.5 text-[var(--ink-muted)]">{icon}</span> : null}
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold tracking-tight">{title}</h2>
          {description ? (
            <p className="mt-0.5 text-xs leading-relaxed text-[var(--ink-secondary)]">
              {description}
            </p>
          ) : null}
        </div>
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "quiet";
  size?: "sm" | "md" | "lg" | "icon";
  loading?: boolean;
};

const BUTTON_VARIANT: Record<NonNullable<ButtonProps["variant"]>, string> = {
  primary:
    "bg-[var(--brand)] text-[var(--brand-contrast)] hover:bg-[var(--brand-hover)] disabled:bg-[var(--ink-muted)]",
  secondary:
    "border border-[var(--border-strong)] bg-[var(--surface-2)] text-[var(--ink-primary)] hover:bg-[var(--surface-3)]",
  ghost:
    "border border-transparent text-[var(--ink-secondary)] hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]",
  danger:
    "bg-[var(--status-critical)] text-white hover:brightness-110",
  quiet: "text-[var(--ink-secondary)] underline-offset-4 hover:text-[var(--ink-primary)] hover:underline",
};

const BUTTON_SIZE: Record<NonNullable<ButtonProps["size"]>, string> = {
  sm: "h-7 gap-1.5 px-2.5 text-xs",
  md: "h-9 gap-2 px-3.5 text-[13px]",
  lg: "h-11 gap-2 px-5 text-sm",
  icon: "h-9 w-9 justify-center",
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant = "secondary", size = "md", loading, children, disabled, ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center rounded-[var(--radius-md)] font-medium transition-all duration-[var(--duration-fast)] ease-[var(--ease-out)] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-55 disabled:active:scale-100",
        BUTTON_VARIANT[variant],
        BUTTON_SIZE[size],
        className,
      )}
      {...props}
    >
      {loading ? <Spinner /> : null}
      {children}
    </button>
  );
});

export function Spinner({ size = 14 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden
      className="animate-spin"
    >
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2.5" opacity="0.25" />
      <path
        d="M21 12a9 9 0 0 0-9-9"
        stroke="currentColor"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function Badge({
  tone = "neutral",
  children,
  className,
  icon,
}: {
  tone?: Tone;
  children: ReactNode;
  className?: string;
  icon?: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-[var(--radius-pill)] border px-2 py-0.5 text-[11px] font-medium leading-5",
        className,
      )}
      style={{
        borderColor: TONE_VAR[tone],
        color: tone === "neutral" ? "var(--ink-secondary)" : TONE_VAR[tone],
        background: "color-mix(in srgb, currentColor 8%, transparent)",
      }}
    >
      {icon ?? <StatusDot tone={tone} />}
      {children}
    </span>
  );
}

export function StatusDot({ tone = "neutral", size = 7 }: { tone?: Tone; size?: number }) {
  return (
    <span
      aria-hidden
      className="inline-block shrink-0 rounded-full"
      style={{ width: size, height: size, background: TONE_VAR[tone] }}
    />
  );
}

export function Pill({
  color,
  children,
  className,
}: {
  color: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-[var(--radius-pill)] bg-[var(--surface-3)] px-2 py-0.5 text-[11px] font-medium text-[var(--ink-secondary)]",
        className,
      )}
    >
      <span
        aria-hidden
        className="inline-block h-2 w-2 rounded-full"
        style={{ background: color }}
      />
      {children}
    </span>
  );
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...props }, ref) {
    return (
      <input
        ref={ref}
        className={cn(
          "h-9 w-full rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3 text-[13px] text-[var(--ink-primary)] outline-none transition-colors duration-[var(--duration-fast)] placeholder:text-[var(--ink-muted)] hover:border-[var(--border-strong)] focus:border-[var(--brand)] disabled:opacity-60",
          className,
        )}
        {...props}
      />
    );
  },
);

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className, ...props }, ref) {
    return (
      <textarea
        ref={ref}
        className={cn(
          "w-full resize-y rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3 py-2.5 text-[13px] leading-relaxed text-[var(--ink-primary)] outline-none transition-colors duration-[var(--duration-fast)] placeholder:text-[var(--ink-muted)] hover:border-[var(--border-strong)] focus:border-[var(--brand)]",
          className,
        )}
        {...props}
      />
    );
  },
);

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(
  function Select({ className, children, ...props }, ref) {
    return (
      <select
        ref={ref}
        className={cn(
          "h-9 w-full appearance-none rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3 pr-8 text-[13px] text-[var(--ink-primary)] outline-none transition-colors duration-[var(--duration-fast)] hover:border-[var(--border-strong)] focus:border-[var(--brand)]",
          className,
        )}
        style={{
          backgroundImage:
            "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%238a7f73' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='M6 9l6 6 6-6'/></svg>\")",
          backgroundRepeat: "no-repeat",
          backgroundPosition: "right 8px center",
        }}
        {...props}
      >
        {children}
      </select>
    );
  },
);

export function Field({
  label,
  hint,
  error,
  children,
  htmlFor,
  action,
}: {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
  htmlFor?: string;
  action?: ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={htmlFor} className="text-xs font-medium text-[var(--ink-secondary)]">
          {label}
        </label>
        {action}
      </div>
      {children}
      {error ? (
        <p className="text-xs text-[var(--status-critical)]">{error}</p>
      ) : hint ? (
        <p className="text-xs leading-relaxed text-[var(--ink-muted)]">{hint}</p>
      ) : null}
    </div>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "inline-flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition-colors duration-[var(--duration-base)] disabled:cursor-not-allowed disabled:opacity-50",
        checked ? "bg-[var(--brand)]" : "bg-[var(--border-strong)]",
      )}
    >
      <span
        aria-hidden
        className={cn(
          "block h-4 w-4 rounded-full bg-white shadow-sm transition-transform duration-[var(--duration-base)] ease-[var(--ease-out)]",
          checked ? "translate-x-4" : "translate-x-0",
        )}
      />
    </button>
  );
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  size = "md",
}: {
  options: { value: T; label: string; icon?: ReactNode }[];
  value: T;
  onChange: (next: T) => void;
  size?: "sm" | "md";
}) {
  return (
    <div
      role="radiogroup"
      className="inline-flex items-center gap-0.5 rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-1)] p-0.5"
    >
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(option.value)}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-[calc(var(--radius-md)-2px)] font-medium transition-colors duration-[var(--duration-fast)]",
              size === "sm" ? "h-6 px-2 text-[11px]" : "h-7 px-2.5 text-xs",
              active
                ? "bg-[var(--brand)] text-[var(--brand-contrast)]"
                : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]",
            )}
          >
            {option.icon}
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

export const Tabs = TabsPrimitive.Root;

export function TabsList({ className, ...props }: TabsPrimitive.TabsListProps) {
  return (
    <TabsPrimitive.List
      className={cn(
        "scroll-x flex items-center gap-1 border-b border-[var(--border-hairline)]",
        className,
      )}
      {...props}
    />
  );
}

export function TabTrigger({ className, ...props }: TabsPrimitive.TabsTriggerProps) {
  return (
    <TabsPrimitive.Trigger
      className={cn(
        "relative -mb-px shrink-0 border-b-2 border-transparent px-3 py-2 text-[13px] font-medium text-[var(--ink-secondary)] transition-colors duration-[var(--duration-fast)] hover:text-[var(--ink-primary)] data-[state=active]:border-[var(--brand)] data-[state=active]:text-[var(--ink-primary)]",
        className,
      )}
      {...props}
    />
  );
}

export const TabPanel = TabsPrimitive.Content;

export function Tooltip({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <TooltipPrimitive.Provider delayDuration={200}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            sideOffset={6}
            className="z-50 max-w-xs rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-2.5 py-1.5 text-xs leading-relaxed text-[var(--ink-primary)] shadow-[var(--shadow-2)]"
          >
            {label}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 px-6 py-14 text-center">
      {icon ? (
        <span className="grid h-11 w-11 place-items-center rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-3)] text-[var(--ink-muted)]">
          {icon}
        </span>
      ) : null}
      <div>
        <p className="text-sm font-medium">{title}</p>
        {description ? (
          <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-[var(--ink-secondary)]">
            {description}
          </p>
        ) : null}
      </div>
      {action}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "animate-pulse rounded-[var(--radius-md)] bg-[var(--surface-3)]",
        className,
      )}
    />
  );
}

export function Meter({
  value,
  max,
  tone = "brand",
  label,
  caption,
}: {
  value: number;
  max: number;
  tone?: Tone;
  label?: string;
  caption?: string;
}) {
  const safeMax = max > 0 ? max : 1;
  const ratio = Math.max(0, Math.min(1, value / safeMax));
  return (
    <div className="space-y-1.5">
      {label ? (
        <div className="flex items-baseline justify-between gap-2 text-xs">
          <span className="text-[var(--ink-secondary)]">{label}</span>
          <span className="tabular font-medium">{caption}</span>
        </div>
      ) : null}
      <div
        className="h-1.5 w-full overflow-hidden rounded-[var(--radius-pill)] bg-[var(--surface-3)]"
        role="meter"
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={safeMax}
        aria-label={label}
      >
        <div
          className="h-full rounded-[var(--radius-pill)] transition-[width] duration-[var(--duration-slow)] ease-[var(--ease-out)]"
          style={{ width: `${ratio * 100}%`, background: TONE_VAR[tone] }}
        />
      </div>
    </div>
  );
}

export function Avatar({
  name,
  src,
  size = 28,
}: {
  name: string;
  src?: string | null;
  size?: number;
}) {
  const initials = name
    .split(" ")
    .map((part) => part[0])
    .filter(Boolean)
    .slice(0, 2)
    .join("")
    .toUpperCase();

  if (src) {
    return (
      <img
        src={src}
        alt=""
        width={size}
        height={size}
        className="rounded-full object-cover"
        style={{ width: size, height: size }}
      />
    );
  }

  return (
    <span
      aria-hidden
      className="grid shrink-0 place-items-center rounded-full bg-[var(--brand-soft)] font-semibold text-[var(--brand-ink)]"
      style={{ width: size, height: size, fontSize: size * 0.36 }}
    >
      {initials || "?"}
    </span>
  );
}

export function Alert({
  tone = "warning",
  title,
  children,
  icon,
  action,
}: {
  tone?: Tone;
  title: string;
  children?: ReactNode;
  icon?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div
      className="flex flex-wrap items-start gap-3 rounded-[var(--radius-md)] border px-3.5 py-3"
      style={{
        borderColor: TONE_VAR[tone],
        background: `color-mix(in srgb, ${TONE_VAR[tone]} 7%, var(--surface-1))`,
      }}
    >
      <span className="mt-0.5 shrink-0" style={{ color: TONE_VAR[tone] }}>
        {icon}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-[13px] font-medium">{title}</p>
        {children ? (
          <div className="mt-1 text-xs leading-relaxed text-[var(--ink-secondary)]">{children}</div>
        ) : null}
      </div>
      {action}
    </div>
  );
}
