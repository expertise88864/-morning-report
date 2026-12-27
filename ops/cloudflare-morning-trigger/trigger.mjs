// 06:05 Taipei starts the report; 06:25, 06:45, 07:05 and 07:25 check whether it
// was delivered and start it again when it provably was not (2026-12-27: on six of
// sixty mornings nothing recovered a missing report before 09:00).
export const CRONS = ["5,25,45 22 * * *", "5,25 23 * * *"];
const SLOTS = new Map([["22:5", 0], ["22:25", 0], ["22:45", 0], ["23:5", 1], ["23:25", 1]]);
const LATEST_MS = 15 * 60000;
export const MAX_ATTEMPTS = 3;
const ROOT = "https://api.github.com/repos/expertise88864/-morning-report";
const WORKFLOW = "/actions/workflows/morning-report-b.yml";
const ACTIVE = ["queued", "in_progress", "waiting", "requested", "pending"];
// Reads have no side effect, so one short retry covers a transient GitHub blip
// (2026-12-12: one failed_closed tick, cause unlogged). The dispatch POST is
// never retried: a lost response may still have started a paid report.
const READ_RETRY_MS = 2500;
const retryable = status => status === 408 || status === 429 || (status >= 500 && status < 600);

function errorName(error) {
  const name = error?.name;
  return typeof name === "string" && /^[A-Za-z]{1,40}$/.test(name) ? name : "Error";
}

// A log-safe failure code: this module's own codes (optionally with an HTTP
// status or error class), else only the error class. Never a message that
// could carry a URL, credential or provider response.
const CODES = new Set([
  "dispatch_not_confirmed", "github_read_error", "github_read_failed", "invalid_delivery_state",
  "invalid_delivery_time", "invalid_runs_response", "invalid_state_date", "invalid_state_file",
  "invalid_tick", "invalid_time", "missing_secret", "outside_dispatch_window",
]);

export function failureCode(error) {
  const message = error?.message;
  const match = typeof message === "string" && /^([a-z_]{1,40})(?::(\d{3}|[A-Za-z]{1,40}))?$/.exec(message);
  if (match && CODES.has(match[1])) return message;
  return errorName(error);
}

export function taipeiDay(ms) {
  if (!Number.isFinite(ms)) throw new Error("invalid_time");
  return new Date(ms + 8 * 3600000).toISOString().slice(0, 10);
}

export function validateTick(tick, now) {
  if (!CRONS.includes(tick?.cron) || !Number.isFinite(tick.scheduledTime)) {
    throw new Error("invalid_tick");
  }
  const scheduled = new Date(tick.scheduledTime);
  const slot = `${scheduled.getUTCHours()}:${scheduled.getUTCMinutes()}`;
  if (CRONS[SLOTS.get(slot)] !== tick.cron ||
      now < tick.scheduledTime || now - tick.scheduledTime > LATEST_MS) {
    throw new Error("outside_dispatch_window");
  }
  return taipeiDay(tick.scheduledTime);
}

function apiClient(token, fetcher, sleep) {
  if (typeof token !== "string" || !token.trim()) throw new Error("missing_secret");
  const request = (path, body) => fetcher(ROOT + path, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "morning-report-scheduler",
        "Cache-Control": "no-cache",
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      // workerd supports manual/follow; strict status checks reject redirects.
      redirect: "manual",
      signal: AbortSignal.timeout(15000),
    });
  return async (path, body) => {
    if (body !== undefined) {
      const response = await request(path, body);
      if (response.status !== 204) throw new Error(`dispatch_not_confirmed:${response.status}`);
      return;
    }
    for (let attempt = 0; ; attempt++) {
      let response;
      let text;
      try {
        response = await request(path);
        // The body is part of the transfer: a dropped connection or timeout while
        // reading it is retried like a failed request (PR #80 review).
        if (response.status === 200) text = await response.text();
      } catch (error) {
        if (attempt === 0) { await sleep(READ_RETRY_MS); continue; }
        throw new Error(`github_read_error:${errorName(error)}`);
      }
      // Malformed JSON is not transient: it fails closed without a retry.
      if (response.status === 200) return JSON.parse(text);
      if (attempt === 0 && retryable(response.status)) { await sleep(READ_RETRY_MS); continue; }
      throw new Error(`github_read_failed:${response.status}`);
    }
  };
}

function runCount(data) {
  if (!Number.isSafeInteger(data?.total_count) || data.total_count < 0 ||
      !Array.isArray(data.workflow_runs) ||
      data.workflow_runs.length !== Math.min(data.total_count, 1)) {
    throw new Error("invalid_runs_response");
  }
  return data.total_count;
}

// GitHub's earliest schedule is 05:07 Taipei and is only ever late, never early.
// A scheduled run that had already finished before then was yesterday's trigger
// delayed past midnight; morning_report.py exits without sending it
// (schedule_window.py). On 2026-12-16 one at 00:12 counted as "started today"
// and no report was sent. Keep in step with schedule_window.EARLIEST_SCHEDULE.
export const EARLIEST_SCHEDULE = "05:07";

// Date.parse turns 2026-02-29 into March 1, so a time counts only if it
// survives a round trip unchanged; everything else is NaN.
function runTime(value) {
  const ms = typeof value === "string" ? Date.parse(value) : NaN;
  return Number.isFinite(ms) && new Date(ms).toISOString() === value.replace(/Z$/, ".000Z") ? ms : NaN;
}

// Only that exact shape is ignored. A manual run, a run still going, one that
// finished later, or one whose times are missing or contradictory may have
// produced today's report. NaN fails every comparison (PR #83 review).
function staleScheduledRun(run, day) {
  const created = runTime(run?.created_at);
  const finished = runTime(run?.updated_at);
  return run?.event === "schedule" && run.status === "completed" &&
    Date.parse(`${day}T00:00:00+08:00`) <= created && created <= finished &&
    finished < Date.parse(`${day}T${EARLIEST_SCHEDULE}:00+08:00`);
}

// The step of the report workflow that runs only when the message was never handed
// to the mail server: the report leaves a mark before it does, and the step also
// runs after a cancellation or time-out. worker.test.mjs keeps the name in step.
export const UNSENT_STEP = "確定本班沒有寄信";

// A finished run that provably sent nothing. Anything unclear (another attempt,
// a missing step, a lost runner) counts as possibly sent.
async function sentNothing(api, run) {
  if (run?.status !== "completed" || !["failure", "cancelled"].includes(run.conclusion) ||
      run.run_attempt !== 1 || !Number.isSafeInteger(run.id)) return false;
  const data = await api(`/actions/runs/${run.id}/jobs?per_page=100`);
  if (!Array.isArray(data?.jobs)) throw new Error("invalid_runs_response");
  // Pushed out of the shared queue before any job existed (2026-12-04, 12-14, 12-16).
  if (data.total_count === 0 && data.jobs.length === 0) return run.conclusion === "cancelled";
  const jobs = data.jobs.filter(job => job?.name === "send-report");
  if (jobs.length !== 1 || jobs[0].status !== "completed" || !Array.isArray(jobs[0].steps)) return false;
  // Cancelled while waiting for a machine: it never ran a step.
  if (jobs[0].conclusion === "cancelled" && jobs[0].runner_id === null && jobs[0].steps.length === 0) return true;
  const proof = jobs[0].steps.filter(step => step?.name === UNSENT_STEP);
  return proof.length === 1 && proof[0].conclusion === "success";
}

// "" when no report was sent by a run started today, else the reason to stop.
async function startedToday(api, data, day) {
  if (!Number.isSafeInteger(data?.total_count) || !Array.isArray(data.workflow_runs) ||
      data.workflow_runs.length !== Math.min(data.total_count, 100)) {
    throw new Error("invalid_runs_response");
  }
  // More than one page cannot be judged completely: treat it as started.
  if (data.total_count > 100) return "already_started_today";
  const runs = data.workflow_runs.filter(run => !staleScheduledRun(run, day));
  if (runs.length >= MAX_ATTEMPTS) return "attempts_exhausted";
  for (const run of runs) {
    if (!(await sentNothing(api, run))) return "already_started_today";
  }
  return "";
}

function validDay(date) {
  const ms = Date.parse(`${date}T00:00:00Z`);
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 10) === date;
}

function deliveryTime(value) {
  const match = typeof value === "string" && /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,9})?(Z|[+-](\d{2}):(\d{2}))$/.exec(value);
  if (!match || !validDay(match[1]) || Number(match[2]) > 23 ||
      Number(match[3]) > 59 || Number(match[4]) > 59 ||
      (match[5] !== "Z" && (Number(match[6]) > 23 || Number(match[7]) > 59))) {
    throw new Error("invalid_delivery_time");
  }
  const ms = Date.parse(value);
  if (!Number.isFinite(ms)) throw new Error("invalid_delivery_time");
  return ms;
}

export async function preflight(api, day) {
  // A report that ran today is started again only when it provably sent nothing.
  const midnight = new Date(`${day}T00:00:00+08:00`).toISOString();
  const today = await api(`${WORKFLOW}/runs?per_page=100&created=${encodeURIComponent(">=" + midnight)}`);
  const started = await startedToday(api, today, day);
  if (started) return started;
  // Include prior-day runs: a queued job can cross the Taipei date boundary.
  for (const status of ACTIVE) {
    if (runCount(await api(`${WORKFLOW}/runs?per_page=1&status=${status}`)) > 0) {
      return "report_active";
    }
  }
  for (const name of ["delivery_receipt", "run_manifest"]) {
    const file = await api(`/contents/state/${name}.json?ref=main`);
    if (file?.encoding !== "base64" || typeof file.content !== "string") {
      throw new Error("invalid_state_file");
    }
    const bytes = Uint8Array.from(atob(file.content.replace(/\s/g, "")), c => c.charCodeAt(0));
    const data = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
    if (typeof data?.date !== "string" || !/^\d{4}-\d{2}-\d{2}[ T]/.test(data.date) ||
        !data.delivery || typeof data.delivery !== "object" || Array.isArray(data.delivery) ||
        typeof data.delivery.success !== "boolean") {
      throw new Error("invalid_delivery_state");
    }
    const date = data.date.slice(0, 10);
    if (!validDay(date)) {
      throw new Error("invalid_state_date");
    }
    // A future/ambiguous state also blocks dispatch instead of spending again.
    // The one exception: today's report failed to send, and startedToday has just
    // proven for every run that the mail server never got it (2026-11-26: login dropped).
    const { attempted, success } = data.delivery;
    const refused = name === "run_manifest" && date === day && today.total_count > 0 &&
      attempted === true && success === false;
    if (date >= day && !refused) return "state_already_today";
    for (const key of ["delivered_at", "first_delivered_at"]) {
      if (data.delivery[key]) {
        const time = deliveryTime(data.delivery[key]);
        if (taipeiDay(time) >= day) return "already_delivered";
      }
    }
  }
  return "ready";
}

const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

export async function trigger(tick, env, storage, { fetcher = fetch, now = Date.now, sleep = wait } = {}) {
  if (env.ENABLED !== "true") return "disabled";
  const day = validateTick(tick, now());
  const api = apiClient(env.GITHUB_TOKEN, fetcher, sleep);
  const key = `attempts:${day}`;
  const spent = list => !list ? "" : list.some(a => a.tick === tick.scheduledTime) ? "already_reserved"
    : list.length >= MAX_ATTEMPTS ? "attempts_exhausted" : "";
  const used = spent(await storage.get(key));
  if (used) return used;
  const decision = await preflight(api, day);
  if (decision !== "ready") return decision;
  validateTick(tick, now());
  // Atomic durable reservation precedes the side effect. Never release it on
  // timeout/error: GitHub might have accepted a request whose response was lost.
  // The next slot, twenty minutes later, reads from GitHub whether a run exists.
  const refused = await storage.transaction(async txn => {
    const list = (await txn.get(key)) ?? [];
    const reason = spent(list);
    if (!reason) await txn.put(key, [...list, { tick: tick.scheduledTime, at: new Date(now()).toISOString() }]);
    return reason;
  });
  if (refused) return refused;
  await api(`${WORKFLOW}/dispatches`, { ref: "main", inputs: { rescue: "true" } });
  return "dispatch_accepted";
}
