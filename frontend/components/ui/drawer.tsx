"use client";

import { useEffect } from "react";

import { CloseIcon } from "@/components/icons";

export function Drawer({
  open,
  onClose,
  title,
  description,
  icon,
  footer,
  children,
  width = 400,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  icon?: React.ReactNode;
  footer?: React.ReactNode;
  children: React.ReactNode;
  width?: number;
}) {
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    if (open) document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        aria-hidden
        onClick={onClose}
        className="absolute inset-0 animate-[fadeIn_.15s_ease-out] bg-[color-mix(in_srgb,var(--ink-primary)_38%,transparent)]"
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={title}
        style={{ maxWidth: `${width}px` }}
        className="relative flex h-full w-full animate-[slideIn_.2s_var(--ease-out)] flex-col border-l border-[var(--border-hairline)] bg-[var(--surface-1)] shadow-[var(--shadow-3)]"
      >
        <header className="flex items-start gap-2.5 border-b border-[var(--border-hairline)] px-5 py-3.5">
          {icon ? (
            <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-[var(--radius-md)] bg-[var(--brand-soft)] text-[var(--brand-ink)]">
              {icon}
            </span>
          ) : null}
          <span className="min-w-0 flex-1">
            <span className="block text-[13px] font-semibold">{title}</span>
            {description ? (
              <span className="block text-[11px] text-[var(--ink-muted)]">{description}</span>
            ) : null}
          </span>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="grid h-7 w-7 shrink-0 place-items-center rounded-[var(--radius-md)] text-[var(--ink-muted)] transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]"
          >
            <CloseIcon size={14} />
          </button>
        </header>

        <div className="scroll-y min-h-0 flex-1">{children}</div>

        {footer ? (
          <footer className="border-t border-[var(--border-hairline)] px-5 py-3">{footer}</footer>
        ) : null}
      </aside>
    </div>
  );
}
