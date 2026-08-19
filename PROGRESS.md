# Progress Tracker

Live status of the Social Automation Platform build. Updated at the end of every phase.

Legend: `DONE` shipped and verified · `WIP` in progress · `TODO` not started · `BLOCKED` waiting on something outside our control

---

## Phase status

| # | Phase | Status | Notes |
|---|---|---|---|
| 0 | Foundation | DONE | Repo, Docker Compose, config, logging, error envelope, encryption, pagination |
| 1 | Data layer | DONE | 38 tables, Alembic round-trips clean, no drift, seed script |
| 2 | Auth and RBAC | DONE | Sessions, argon2, 5 roles, invitations, audit log |
| 3 | Platform adapter framework | DONE | Protocol, 9 manifests, error taxonomy, mock adapter, contract suite |
| 4 | OAuth and connection center | DONE | 9 OAuth flows, encrypted tokens, refresh beat task, health, quota |
| 5 | Media library | DONE | Upload, probe, checksum dedupe, signed public URLs, per-platform fitness |
| 6 | Composer and preflight | DONE | Master plus variants, manifest-driven validation, autosave with version check |
| 7 | Scheduler and publishing | DONE | SKIP LOCKED claimer, idempotency, quota guard, retry classes, attempt log, SSE |
| 8 | Live platform adapters | BLOCKED | Adapter contracts and manifests done. The nine live implementations are gated on the approvals in docs/app-review.md. Mock adapters carry the product until then |
| 9 | Approvals and calendar | DONE | Status machine, approval thread, versions, drag-to-reschedule calendar |
| 10 | Metrics and analytics | DONE | Snapshots, rollups, Wilson-bounded best-time, 11 endpoints, full dashboard |
| 11 | Unified inbox | DONE | Sync, window tracking, compliance guards, moderation, canned replies, AI draft |
| 12 | Automation engine | DONE | React Flow builder, graph interpreter, guard rails, dry-run, run traces |
| 13 | AI features | DONE | Gemini port, emoji stripper, heuristic fallback, cost ledger |
| 14 | Sheets and bulk scheduling | DONE | Drive import, sheet bindings, column inference, CSV with dry run |
| 15 | Hardening | DONE | N+1 ceilings, secret-leak tests, palette CI gate, lint clean, runbook, app-review pack |
| UI | Frontend | DONE | 13 routes, 11 pages verified rendering against the live backend |
| TZ | Timezone support | DONE | Full IANA catalogue (598 zones, tzdata 2026c), searchable picker, wall-clock conversion through the workspace zone |
| OPS | START.bat / STOP.bat | DONE | One console, four hidden services with tracked pids, Docker lifecycle, full teardown verified |

## Pending work

The full list of what is left, what is blocked and why, plus a testing checklist:
[docs/pending.md](./docs/pending.md).

## Verification

| Gate | Result |
|---|---|
| Backend tests | 189 passed |
| Module self-checks | 13 passed |
| Ruff lint | Clean |
| Alembic round-trip | upgrade, downgrade, upgrade clean |
| Schema drift | None detected |
| Frontend typecheck | Clean |
| Frontend build | 13 routes |
| Palette validation | 8 series colours in both modes, per-mode roles present, status roles mode-invariant |
| Live render | 11 pages return 200 as a logged-in user |

| Suite | Covers |
|---|---|
| `test_foundation.py` | Health, request ids, security headers, error envelope shape |
| `test_auth.py` | Register, login, lockout, session theft, workspace scoping, slug collision |
| `test_capabilities.py` | All 9 manifests, X link maths, IG public-URL rule, carousel and duration bounds |
| `test_adapter_contract.py` | Every adapter against one contract, backoff, retry classification |
| `test_accounts.py` | OAuth round trip, single-use state, disconnect preserves history, RBAC gate |
| `test_publishing.py` | 9-platform publish, exclusive claim, idempotent replay, budget deferral, retry, stale lease, optimistic concurrency |
| `test_automation_and_ai.py` | Capability-aware flow validation, dry run, closed-window draft conversion, halt, AI degradation |
| `test_hardening.py` | N+1 ceilings, query growth, secret leakage, pagination integrity, CSV import |
| `test_timezones.py` | Complete IANA catalogue, half-hour and 45-minute offsets, DST, instant-not-wall-clock storage, invalid zone rejection |

---

## External blockers

These are outside our control and should be started in parallel with the build.

| Item | Owner | Status | Impact if late |
|---|---|---|---|
| Meta App Review + Business Verification | Client | Not started | Facebook, Instagram, Threads live publishing blocked. Mock adapter covers the demo |
| LinkedIn Community Management API access | Client | Not started | Organization page posting blocked. Member posting still works with `w_member_social` |
| TikTok Content Posting API audit | Client | Not started | All TikTok posts forced to `SELF_ONLY` visibility |
| Pinterest standard access upgrade | Client | Not started | Heavy rate limiting on trial access |
| X developer account and billing | Client | Not started | Pay-per-use billing must be live before any X publish |
| Google Cloud project + OAuth consent screen | Client | Not started | Drive, Sheets and YouTube blocked |

---

## Decisions log

| Date | Decision | Reason |
|---|---|---|
| 2026-08-12 | 9 platforms in v1 | Client-facing pitch surface; adapter layer makes the marginal cost per platform small |
| 2026-08-12 | PostgreSQL 16 over SQLite | Matches the client's stated stack; JSONB, partial indexes, BRIN and window functions all load-bearing for analytics |
| 2026-08-12 | Gemini as AI provider, `AI_PROVIDER=none` default | Key added later by the user; app must be fully functional without it |
| 2026-08-12 | Multi-workspace RBAC | Makes the approval workflow real and lets one deployment serve multiple clients |
| 2026-08-12 | REST + SSE, WebSocket only for the inbox | gRPC has no browser support without a proxy and buys nothing against 200-2000ms platform latency. WebRTC has no peer and no media stream here |
| 2026-08-12 | Beat poller with `FOR UPDATE SKIP LOCKED` over per-post ETA tasks | Long-ETA Celery tasks live in worker memory and die on restart |
| 2026-08-12 | Append-only `metric_snapshots` | Enables the per-post engagement growth curve, which no competitor dashboard in this price bracket shows |
| 2026-08-12 | Mock adapter as a first-class citizen | App review is multi-week; the product must be demonstrable and testable on day one |
| 2026-08-12 | Capability manifests as data, not code branches | Four consumers (composer, preflight, scheduler, automation) read the same source of truth |
| 2026-08-12 | Chart palette validated with the dataviz checker | Both modes pass CVD separation. Nine platforms against eight validated slots forces a fixed platform-to-slot map with fold-to-Other |

---

## Bugs the tests caught

These were found by a failing check, not by review. Each one would have reached production.

| Bug | Consequence if shipped |
|---|---|
| Required boolean options used a truthiness check | `made_for_kids: false` read as missing, blocking every "not made for kids" YouTube upload |
| Disconnect cascade-deleted `post_targets` | Disconnecting an account would erase its published history and all its analytics |
| Lazy relationship reads in async code (four sites) | `MissingGreenlet` crash on post creation, account connect and media attach |
| Raw `SKIP LOCKED` update left ORM objects stale | The claimer marked rows `publishing` in SQL while in-memory objects still read `scheduled` |
| `app/core/logging.py` shadowed the stdlib | Running any module in that directory broke `asyncio` on import |
| Quota deferrals burned a retry attempt | A rate-limited post would exhaust its retries without ever being attempted |
| Seeded demo emails used `@acme.test` | The email validator rejects special-use TLDs, so no demo account could sign in |
| Composer parsed `datetime-local` in the browser zone | Scheduling from a different region than the workspace silently booked the wrong time |
| Timezone list was 10 hardcoded entries | Any workspace outside those ten could not set its own zone |
| `start ... cmd /c` nested quoting broke on the space in the project path | The three backend services never launched, only the frontend |
| STOP.bat's process matcher could kill its own shell | The cleanup killed the PowerShell running it, leaving work unfinished |
| A subquery column named `count` | Collided with the `.c` collection and produced a runtime grouping error on the analytics page |
| Two servers bound to one port during testing | A stale process served old code, making a correct fix look ineffective |

## Decisions log

| Date | Decision | Reason |
|---|---|---|
| 2026-08-12 | 9 platforms in v1 | Client-facing pitch surface; the adapter layer makes the marginal cost per platform small |
| 2026-08-12 | PostgreSQL 16 over SQLite | Matches the client's stated stack; JSONB, partial indexes, BRIN and window functions are all load-bearing for analytics |
| 2026-08-12 | Gemini as AI provider, `AI_PROVIDER=none` default | Key added later; the app must be fully functional without it |
| 2026-08-12 | Multi-workspace RBAC | Makes the approval workflow real and lets one deployment serve multiple clients |
| 2026-08-12 | REST plus SSE, WebSocket only for the inbox | gRPC has no browser support without a proxy and buys nothing against 200-2000ms platform latency. WebRTC has no peer and no media stream here |
| 2026-08-12 | Beat poller with `FOR UPDATE SKIP LOCKED` over per-post ETA tasks | Long-ETA Celery tasks live in worker memory and die on restart |
| 2026-08-12 | Append-only `metric_snapshots` | Enables the per-post engagement growth curve |
| 2026-08-12 | Mock adapter as a first-class citizen | App review is multi-week; the product must be demonstrable and testable on day one |
| 2026-08-12 | Capability manifests as data, not code branches | Four consumers read one source of truth |
| 2026-08-12 | Chart palette validated with the dataviz checker | Both modes pass colourblind separation. Nine platforms against eight validated slots forces a fixed platform-to-slot map with fold-to-Other |
| 2026-08-12 | Disconnect revokes rather than deletes | Published history and its analytics must survive an account being disconnected |
| 2026-08-12 | Container and Redis ports moved off the defaults | A pre-existing local Postgres on 5432 silently answered instead of the container |

## Notes for whoever picks this up

- Running any module inside `app/core/` puts that directory on `sys.path`. Do not name a file
  after a stdlib module there.
- `uuid-utils` was dropped. UUIDv7 is six lines of stdlib and the package needs a native build on
  Windows.
- Never read a lazily-loaded relationship in async code. Use `selectinload`, or seed the
  collection with `set_committed_value` on a freshly created row.
- Never name a subquery column `count`.
- The mock adapters are deterministic: the same idempotency key always maps to the same external
  post id, and the same post id always produces the same metrics. That is what makes the
  publishing tests meaningful.
