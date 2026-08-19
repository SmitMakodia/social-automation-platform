# Runbook

Operational reference for the Social Automation Platform.

---

## Daily health

| Check | Where | Healthy looks like |
|---|---|---|
| Service up | `GET /health/ready` | `{"status": "ready"}` with database and redis both `ok` |
| Scheduler alive | Overview page, "Next out the door" | Items disappear from the queue at their scheduled minute |
| Publish success | Analytics, Publish reliability | Above 95 percent |
| Account tokens | Accounts page | Every card reads Valid or Long lived |
| Spend | Overview, Spend this period | Under budget for X |

---

## The publishing pipeline

```
beat (every 30s)          worker                       platform
   claim_due_targets  ->  publish_one  ->  preflight -> quota guard -> adapter.publish
        |                     |                              |
   SKIP LOCKED          attempt log                    defer or retry
```

A target moves `scheduled -> publishing -> published`. Anything else lands in `failed`
or returns to `scheduled` with a `next_attempt_at`.

### Nothing is publishing

1. Is beat running? `docker compose logs beat --tail 50` should show `claim_due` every 30 seconds.
2. Is the worker consuming? `docker compose logs worker --tail 50`.
3. Are targets actually due? A target only claims when `status='scheduled'`,
   `scheduled_at <= now()` and `next_attempt_at` is null or past.
4. Check `defer_reason` on the target. A quota or budget guard parks a target on purpose and
   the Post detail page shows the reason and the retry time.

### Everything is stuck in `publishing`

A worker died mid-publish. `reclaim_stalled` returns anything held past
`SCHEDULER_LEASE_TIMEOUT_SECONDS` (default 900) to `scheduled`. It runs on every scheduler tick,
so this self-heals within 30 seconds of the lease expiring. If it does not, beat is not running.

### A post published twice

This should be impossible. Every target carries a unique `idempotency_key`, `publish_target`
returns `already_published` when `external_post_id` is set, and `(social_account_id,
external_post_id)` is unique in the database. If you see a duplicate, capture the two
`external_post_id` values and the attempt log before doing anything else.

---

## Common failures

| Symptom | Cause | Fix |
|---|---|---|
| `auth_expired` on a target | Refresh token rejected | Reconnect the account. After three failed refreshes the account flips to `needs_reconnect` automatically |
| `rate_limited` | Platform pushed back | Nothing to do. The target reschedules to the `Retry-After` instant and no attempt is burned |
| `quota_exhausted` | Daily platform cap | The target parks until the window rolls. Instagram's live cap is read from `content_publishing_limit`, never assumed |
| Deferred with a budget reason | X monthly budget would be exceeded | Raise `X_MONTHLY_BUDGET_USD` or wait for the billing period |
| `validation_failed` | The post breaks a platform rule | Terminal by design. Fix the post and retry the target |
| `media_needs_public_url` | Instagram or Threads with an unhosted asset | Press "Refresh URL" on the asset. Meta fetches media itself and cannot read a private path |
| Media stuck processing | Container still encoding | Polling continues to the manifest timeout, then the target retries |

---

## Rotating the encryption key

`APP_ENCRYPTION_KEY` encrypts every stored OAuth token with AES-GCM, bound to the account row
by AAD. Rotating it makes every stored token undecryptable.

1. Announce the outage. Every account will need reconnecting.
2. Set the new key and restart the backend and workers together.
3. Every account flips to `needs_reconnect` on its next use.
4. Reconnect each account from the connection center.

There is no re-encryption path yet. Adding one means decrypting with the old key and
re-encrypting with the new one inside a single migration, holding both keys in the environment.

---

## Backup and restore

```bash
docker compose exec -T postgres pg_dump -U social social_automation | gzip > backup.sql.gz
gunzip -c backup.sql.gz | docker compose exec -T postgres psql -U social social_automation
```

`var/media` holds the uploaded files and is not in the database. Back it up alongside the dump
or the media library will point at files that no longer exist.

---

## Scaling notes

- The claimer takes `SCHEDULER_CLAIM_BATCH_SIZE` rows per tick. More workers is safe:
  `FOR UPDATE SKIP LOCKED` means they never collide.
- Metric polling is the heaviest recurring job. It respects a per-post collection schedule
  (1, 3, 6, 12, 24, 48, 72, 168, 336, 720 hours after publish) rather than polling everything.
- `metric_snapshots` and `publish_attempts` are append-only with the partition key already in the
  primary key. Monthly range partitioning is a migration, not a rewrite.
- Dashboards read `metric_rollups_daily`, never raw snapshots.

---

## What runs on a schedule

| Task | Interval | Queue |
|---|---|---|
| `publish.claim_due` | 30s | publish |
| `schedules.tick` | 60s | default |
| `inbox.sync` | 5m | inbox |
| `sheets.sync_all` | 15m | default |
| `metrics.collect` | 30m | metrics |
| `maintenance.refresh_tokens` | 30m | default |
| `metrics.rollup` | 60m | metrics |
| `maintenance.prune_sessions` | 24h | default |

---

## Turning AI on

The platform is fully functional without it. Comment classification falls back to a keyword
heuristic and every AI button hides itself.

1. Set `AI_PROVIDER=gemini` and `GEMINI_API_KEY` in `.env`.
2. Restart the backend.
3. Confirm on Setup that the AI card reports On.

Generation is always behind an explicit button. The only automatic path is an `ai_reply` node
inside an automation someone deliberately enabled. Every response is stripped of emoji before
it reaches the UI.

---

## Killing an automation

The kill switch on the automations list sets `halted_at` and disables the automation. Runs after
that are recorded with status `skipped` and the halt reason, so you can see what would have
happened. There is no way to send from a halted automation.

To stop everything at once, set every automation to halted, or stop the `inbox` queue worker.
