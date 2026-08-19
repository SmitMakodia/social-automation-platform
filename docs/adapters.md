# Live platform adapters

Phase 8. All nine adapters are implemented against the same `PlatformAdapter` Protocol the mock
implements, so the scheduler, inbox, metrics poller and automation engine call them without knowing
which one they have.

**Nothing here has been executed against a real API.** There are no credentials yet. What is
verified is everything that can be verified without them: protocol conformance, authorize URL
construction, scope coverage, error classification, refusal paths, and the guard rails that must
fire before a request is ever sent. Treat the request bodies as reviewed-against-docs, not as
tested. The first live connection per platform should be done one at a time, watching
`publish_attempts` for the recorded request and response.

---

## Layout

| File | Responsibility |
|---|---|
| `app/platforms/base.py` | Protocol, dataclasses, `PlatformError`, retry taxonomy, backoff |
| `app/platforms/http.py` | One HTTP path for every platform: retries, error mapping, `Retry-After`, secret redaction, binary upload and download |
| `app/platforms/live_base.py` | `LiveAdapter`: OAuth2 authorize, code exchange, refresh, health, and the guard helpers every adapter reuses |
| `app/platforms/meta_base.py` | Shared Graph API behaviour for Facebook, Instagram and Threads: error subcodes, container polling, insights parsing |
| `app/platforms/<platform>/adapter.py` | The nine implementations |
| `app/platforms/mock/adapter.py` | The deterministic sandbox, unchanged |

`registry.adapter_for(platform)` returns the mock whenever the platform has no credentials, and
also whenever `ENABLE_MOCK_PLATFORMS=true` outside production. **Setting a client id and secret is
therefore not enough to go live** — that flag is the second switch, which is deliberate so a
half-configured platform cannot post for real by accident.

---

## What every adapter guarantees

These are enforced in `LiveAdapter` rather than repeated per platform, so a new adapter cannot
forget them:

- **Credentials are checked before any network call.** A missing client id raises
  `PERMISSION_DENIED / not_configured` rather than sending a request that will fail.
- **PKCE is mandatory where the platform requires it.** X and TikTok raise
  `pkce_required` if no code challenge is supplied. `services/accounts.py` already generates the
  verifier and challenge pair and stores the verifier against the state nonce.
- **Scopes come from the capability manifest**, so the consent screen and the preflight validator
  can never disagree about what the app asked for.
- **A token with no refresh token degrades the account** instead of retrying forever.
- **`validate()` reports missing scopes** rather than a bare pass or fail, so the accounts page can
  say which permission is absent.
- **Media rules are enforced locally first**: `require_media`, `require_public_urls`,
  `require_option` and `require_target` all raise terminal `VALIDATION_FAILED` errors before a
  request is sent, so a bad post never burns a rate limit slot or, on X, real money.

## Error mapping

`http.py` maps transport and status to the same `ErrorClass` taxonomy the retry engine already
understands:

| Condition | Class | Behaviour |
|---|---|---|
| 401 | `AUTH_EXPIRED` | account marked for reconnect, no retry |
| 403 | `PERMISSION_DENIED` | terminal, usually a missing scope or an unapproved app |
| 429 | `RATE_LIMITED` | deferred to `Retry-After`, attempt not burned |
| 409 | `DUPLICATE_CONTENT` | terminal, reconciled against `external_post_id` |
| other 4xx | `VALIDATION_FAILED` | terminal, message surfaced on the post |
| 5xx, timeout, connection reset | `TRANSIENT` | exponential backoff with jitter |

`Retry-After`, `x-ratelimit-reset-after` and X's absolute `x-rate-limit-reset` epoch are all read,
and the delay is capped at 24 hours.

Meta returns HTTP 400 for a dead token, so `meta_base.classify_meta` refines the class using the
error code and subcode: 190 and subcodes 458 to 467 become `AUTH_EXPIRED`, codes 4/17/32/613 and
the 80000 range become `RATE_LIMITED`, 506 becomes `DUPLICATE_CONTENT`. Without this every expired
Meta token would look like a validation error and the account would never be flagged.

**Redaction.** Every logged body passes through `redact()`, which masks access tokens, refresh
tokens, client secrets and OAuth codes. It deliberately does *not* mask a numeric `code` field,
because that is Meta's error code and the classifier above reads it — a test pins this, since
redacting it silently disables error classification.

---

## Per-platform notes

### Facebook Pages
User token in, Page token derived per page via `/{page-id}?fields=access_token`; a page the user
does not administer returns no token and raises `PERMISSION_DENIED` with a message that says so.
Text posts to `/feed`, one photo to `/photos`, several photos uploaded unpublished then attached as
`attached_media[n]`, and video through `graph-video.facebook.com` with `file_url`. The Graph
version comes from `FACEBOOK_GRAPH_VERSION`, not a literal.

### Instagram
The account id is resolved by walking `/me/accounts` for a linked `instagram_business_account`; if
none is linked the error explains that the Instagram account must be attached to a Page in Business
Manager. Publishing is container then publish, with carousels creating child containers first and
polling each. **Media must be a public HTTPS URL** because Meta fetches the bytes itself, which is
why the media service re-hosts Drive imports behind a signed URL.

The daily cap is read live from `content_publishing_limit` and only falls back to the manifest's
conservative 25 when that call fails.

### Threads
Its own host, `graph.threads.net`. The code exchange is two steps: short lived token, then
`th_exchange_token` for the long lived one. Refresh uses `th_refresh_token` with the access token
itself, so there is no refresh token — the shared "no refresh token" path does not apply. Publishing
mirrors Instagram's container flow. There is no DM API, so a DM node is refused with
`dm_unsupported`.

### LinkedIn
Every request carries `LinkedIn-Version: YYYYMM` from `LINKEDIN_API_VERSION` plus
`X-Restli-Protocol-Version: 2.0.0`. Versions sunset after roughly twelve months and a sunset version
returns **426 Upgrade Required**, so the app logs a warning at nine months and again past twelve.
Targets are the member plus any organization where the member is an approved administrator.
Images and video are initialize-upload, PUT the bytes, then reference the returned URN. The post id
arrives in the `x-restli-id` response header, not the body. Messaging is not available for
automation, so a DM node is refused.

### X
OAuth2 with PKCE and Basic client auth. Media uses the v1.1 chunked INIT / APPEND / FINALIZE flow
with `processing_info` polling, and alt text is attached afterwards on a best-effort basis.
Publishing is pay per use, so `estimate_cost` prices each post and a post containing a link is
charged at the link rate — roughly thirteen times a plain post. The budget guard already runs
before dispatch.

### YouTube
Google OAuth with `access_type=offline` and `prompt=consent`, which is what actually produces a
refresh token. Upload is resumable: POST the metadata to get a `Location`, then PUT the bytes.
**`made_for_kids` is required** and its absence is a terminal validation error, because the API
rejects an upload without the declaration. `videos.insert` costs 100 units; since June 2026 it also
bills to its own daily call bucket. An unverified app has uploads forced to private regardless of
the requested privacy.

### TikTok
PKCE, and `client_key` rather than `client_id` in the token form. `creator_info` is queried before
every publish and **only the privacy levels it returns are accepted** — anything else is refused
with `privacy_level_not_allowed`. If `TIKTOK_CLIENT_AUDITED` is false, a public direct post is
refused with `audit_required` and the message points at draft mode, which works without the audit.
Video goes by `PULL_FROM_URL` when a public URL exists, otherwise chunked `FILE_UPLOAD`, then
`status/fetch` is polled until `PUBLISH_COMPLETE` or `SEND_TO_USER_INBOX`.

### Pinterest
Basic client auth. `board_id` is mandatory, so `requires_target` is enforced. Image pins post
directly with `image_url`; several images become `multiple_image_urls`. Video pins need a
registered media upload that this adapter does not perform yet and refuses explicitly rather than
sending a request that would fail.

### Reddit
Basic client auth and `duration=permanent` to get a refresh token. **A descriptive User-Agent is
mandatory** — generic agents are blocked outright — and it comes from `REDDIT_USER_AGENT`, which
should name a contact, for example `web:my-app:v1.0.0 (by /u/username)`. Submissions are `self`,
`link` or `image` depending on the payload. Reddit returns HTTP 200 with an `errors` array on
failure, so the adapter reads that array and maps `ALREADY_SUB` to `DUPLICATE_CONTENT` instead of
treating the response as a success.

---

## Known gaps

| Gap | Effect |
|---|---|
| Nothing has run against a live API | Request shapes are reviewed against docs, not confirmed by a response |
| Pinterest video pins | Refused with a clear message rather than implemented |
| TikTok conversations | Returns an empty page; comment reading is a separate scope and endpoint |
| LinkedIn organization analytics | Only attempted for organization URNs, and failures degrade to an empty sample rather than erroring |
| Facebook and Instagram page token caching | Derived per call. Fine at this volume, worth caching on the account row if publish volume grows |
| Threads and Instagram insights metric names | Meta renames these periodically; unavailable metrics degrade to an empty sample rather than failing the poll |

## Going live, one platform at a time

1. Create the app, add the redirect URI shown on the Setup page, and put the client id and secret in
   `.env`.
2. Keep `ENABLE_MOCK_PLATFORMS=true` and confirm the platform still shows as Simulated.
3. Set `ENABLE_MOCK_PLATFORMS=false` for a real run, or set `APP_ENV=production`.
4. Connect the account from the Accounts page and check the granted scopes it reports.
5. Publish one post to that platform only, then read the attempt log on the post: it records the
   redacted request, the response, the HTTP status, the normalized error class and the latency.
6. Only then enable the platform for the rest of the workspace.

`docs/app-review.md` lists what each platform requires before a real account can be touched at all.
