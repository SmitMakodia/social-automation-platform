# Social Automation Platform

Schedule, publish, moderate and measure social content across nine platforms from one workspace.

**Facebook Pages · Instagram · Threads · LinkedIn · X · YouTube · TikTok · Pinterest · Reddit**

Python 3.12 · FastAPI · SQLAlchemy 2 async · Celery · PostgreSQL 16 · Redis · Next.js 15 · TypeScript · Tailwind v4

---

![Overview dashboard](docs/screenshots/02-overview-light.png)

---

## The problem this solves

Publishing the same idea to nine platforms is not one job repeated nine times. Each platform has a
different character limit, a different media contract, a different publishing flow, a different
messaging-compliance rule and a different cost model. X counts every link as 23 characters and
charges per post. Instagram will not accept an upload at all, it fetches the media itself from a
public URL, and its daily publishing cap has to be read from the platform rather than assumed.
Threads allows one hashtag. YouTube refuses an upload that does not declare whether it is made for
kids. Reddit needs a subreddit and a title.

Most tools in this category are four API wrappers and a table. The parts that usually break are the
parts that are built structurally here.

## What makes it different

**Publishing cannot double-post.** The scheduler claims due work with `FOR UPDATE SKIP LOCKED`,
every target carries a unique idempotency key, and replaying an already-published target is a no-op
rather than a second post. A worker that dies mid-publish has its lease reclaimed within 30 seconds.

**Quota and cost run before dispatch, not after failure.** Instagram's daily cap is read live from
`content_publishing_limit`. X is priced per action, and a post containing a link costs about
thirteen times a plain one, so a post that would exceed the monthly budget is deferred with a
visible reason instead of attempted and failed.

**Platform rules are data, not branches.** One capability manifest per platform drives the composer,
the preflight validator, the scheduler and the automation engine. Four consumers, one source of
truth. Adding a platform is a manifest plus an adapter.

**Automated replies obey the messaging window.** Outside the 24 hour window, where the platform
requires a human, an automated send becomes a draft assigned to a person, with the reason recorded
on the message. That rule lives in the engine, not in a policy document.

**Metrics are append-only**, so the dashboard can show how a single post's reach accumulated in the
hours after it published, not just where it ended up.

**Timezones are explicit, never inherited from the machine.** Every instant is stored in UTC and
rendered in the workspace timezone, chosen from the full IANA database. A `datetime-local` input is
converted through the workspace zone rather than the browser's, so scheduling from a laptop in
another country still books the intended local time. A CI check fails the build if that regresses.

**It runs with zero credentials.** Every platform falls back to a deterministic simulated adapter
that implements the same protocol and enforces the same manifest, so the product is fully
demonstrable and testable while platform app reviews are pending.

---

## Validation happens before anything is queued

![Composer with per-platform limits](docs/screenshots/10-composer-limits.png)

One master message, per-platform variants, and a live counter for every destination measured against
that platform's real limit. Here the same 310 characters are comfortable on Instagram and LinkedIn
and over the line on X, and the readiness panel names exactly what each destination still needs.

## Every publish attempt is on the record

![Publish attempt log](docs/screenshots/09-post-attempt-log.png)

A post is not all-or-nothing. Each platform target succeeds or fails independently, and every
attempt is written to an append-only log with the step it reached, the classified error, the HTTP
status the platform returned, the latency and the timestamp. Errors are classified into a taxonomy
the retry engine understands, so a rate limit reschedules without burning an attempt while a
validation failure is terminal by design.

## Automations are dry-runnable and guard-railed

![Automation dry run](docs/screenshots/15-automation-dry-run.png)

A dry run walks the whole graph against a sample message and records what each node decided, having
sent nothing. Here the keyword matched, the messaging window was closed, and the flow correctly
routed to a person instead of sending. The palette only offers actions the selected platforms
support, and a per-contact cooldown and daily cap run before every send.

## The compliance rule is enforced, not documented

![Closed messaging window](docs/screenshots/12b-inbox-closed-window.png)

When the 24 hour window closes on a platform that requires a human, the automated reply is not
delivered. It is held as a draft for a person, with the platform rule that stopped it recorded on
the message itself. A human can still reply, because a human is exactly what the rule asks for.

## Analytics are aggregation, not a model

![Analytics](docs/screenshots/04-analytics-full.png)

Best-time recommendations are ranked by a Wilson lower bound, so one lucky post cannot become a
recommendation, and slots without enough samples are dimmed rather than guessed at. Dashboards read
pre-aggregated daily rollups; raw snapshots stay append-only underneath.

---

## Running it

Nothing is required to boot. The app runs with `ENABLE_MOCK_PLATFORMS=true` and `AI_PROVIDER=none`.

```bash
cp .env.example .env
docker compose up --build
docker compose exec backend python -m app.db.seed
```

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| Backend | http://localhost:8000 |
| API reference | http://localhost:8000/docs |
| Readiness | http://localhost:8000/health/ready |

The seed creates a workspace with nine connected simulated accounts, 130 posts across a 90 day
window, roughly 1,600 metric snapshots, 445 publish attempts, 59 conversations, three automations
with run history, and five users covering every role.

The login page lists all five demo accounts. `owner@acmecoffee.co` with `correct-horse-9-battery`
gets you everything; `admin@`, `editor@`, `approver@` and `viewer@` on the same domain and password
are the quickest way to see the permission gates working.

### Without Docker

Postgres and Redis still need to be running: `docker compose up postgres redis`.

```bash
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe -m app.db.seed
.venv/Scripts/python.exe -m uvicorn app.main:app --reload
```

```bash
cd frontend
npm install
npm run dev
```

Workers, for scheduled publishing and metric collection:

```bash
cd backend
.venv/Scripts/python.exe -m celery -A app.workers.celery_app worker --loglevel=info -Q publish,metrics,inbox,ai,media,default
.venv/Scripts/python.exe -m celery -A app.workers.celery_app beat --loglevel=info
```

---

## Architecture

```
                      Next.js 15 App Router  (:3000)
                      server components + TanStack Query
                                  |
                     /api/proxy/*  same-origin route handler
                     attaches the httpOnly session cookie
                                  |
                      FastAPI  (:8000)   /api/v1
     ______________________________|______________________________
    |               |              |              |               |
  posts &        capability      unified        automation      analytics
  scheduling     manifests       inbox          engine          rollups
    |               |              |              |               |
    |__________ platform adapter layer __________ |               |
                    |          |                                  |
            9 live adapters   mock adapter (deterministic)         |
                    |                                             |
    ________________|_____________________________________________|
   |                          |                    |
PostgreSQL 16            Redis 7             Celery worker + beat
38 tables, UUIDv7     cache, pub/sub        claim_due every 30s
append-only metrics   SSE fan-out           metrics, inbox, tokens
```

The browser never talks to FastAPI directly and never holds a platform token. Next.js route
handlers proxy every call at `/api/proxy/*`, attaching the httpOnly session cookie server-side.
OAuth tokens are encrypted at rest with AES-GCM, bound to their account row by AAD.

### The publishing pipeline

```
beat (every 30s)          worker                       platform
   claim_due_targets  ->  publish_one  ->  preflight -> quota guard -> adapter.publish
        |                     |                              |
   SKIP LOCKED          attempt log                    defer or retry
```

A target moves `scheduled -> publishing -> published`. Anything else lands in `failed` or returns to
`scheduled` with a `next_attempt_at`. `reclaim_stalled` returns anything held past the lease timeout,
so a dead worker self-heals within 30 seconds.

### Layout

```
backend/    FastAPI, SQLAlchemy async, Celery, 9 platform adapters, capability manifests
frontend/   Next.js App Router, TypeScript, Tailwind v4, hand-authored SVG icons
docs/       Runbook, adapter notes, platform approval checklist, pending work
```

---

## Verifying a change

```bash
cd backend  && .venv/Scripts/python.exe -m pytest -q && .venv/Scripts/python.exe -m ruff check app tests
cd frontend && npm run verify
```

`npm run verify` runs the palette check, the timezone conversion check, the typecheck and the
production build. Do not run it while `next dev` is up: the build overwrites `.next` underneath the
dev server.

Standalone self-checks, no database needed:

```bash
cd backend
for m in app.core.encryption app.core.security app.core.rbac app.db.ids app.db.pagination \
         app.services.metrics app.services.quota app.services.ai app.services.automation \
         app.services.inbox app.services.google app.core.timezones app.platforms.mock.adapter; do
  .venv/Scripts/python.exe -m $m
done
```

CI runs all of this plus a migration round-trip and a schema drift check
(`.github/workflows/ci.yml`).

### Last recorded run

| Gate | Result |
|---|---|
| Backend tests | 263 passed |
| Module self-checks | 13 of 13 passed |
| Ruff lint | Clean |
| Alembic round-trip | upgrade, downgrade, upgrade clean |
| Schema drift | None detected |
| Frontend typecheck | Clean |
| Palette validation | 8 series colours validated in both modes |
| Timezone conversion | 9 conversions, DST transitions, 8 round trips |

| Suite | Covers |
|---|---|
| `test_foundation.py` | Health, request ids, security headers, error envelope shape |
| `test_auth.py` | Register, login, lockout, session theft, workspace scoping, impersonation |
| `test_capabilities.py` | All 9 manifests, X link maths, Instagram public-URL rule, carousel bounds |
| `test_adapter_contract.py` | Every adapter against one contract, backoff, retry classification |
| `test_live_adapters.py` | Live adapters against the same protocol, PKCE, scope coverage, secret redaction |
| `test_accounts.py` | OAuth round trip, single-use state, disconnect preserves history, RBAC gate |
| `test_publishing.py` | 9-platform publish, exclusive claim, idempotent replay, budget deferral, stale lease |
| `test_automation_and_ai.py` | Capability-aware flow validation, dry run, closed-window draft, AI degradation |
| `test_hardening.py` | N+1 ceilings, query growth, secret leakage, pagination integrity, CSV import |
| `test_timezones.py` | Full IANA catalogue, half-hour and 45-minute offsets, DST, instant-not-wall-clock |
| `test_config.py` | LinkedIn version age arithmetic, malformed values, sunset guard |

---

## Access control

Five roles, 27 permissions, enforced on the server and reflected in the interface.

| Role | Holds |
|---|---|
| viewer | read across posts, media, accounts, inbox, automations, analytics, settings, members |
| approver | viewer, plus approve a post and reply in the inbox |
| editor | viewer, plus write, delete, submit, manage media, reply, use AI |
| admin | editor and approver combined, plus publish, manage accounts, automations, settings, members, audit |
| owner | everything, including deleting the workspace |

The separations are deliberate and asserted in `app/core/rbac.py`, which is runnable on its own: an
editor cannot approve their own work, an approver cannot write, and an admin can neither delete the
workspace nor promote anyone to owner.

---

## Configuration

Every variable lives in `.env.example`. Two keys must be replaced before any real deployment:

- `APP_SECRET_KEY` — session signing and media URL signing. `openssl rand -hex 32`
- `APP_ENCRYPTION_KEY` — AES-GCM key encrypting every stored OAuth token. `openssl rand -base64 32`

Rotating `APP_ENCRYPTION_KEY` invalidates every stored token and forces all accounts to reconnect.
See [docs/runbook.md](docs/runbook.md).

The Setup page shows, per platform, exactly which environment variables are set, the redirect URI to
paste into that platform's developer console, and the rules that will bite at publish time. It shows
variable names and a set or not-set marker; it never renders a stored value.

AI is optional and off by default. It supports Gemini and OpenRouter, tries the configured provider
first and falls through to the other on a transport error or a 4xx or 5xx, and records which
provider actually served each call. Generation is always behind an explicit button; the only
automatic path is an `ai_reply` node inside an automation someone deliberately enabled. Every
response is stripped of emoji before it reaches the interface.

---

## Status

Local and fully functional against the simulated adapter layer. The nine live adapters are
implemented against the same protocol and reviewed against each vendor's documentation, with 68
tests covering conformance, authorize URLs, scope coverage, error classification and refusal paths.
**None of them has run against a live API**, because that needs credentials that depend on platform
approvals: Meta App Review and Business Verification, LinkedIn Community Management access, the
TikTok Content Posting audit, Pinterest standard access, X developer billing and a Google Cloud
project. Those are multi-week and none of them are engineering work. See
[docs/app-review.md](docs/app-review.md) and [docs/pending.md](docs/pending.md).

Two switches guard going live: a platform falls back to the mock when it has no credentials, and
again whenever `ENABLE_MOCK_PLATFORMS=true` outside production. Adding a client id and secret alone
does not start posting for real.

---

## Conventions

- No comments in source files. No emoji anywhere, including AI-generated content, which is stripped
  by an output validator.
- Icons are hand-authored SVG in `frontend/components/icons/`. No icon fonts.
- Colours are referenced by role through CSS custom properties in `frontend/styles/tokens.css`.
  Chart series colours were validated as a set for colourblind separation in both themes;
  `npm run check:palette` fails CI if one is changed without re-validating.
- Database identifiers are UUIDv7, so they sort by creation time and keep index locality.
- Every list endpoint uses keyset pagination. No `OFFSET`.
- Never read a lazily-loaded relationship in async code. Use `selectinload`, or seed the collection
  with `set_committed_value` on a freshly created row.
- Never build a UTC instant with `new Date(localString)`. Use `wallClockToUtc` from
  `lib/timezone.ts`, which goes through the workspace zone.
