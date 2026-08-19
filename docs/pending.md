# Pending work

Tracked so testing has a checklist. Updated 2026-08-12.

Legend: `BLOCKED` waiting on something outside our control · `TODO` ready to build · `PARTIAL` backend done, UI missing

---

## Blocked on client action, not on engineering

| # | Item | What is done | What is blocked |
|---|---|---|---|
| 1 | **Phase 8, the nine live adapters** | **Written and reviewed against the docs**, see `docs/adapters.md`. All nine satisfy the same Protocol as the mock, share one HTTP layer with error mapping and secret redaction, and enforce their guard rails before any request is sent. 68 tests cover conformance, authorize URLs, scope coverage, error classification and refusal paths without touching the network | Nothing has run against a live API because there are no credentials. Meta App Review plus Business Verification, LinkedIn Community Management, the TikTok audit and Pinterest standard access are all multi-week and none are engineering work |
| 2 | Google Drive and Sheets live use | OAuth flow, Drive browse and import, sheet binding, column inference, CSV path, sync worker, all endpoints | Needs a Google Cloud project and OAuth consent screen. Runs against nothing until `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set |
| 3 | Webhook ingest from the platforms | `webhook_events` table with signature and dedupe columns, idempotent design | Meta and TikTok will only deliver to a public HTTPS callback with a verified app. Needs a tunnel or a deployed host to exercise |
| 4 | Email delivery | Notification records are written | `SMTP_*` is unset, so nothing is sent. Invitations currently return the accept token in the API response instead of emailing it |

---

## Ready to build

Items 5 to 14 shipped on 2026-08-12 and were removed from this list. What they became:
Setup now masks every secret behind an eye toggle and carries the impersonation switcher, the shell
shows a persistent viewing-as banner, `/sources` drives Drive, Sheets and CSV, the calendar has a day
drawer and a month and year jump, the composer uses a themed picker with icon-only destinations and
restores unsaved drafts, automations open with a guide and expose run history, and posts, media,
inbox, audit and automation runs all page through the backend cursor.

| # | Item | Notes |
|---|---|---|
| 15 | Bulk actions | Approve, reschedule and cancel across a selection |
| 16 | Notifications UI | Rows are written and seeded. Nothing surfaces them beyond the live toast |
| 17 | Queue slots UI | Seeded and modelled. No page to edit posting slots |
| 18 | Campaign management | Campaigns are seeded and filterable but cannot be created or edited in the UI |
| 19 | Per-user timezone | The column exists. Only the workspace timezone is honoured today |
| 20 | Media page Drive picker | `/sources` imports from Drive into the library. The media page itself still has upload and URL import only, so importing means a hop to Sources |

---

## Phase 8 build, 2026-08-12

The nine live adapters now exist. Full detail in `docs/adapters.md`. Three bugs that only a live
adapter could expose were found and fixed while building:

| Bug | Why it mattered |
|---|---|
| The publisher passed the **database row uuid** as `publish_target_id` | Adapters use that value as the platform's own id, so Facebook would have posted to `/{uuid}/feed` and every targeted publish would have failed with a 400. Mocks ignore the field, so it was invisible until now. A regression test pins it |
| `redact()` masked Meta's numeric error `code` | `classify_meta` reads that code to tell an expired token from a validation error. Redacted, every dead Meta token would have looked like a bad request and the account would never have been flagged for reconnect |
| `FACEBOOK_GRAPH_VERSION` and `TIKTOK_CLIENT_AUDITED` were configured but never read | The Graph version was hardcoded, and an unaudited TikTok client would have attempted a public direct post that TikTok refuses |

Two switches guard going live: a platform falls back to the mock when it has no credentials, and
again whenever `ENABLE_MOCK_PLATFORMS=true` outside production. Adding a client id and secret alone
does not start posting for real.

---

## Platform integration verification, 2026-08-12

The nine live adapters do not exist yet, so this round verified the layer that will drive them: the
capability manifests, the credential scaffolding and the registry fallback. Findings:

| Platform | Checked against docs | Result |
|---|---|---|
| LinkedIn | Version header format, support window, sunset behaviour | Header is config, not a literal, which is right. Default was `202606`. Marketing versions are supported about twelve months and a sunset version returns **426 Upgrade Required**, so the default is now `202607` and startup logs a warning at nine months and again past twelve |
| Instagram | Container flow, `status_code` values, publish cap | Manifest matches: `container_then_publish`, terminal `FINISHED`/`ERROR`/`EXPIRED`, `requires_public_url`. The cap is queried live from `content_publishing_limit`; the `25` fallback is deliberately below the reported 100 because under-publishing is the safe failure |
| TikTok | `creator_info`, privacy options, audit rule | Matches: unaudited clients are `SELF_ONLY`, only the returned privacy levels may be offered, draft mode is the unaudited fallback |
| YouTube | `videos.insert` quota units | `100` units per upload is current. Since June 2026 uploads bill to a dedicated bucket of about 100 calls rather than the shared 10000 pool, which lands on the same ceiling. Note added |
| Reddit | Rate limit and User-Agent rule | 600 requests per 600 seconds is the documented 60 per minute. `REDDIT_USER_AGENT` is configurable and surfaced in Setup |
| X | Character maths and pay-per-use | 280 characters with a URL fixed at 23 is right, and the cost model drives a real pre-dispatch budget guard |

The registry maps all nine platforms to live adapter modules that are not in the build. It raises a
clean `NotConfiguredError` rather than crashing, and `ENABLE_MOCK_PLATFORMS` keeps mocks in use
outside production even once keys are present. So adding credentials will not break the running app,
but publishing against a real platform needs Phase 8 built first.

---

## Known operational limits

| Item | Detail |
|---|---|
| Gemini free tier | 20 requests per minute. Sustained use needs billing enabled, or switch `GEMINI_MODEL` to `gemini-flash-lite-latest` |
| Gemini latency | 30 to 40 seconds per call on `gemini-flash-latest` because the model spends most of its budget on internal reasoning. The ledger write no longer shares a connection with the call |
| Model availability | `gemini-2.5-flash` is retired for new keys. `GEMINI_MODEL` now defaults to `gemini-flash-latest` |
| Encryption key rotation | No re-encryption path. Rotating `APP_ENCRYPTION_KEY` forces every account to reconnect |
| Media storage | Filesystem only. S3 is a config slot, not an implementation |

---

## Testing checklist

Seed first: `docker compose exec backend python -m app.db.seed`. It resets and refills the demo
workspace, including the daily rollups the analytics pages read.

| Area | What to check |
|---|---|
| Overview | Six KPI tiles with deltas, reach chart, platform bars, reliability meter, spend, upcoming queue, account health |
| Analytics | Time series, platform comparison, best-time heatmap with confident slots, top posts, reliability with error classes, audience growth, conversation split, per account table |
| Posts | Filters, statuses including failed and partially failed, drill into a post, per-target attempt log with real API responses |
| Calendar | Month grid, drag a scheduled item, upcoming list, times in the workspace timezone |
| Inbox | Conversations across platforms, window countdown, closed-window drafts, moderation buttons matching platform capability, AI draft |
| Automations | Three seeded flows, builder canvas, dry run with a node trace, kill switch |
| Media | Thirteen assets with real image thumbnails, per-platform fitness |
| Accounts | Nine platforms, token state, quota, scopes, platform rules |
| Setup | Timezone picker over all 598 zones, workspace autosave, platform credential status, team list |
| AI | Caption, rewrite, hashtags, alt text, classify, inbox draft |
