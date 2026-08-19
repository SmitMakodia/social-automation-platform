# Platform access checklist

Every live adapter is gated on an approval the client must obtain. None of these are engineering
work; all of them take weeks. Start them in parallel with the build.

The product is fully demonstrable before any of this lands: with no credentials configured, each
platform falls back to a simulated adapter that implements the same interface, enforces the same
capability manifest, and produces realistic metrics.

---

## Meta: Facebook, Instagram, Threads

**Needs:** Business Verification, then App Review for each permission.

| Permission | Used for |
|---|---|
| `pages_show_list` | Listing the Pages an admin can post to |
| `pages_manage_posts` | Publishing, editing and deleting Page posts |
| `pages_read_engagement` | Reading post metrics |
| `pages_manage_engagement` | Hiding, deleting and liking comments |
| `read_insights` | Page and post insights |
| `instagram_basic` | Reading the connected professional account |
| `instagram_content_publish` | Publishing to Instagram |
| `instagram_manage_comments` | Comment moderation and private replies |
| `instagram_manage_insights` | Instagram metrics |
| `instagram_manage_messages` | Direct messages |
| `threads_basic`, `threads_content_publish`, `threads_manage_replies` | Threads |

**What reviewers ask for:** a screencast showing a real user connecting their own account, then
the app performing the exact action each permission covers. Record it against the running app
with a real Page.

**Traps we already handle, worth saying in the submission:**

- Advanced Access is required for any Page the app does not personally own. Standard Access is
  only enough for your own test assets.
- Instagram media must be reachable at a public HTTPS URL because Meta fetches the bytes. The
  platform re-hosts every asset behind a signed URL for exactly this reason.
- The rolling 24 hour publish cap is quoted inconsistently in Meta's own documentation. The
  platform reads `content_publishing_limit` before every publish rather than assuming a number.
- A private reply is allowed once per comment, ever, and only inside 7 days. Enforced by a unique
  constraint, not by application logic.
- The `HUMAN_AGENT` tag extends the messaging window to 7 days but must be human authored, and
  Meta detects bot use. Outside the 24 hour window the automation engine converts an automated
  send into a draft assigned to a person.

---

## LinkedIn

**Needs:** Community Management API access, which is a separate application with a Development
tier and a Standard tier.

- Organization posting additionally requires the authenticated member to hold an admin role on
  that organization.
- Every request must carry a `LinkedIn-Version: YYYYMM` header. Without it the API returns a flat
  400. The value is `LINKEDIN_API_VERSION` in `.env`, not a literal in code, because versions
  sunset on a rolling schedule.
- Member posting with `w_member_social` needs no extra approval and works first.

---

## X

**Needs:** a developer account with billing enabled.

X moved to pay-per-use as the default in February 2026. Roughly $0.015 per post, roughly $0.20
per post containing a link, roughly $0.005 per read. A link makes the same post about thirteen
times more expensive.

Set `X_MONTHLY_BUDGET_USD` before connecting. The budget guard runs before dispatch and defers a
post that would exceed it, with the reason visible on the post, rather than attempting and
failing.

---

## TikTok

**Needs:** a Content Posting API audit, separate from developer signup.

- Until the audit passes, every post is forced to `SELF_ONLY`. This is a platform rule, not a
  bug, and the composer surfaces it.
- The `creator_info` endpoint must be called before publishing and only the privacy levels it
  returns may be offered.
- TikTok's own consent and disclosure copy must be rendered in the publishing UI.
- Draft mode, which exports to the creator inbox for manual publishing, works without the audit
  and is the fallback while the audit is pending.

---

## YouTube

**Needs:** a Google Cloud project with the YouTube Data API enabled, plus OAuth verification.

- Default quota is 10,000 units per day per project, resetting at midnight Pacific.
- `videos.insert` dropped from about 1,600 units to about 100 in December 2025. The unit cost is
  configuration (`YOUTUBE_UPLOAD_UNIT_COST`), not a constant.
- Until the OAuth consent screen is verified, uploads are forced to private regardless of the
  requested privacy status.

---

## Pinterest

**Needs:** an app, then an upgrade from trial to standard access.

- Trial access is heavily rate limited.
- Every pin requires a `board_id`, so board lists are synced per account.

---

## Reddit

**Needs:** an OAuth app. No review.

- 60 requests per minute authenticated, averaged over a rolling 10 minute window.
- A descriptive `User-Agent` naming the app and a contact is mandatory. Generic agents get
  blocked. Set `REDDIT_USER_AGENT` before connecting.
- Subreddits carry their own rules and many require a flair.

---

## Google Drive and Sheets

**Needs:** a Google Cloud project and OAuth consent screen with `drive.readonly` and
`spreadsheets.readonly`.

Connecting must produce a refresh token, which Google only returns when consent is re-prompted.
If a reconnect fails with "no refresh token", remove the app from the Google account permissions
page and connect again.

---

## Submission order

1. Reddit and LinkedIn member posting. No review, working same day.
2. Google Cloud project. Unlocks Drive, Sheets and YouTube together.
3. Meta Business Verification. Long lead, start early, blocks three platforms.
4. X billing. Immediate once billing is on.
5. TikTok audit and Pinterest standard access.
6. LinkedIn Community Management for organization pages.
