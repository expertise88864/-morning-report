# Independent morning trigger

Cloudflare Cron starts the GitHub morning report at 06:05 Asia/Taipei (22:05 UTC)
and checks at 06:25, 06:45, 07:05 and 07:25 whether it was delivered. A report that
provably sent nothing is started again, at most three times a morning. In practice
this is the only punctual trigger: GitHub's own schedules ran 161 to 1,093 minutes
late in November and December 2026 and stay as the last line of defence. It does not
guarantee a delivery time: runner queues and report duration still apply.

## Duplicate-spend protection

- Only the scheduled handler can call the Durable Object; public HTTP returns
  404, workers.dev/preview URLs are disabled, and there are no routes.
- A tick must match one of the five slots and arrive within 15 minutes of its
  intended time. The Taipei date, not the UTC date, identifies the day.
- Read GitHub on every invocation. An active report, a report that ran today and is
  not proven unsent, or today's remote receipt/manifest blocks another start.
- "Proven unsent" (2026-12-27): the report leaves a mark on its machine just before it
  hands the message to the mail server, and a workflow step that also runs after a
  cancellation or time-out succeeds only when that mark is absent. A run on its first
  attempt that failed or was cancelled with that step, or that was cancelled before any
  machine was assigned, sent nothing. Success, re-runs, a lost machine and missing
  steps all block. Today's failed-delivery manifest does not block a proven run.
- One exception (2026-12-16): a *scheduled* run that had already finished before
  05:07 Taipei does not count as started today. GitHub is late but never early,
  so it was yesterday's trigger delayed past midnight, and the report exits
  without sending (`schedule_window.py`). Its times must be consistent (midnight
  <= created <= finished < 05:07); anything else, including missing fields,
  still blocks.
- Missing, malformed or unreadable evidence fails closed. It is not permission
  to spend model tokens. Existing GitHub schedules are not disabled by failure.
- SQLite-backed Durable Object storage atomically reserves the slot before POST. A
  lost response or error never clears the reservation, and the POST is never retried
  in that slot; the next slot reads from GitHub whether a run exists. At most three
  attempts per day, including simultaneous cron deliveries.
- Dispatch always targets `main`, `morning-report-b.yml`, `rescue: "true"`.
  The existing shared workflow concurrency and fresh pre-model delivery check
  remain the final defense against races with GitHub's own schedule/watchdog.
  This is not a claim of exactly-once SMTP delivery if all receipt evidence is lost.

## Deployment

Use Wrangler 4.149.0 from npm. Authenticate with the official OAuth flow; use
Windows keyring storage where available. Do not put credentials in this public
repository or pass tokens as shell arguments.

1. Run `node --test ops/cloudflare-morning-trigger/worker.test.mjs`. All GitHub
   requests are fakes. Required CI also runs these tests.
2. Complete independent reviews and exact-SHA candidate/main CI according to
   `REMOTE_CI_DELIVERY.md`. Deploy that verified revision only.
3. Deploy with `npx wrangler@4.149.0 deploy --config
   ops/cloudflare-morning-trigger/wrangler.json`. It is **disabled by default**.
4. Create a dedicated, expiring GitHub fine-grained token scoped only to
   `expertise88864/-morning-report`: Actions read/write, Contents read,
   Metadata read. Store it as the encrypted Worker secret `GITHUB_TOKEN` using
   the dashboard or Wrangler's interactive secret input. Never use the broad
   local Git credential. Record expiration privately and rotate before expiry.
5. Activate the reviewed deployment using the same deploy command with
   `--var ENABLED:true`. Keep the single durable binding name and migration.
   Do not delete/recreate its storage or rename the object during redeployment.
6. Verify the deployed version, cron, disabled HTTP routes and presence (not
   value) of the secret. Do **not** invoke a live cron/HTTP test or dispatch a
   report for verification. Accept the next official scheduled report instead.

Disable with the same deploy command and `--var ENABLED:false`. Do not remove
GitHub's schedules. Cloudflare logs expose only a decision or a failure code:
one of the Worker's own codes, optionally with an HTTP status or error class
(e.g. `github_read_failed:503`, `github_read_error:TimeoutError`,
`dispatch_not_confirmed:502`), never messages, credentials, URLs or provider
response bodies. Each GitHub read (no side effect) is retried once after 2.5 s
on a network or body-read error, or HTTP 408/429/500-599; the dispatch POST is never retried
(2026-12-12: one tick failed closed with no recorded cause). `dispatch_accepted` means GitHub
accepted the trigger, not that email was delivered. Inspect GitHub run/receipt
before considering manual recovery; never blindly retry an unknown POST.

Each day uses a small number of API reads (one per slot once delivered) and at most three dispatches. There is no
LLM in the Worker. An expired token, Cloudflare outage or ambiguous GitHub response
is a trigger failure, not a successful delivery. Monitor cron errors in Cloudflare
and the existing report watchdog. This does not add a second email-alert sender.

Official references:
- https://developers.cloudflare.com/workers/configuration/cron-triggers/
- https://developers.cloudflare.com/durable-objects/api/sqlite-storage-api/
- https://developers.cloudflare.com/workers/configuration/secrets/
- https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event
