export const CRON = "5 22 * * *";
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
  if (tick?.cron !== CRON || !Number.isFinite(tick.scheduledTime)) {
    throw new Error("invalid_tick");
  }
  const scheduled = new Date(tick.scheduledTime);
  if (scheduled.getUTCHours() !== 22 || scheduled.getUTCMinutes() !== 5 ||
      now < tick.scheduledTime || now - tick.scheduledTime > 30 * 60000) {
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

function startedToday(data, day) {
  if (!Number.isSafeInteger(data?.total_count) || !Array.isArray(data.workflow_runs) ||
      data.workflow_runs.length !== Math.min(data.total_count, 100)) {
    throw new Error("invalid_runs_response");
  }
  // More than one page cannot be judged completely: treat it as started.
  return data.total_count > 100 || data.workflow_runs.some(run => !staleScheduledRun(run, day));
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
  // An already-started report may have spent tokens even if delivery failed.
  // Do not retry it automatically. This trigger recovers missing starts only.
  const midnight = new Date(`${day}T00:00:00+08:00`).toISOString();
  const today = await api(`${WORKFLOW}/runs?per_page=100&created=${encodeURIComponent(">=" + midnight)}`);
  if (startedToday(today, day)) return "already_started_today";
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
    if (date >= day) return "state_already_today";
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
  if (await storage.get(`dispatch:${day}`)) return "already_reserved";
  const decision = await preflight(api, day);
  if (decision !== "ready") return decision;
  validateTick(tick, now());
  // Atomic durable reservation precedes the side effect. Never release it on
  // timeout/error: GitHub might have accepted a request whose response was lost.
  const claimed = await storage.transaction(async txn => {
    const key = `dispatch:${day}`;
    if (await txn.get(key)) return false;
    await txn.put(key, { status: "reserved", at: new Date(now()).toISOString() });
    return true;
  });
  if (!claimed) return "already_reserved";
  await api(`${WORKFLOW}/dispatches`, { ref: "main", inputs: { rescue: "true" } });
  await storage.put(`dispatch:${day}`, { status: "accepted", at: new Date(now()).toISOString() });
  return "dispatch_accepted";
}
