"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { BarChartIcon, CheckIcon, ShieldIcon, UsersIcon } from "@/components/icons";
import { CopyField } from "@/components/ui/copy-field";
import { ThemeToggle } from "@/components/theme/theme-toggle";
import { Alert, Button, Card, Field, Input, SegmentedControl } from "@/components/ui";
import { apiFetch, ApiClientError } from "@/lib/api-client";

const DEMO_PASSWORD = "correct-horse-9-battery";

const DEMO_ACCOUNTS = [
  { role: "Owner", email: "owner@acmecoffee.co", note: "Everything, including deleting the workspace" },
  { role: "Admin", email: "admin@acmecoffee.co", note: "Manages accounts, automations and members" },
  { role: "Editor", email: "editor@acmecoffee.co", note: "Writes and edits, cannot approve" },
  { role: "Approver", email: "approver@acmecoffee.co", note: "Approves posts, cannot write them" },
  { role: "Viewer", email: "viewer@acmecoffee.co", note: "Read only" },
];

const HIGHLIGHTS = [
  "Nine platforms behind one publishing pipeline",
  "Quota and cost guards run before every publish",
  "Automated replies respect each platform's messaging window",
];

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    email: "",
    password: "",
    full_name: "",
    workspace_name: "",
  });
  const [demoEmail, setDemoEmail] = useState(DEMO_ACCOUNTS[0]!.email);
  const [filled, setFilled] = useState(false);

  function update(key: keyof typeof form, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      if (mode === "login") {
        await apiFetch("/auth/login", {
          method: "POST",
          body: { email: form.email, password: form.password },
        });
      } else {
        await apiFetch("/auth/register", {
          method: "POST",
          body: {
            email: form.email,
            password: form.password,
            full_name: form.full_name,
            workspace_name: form.workspace_name,
          },
        });
      }
      router.replace(params.get("next") || "/");
      router.refresh();
    } catch (exception) {
      setError(
        exception instanceof ApiClientError
          ? exception.message
          : "Something went wrong, try again",
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="grid min-h-dvh lg:grid-cols-[1fr_460px]">
      <section className="hidden flex-col justify-between bg-[var(--surface-1)] p-10 lg:flex">
        <div className="flex items-center gap-2.5">
          <span className="grid h-9 w-9 place-items-center rounded-[var(--radius-md)] bg-[var(--brand)] text-[var(--brand-contrast)]">
            <BarChartIcon size={18} />
          </span>
          <span className="text-sm font-semibold">
            {process.env.NEXT_PUBLIC_APP_NAME ?? "Social Automation Platform"}
          </span>
        </div>

        <div className="max-w-md">
          <h2 className="text-2xl font-semibold leading-tight tracking-tight">
            One pipeline for every platform, with the guard rails already built in.
          </h2>
          <ul className="mt-6 space-y-3">
            {HIGHLIGHTS.map((item) => (
              <li key={item} className="flex items-start gap-2.5 text-[13px] text-[var(--ink-secondary)]">
                <span className="mt-0.5 text-[var(--brand)]">
                  <ShieldIcon size={15} />
                </span>
                {item}
              </li>
            ))}
          </ul>
        </div>

        <p className="text-xs text-[var(--ink-muted)]">
          Facebook · Instagram · Threads · LinkedIn · X · YouTube · TikTok · Pinterest · Reddit
        </p>
      </section>

      <section className="flex flex-col justify-center px-5 py-10 sm:px-10">
        <div className="mx-auto w-full max-w-sm">
          <div className="mb-6 flex items-center justify-between">
            <SegmentedControl
              value={mode}
              onChange={(next) => {
                setMode(next);
                setError(null);
              }}
              options={[
                { value: "login", label: "Sign in" },
                { value: "register", label: "Create workspace" },
              ]}
            />
            <ThemeToggle />
          </div>

          <h1 className="text-xl font-semibold tracking-tight">
            {mode === "login" ? "Welcome back" : "Set up your workspace"}
          </h1>
          <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">
            {mode === "login"
              ? "Sign in to reach the publishing queue and inbox."
              : "You become the owner and can invite your team afterwards."}
          </p>

          <Card className="mt-5 p-5">
            <form onSubmit={submit} className="space-y-4">
              {mode === "register" ? (
                <>
                  <Field label="Your name" htmlFor="full_name">
                    <Input
                      id="full_name"
                      required
                      autoComplete="name"
                      value={form.full_name}
                      onChange={(event) => update("full_name", event.target.value)}
                    />
                  </Field>
                  <Field label="Workspace name" htmlFor="workspace_name">
                    <Input
                      id="workspace_name"
                      required
                      value={form.workspace_name}
                      onChange={(event) => update("workspace_name", event.target.value)}
                    />
                  </Field>
                </>
              ) : null}

              <Field label="Email" htmlFor="email">
                <Input
                  id="email"
                  type="email"
                  required
                  autoComplete="email"
                  value={form.email}
                  onChange={(event) => update("email", event.target.value)}
                />
              </Field>

              <Field
                label="Password"
                htmlFor="password"
                hint={
                  mode === "register"
                    ? "At least 10 characters, mixing letters with numbers or symbols."
                    : undefined
                }
              >
                <Input
                  id="password"
                  type="password"
                  required
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  value={form.password}
                  onChange={(event) => update("password", event.target.value)}
                />
              </Field>

              {error ? (
                <Alert tone="critical" title={error} icon={<ShieldIcon size={15} />} />
              ) : null}

              <Button type="submit" variant="primary" size="lg" loading={pending} className="w-full justify-center">
                {mode === "login" ? "Sign in" : "Create workspace"}
              </Button>
            </form>
          </Card>

          {mode === "login" ? (
            <div className="mt-5 rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-1)] p-3.5">
              <div className="mb-2.5 flex items-center justify-between gap-2">
                <p className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[var(--ink-secondary)]">
                  <UsersIcon size={13} />
                  Seeded demo accounts
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setForm((current) => ({
                      ...current,
                      email: demoEmail,
                      password: DEMO_PASSWORD,
                    }));
                    setFilled(true);
                    window.setTimeout(() => setFilled(false), 1800);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-[var(--radius-pill)] bg-[var(--brand)] px-2.5 py-1 text-[11px] font-medium text-[var(--brand-contrast)] transition-colors hover:bg-[var(--brand-hover)]"
                >
                  {filled ? <CheckIcon size={12} /> : null}
                  {filled ? "Filled in" : "Fill the form"}
                </button>
              </div>

              <div className="mb-2.5 flex flex-wrap gap-1">
                {DEMO_ACCOUNTS.map((account) => {
                  const active = account.email === demoEmail;
                  return (
                    <button
                      key={account.email}
                      type="button"
                      title={account.note}
                      onClick={() => setDemoEmail(account.email)}
                      className={
                        active
                          ? "rounded-[var(--radius-pill)] bg-[var(--brand-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--brand-ink)]"
                          : "rounded-[var(--radius-pill)] px-2 py-0.5 text-[11px] text-[var(--ink-muted)] transition-colors hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]"
                      }
                    >
                      {account.role}
                    </button>
                  );
                })}
              </div>

              <div className="space-y-1.5">
                <CopyField label="Email" value={demoEmail} />
                <CopyField label="Password" value={DEMO_PASSWORD} />
              </div>

              <p className="mt-2.5 text-[10px] leading-relaxed text-[var(--ink-muted)]">
                {DEMO_ACCOUNTS.find((account) => account.email === demoEmail)?.note}. Click a field
                to copy it, or press Fill the form.
              </p>
            </div>
          ) : null}
        </div>
      </section>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}
