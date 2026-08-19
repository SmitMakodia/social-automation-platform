"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import {
  BarChartIcon,
  BellIcon,
  CalendarIcon,
  ChartIcon,
  ComposeIcon,
  DriveIcon,
  EyeIcon,
  FlowIcon,
  GaugeIcon,
  InboxIcon,
  LinkIcon,
  LogoutIcon,
  MediaIcon,
  MenuIcon,
  QueueIcon,
  SettingsIcon,
  ShieldIcon,
  CloseIcon,
} from "@/components/icons";
import { ThemeToggle } from "@/components/theme/theme-toggle";
import { Avatar, Badge } from "@/components/ui";
import { apiFetch, subscribeToEvents } from "@/lib/api-client";
import { cn } from "@/lib/cn";

type Membership = { workspace: { id: string; name: string; slug: string }; role: string };
type Session = {
  user: { id: string; email: string; full_name: string };
  workspaces: Membership[];
  active_workspace_id: string | null;
  impersonating?: { full_name: string; email: string } | null;
};

const NAV = [
  { href: "/", label: "Overview", icon: GaugeIcon, exact: true },
  { href: "/composer", label: "Composer", icon: ComposeIcon },
  { href: "/calendar", label: "Calendar", icon: CalendarIcon },
  { href: "/posts", label: "Posts", icon: QueueIcon },
  { href: "/analytics", label: "Analytics", icon: ChartIcon },
  { href: "/inbox", label: "Inbox", icon: InboxIcon },
  { href: "/automations", label: "Automations", icon: FlowIcon },
  { href: "/media", label: "Media", icon: MediaIcon },
  { href: "/sources", label: "Sources", icon: DriveIcon },
  { href: "/accounts", label: "Accounts", icon: LinkIcon },
];

const SECONDARY = [
  { href: "/settings", label: "Setup", icon: SettingsIcon },
  { href: "/audit", label: "Audit log", icon: ShieldIcon },
];

export function AppShell({
  session,
  children,
}: {
  session: Session;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [live, setLive] = useState<{ text: string; tone: "good" | "critical" | "warning" } | null>(
    null,
  );

  useEffect(() => setOpen(false), [pathname]);

  useEffect(() => {
    const unsubscribe = subscribeToEvents("/events/stream", {
      onMessage: (event) => {
        try {
          const payload = JSON.parse(event.data);
          const map: Record<string, { text: string; tone: "good" | "critical" | "warning" }> = {
            "publish.succeeded": { text: `Published to ${payload.platform}`, tone: "good" },
            "publish.failed": { text: `${payload.platform} publish failed`, tone: "critical" },
            "publish.deferred": { text: `${payload.platform} deferred`, tone: "warning" },
            "publish.retrying": { text: `${payload.platform} retrying`, tone: "warning" },
            "inbox.new": { text: `New ${payload.kind} on ${payload.platform}`, tone: "warning" },
          };
          const next = map[payload.event];
          if (next) {
            setLive(next);
            window.setTimeout(() => setLive(null), 6000);
          }
        } catch {
          return;
        }
      },
    });
    return unsubscribe;
  }, []);

  const workspace = session.workspaces.find(
    (item) => item.workspace.id === session.active_workspace_id,
  )?.workspace;
  const role = session.workspaces.find(
    (item) => item.workspace.id === session.active_workspace_id,
  )?.role;

  async function signOut() {
    await apiFetch("/auth/logout", { method: "POST" }).catch(() => undefined);
    window.location.href = "/login";
  }

  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b border-[var(--border-hairline)] bg-[var(--surface-1)] px-4 py-2.5 lg:hidden">
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          aria-label={open ? "Close navigation" : "Open navigation"}
          aria-expanded={open}
          className="grid h-8 w-8 place-items-center rounded-[var(--radius-md)] text-[var(--ink-secondary)] hover:bg-[var(--surface-3)]"
        >
          {open ? <MenuIcon size={18} /> : <MenuIcon size={18} />}
        </button>
        <span className="truncate text-sm font-semibold">{workspace?.name ?? "Workspace"}</span>
        <ThemeToggle />
      </header>

      <nav
        aria-label="Primary"
        className={cn(
          "z-20 w-full shrink-0 border-b border-[var(--border-hairline)] bg-[var(--surface-1)] lg:sticky lg:top-0 lg:h-dvh lg:w-60 lg:border-b-0 lg:border-r",
          open ? "block" : "hidden lg:flex lg:flex-col",
        )}
      >
        <div className="hidden border-b border-[var(--border-hairline)] px-3 py-3.5 lg:block">
          <div className="flex items-center gap-2.5">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-[var(--radius-md)] bg-[var(--brand)] text-[var(--brand-contrast)]">
              <BarChartIcon size={17} />
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[13px] font-semibold leading-tight">
                {workspace?.name ?? "Workspace"}
              </p>
              <p className="mt-0.5 truncate text-[11px] capitalize leading-tight text-[var(--ink-muted)]">
                {role} workspace
              </p>
            </div>
          </div>
        </div>

        <ul className="flex flex-col gap-0.5 overflow-y-auto px-2 py-2 lg:flex-1">
          {NAV.map((item) => {
            const active = item.exact ? pathname === item.href : pathname.startsWith(item.href);
            const Icon = item.icon;
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "group flex items-center gap-2.5 rounded-[var(--radius-md)] px-2.5 py-2 text-[13px] font-medium transition-colors duration-[var(--duration-fast)]",
                    active
                      ? "bg-[var(--brand-soft)] text-[var(--brand-ink)]"
                      : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]",
                  )}
                >
                  <Icon size={16} />
                  {item.label}
                </Link>
              </li>
            );
          })}

          <li className="my-2 border-t border-[var(--border-hairline)]" />

          {SECONDARY.map((item) => {
            const active = pathname.startsWith(item.href);
            const Icon = item.icon;
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex items-center gap-2.5 rounded-[var(--radius-md)] px-2.5 py-2 text-[13px] font-medium transition-colors duration-[var(--duration-fast)]",
                    active
                      ? "bg-[var(--brand-soft)] text-[var(--brand-ink)]"
                      : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]",
                  )}
                >
                  <Icon size={16} />
                  {item.label}
                </Link>
              </li>
            );
          })}
        </ul>

        <div className="space-y-2 border-t border-[var(--border-hairline)] p-3">
          <div className="hidden items-center justify-between gap-2 lg:flex">
            <span className="text-[11px] font-medium text-[var(--ink-muted)]">Appearance</span>
            <ThemeToggle />
          </div>

          <div className="flex items-center gap-2 rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] p-2">
            <Avatar name={session.user.full_name} size={28} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-[12px] font-medium leading-tight">
                {session.user.full_name}
              </p>
              <p className="truncate text-[11px] leading-tight text-[var(--ink-muted)]">
                {session.user.email}
              </p>
            </div>
            <button
              type="button"
              onClick={signOut}
              aria-label="Sign out"
              title="Sign out"
              className="grid h-7 w-7 shrink-0 place-items-center rounded-[var(--radius-md)] text-[var(--ink-muted)] transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)] hover:text-[var(--status-critical)]"
            >
              <LogoutIcon size={14} />
            </button>
          </div>
        </div>
      </nav>

      <main className="min-w-0 flex-1 bg-[var(--plane)]">
        {session.impersonating ? (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--status-warning)] bg-[color-mix(in_srgb,var(--status-warning)_12%,transparent)] px-4 py-2 text-[12px] sm:px-6 lg:px-8">
            <span className="inline-flex items-center gap-2">
              <EyeIcon size={14} />
              Viewing as <strong className="font-semibold">{session.user.full_name}</strong>
              <span className="text-[var(--ink-muted)]">
                signed in as {session.impersonating.email}
              </span>
            </span>
            <Link
              href="/settings"
              className="rounded-[var(--radius-pill)] border border-[var(--border-strong)] px-2.5 py-1 font-medium transition-colors duration-[var(--duration-fast)] hover:border-[var(--brand)] hover:text-[var(--brand)]"
            >
              Return to my account
            </Link>
          </div>
        ) : null}
        <div className="mx-auto w-full max-w-[1400px] px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
          {children}
        </div>
      </main>

      {live ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-4 right-4 z-50 animate-[fadeIn_.2s_ease-out]"
        >
          <div className="flex items-center gap-2 rounded-[var(--radius-pill)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3.5 py-2 shadow-[var(--shadow-3)]">
            <BellIcon size={14} />
            <Badge tone={live.tone}>{live.text}</Badge>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  breadcrumb,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  breadcrumb?: React.ReactNode;
}) {
  return (
    <header className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        {breadcrumb}
        <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{title}</h1>
        {description ? (
          <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-[var(--ink-secondary)]">
            {description}
          </p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}
