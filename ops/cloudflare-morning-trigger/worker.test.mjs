import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import worker, { MorningTrigger } from "./worker.mjs";
import * as entry from "./worker.mjs";
import { CRONS, EARLIEST_SCHEDULE, failureCode, MAX_ATTEMPTS, taipeiDay, trigger, UNSENT_STEP } from "./trigger.mjs";

const TIME = Date.parse("2026-10-13T22:05:00Z");
const TICK = { cron: CRONS[0], scheduledTime: TIME };
const at = minutes => ({ cron: CRONS[minutes < 60 ? 0 : 1], scheduledTime: TIME + minutes * 60000 });
const ENV = { ENABLED: "true", GITHUB_TOKEN: "test-only-token" };

function storage() {
  const values = new Map();
  let tail = Promise.resolve();
  const api = {
    async get(key) { return values.get(key); },
    async put(key, value) { values.set(key, value); },
    transaction(fn) {
      const result = tail.then(() => fn(api));
      tail = result.catch(() => {});
      return result;
    },
  };
  return api;
}

function fixture(override = () => undefined) {
  const calls = [];
  const fetcher = async (url, options) => {
    calls.push({ url, options });
    assert.ok(url.startsWith("https://api.github.com/repos/expertise88864/-morning-report/"));
    assert.equal(options.redirect, "manual");
    assert.equal(options.headers.Authorization, "Bearer test-only-token");
    assert.ok(options.signal instanceof AbortSignal);
    const altered = await override(url, options);
    if (altered !== undefined) return altered;
    if (options.method === "POST") return new Response(null, { status: 204 });
    if (url.includes("/runs?")) return Response.json({ total_count: 0, workflow_runs: [] });
    return stateResponse();
  };
  const sleeps = [];
  return { calls, fetcher, now: () => TIME + 1000, sleeps, sleep: async ms => { sleeps.push(ms); } };
}

function stateResponse(date = "2026-10-13 07:00", delivery = { success: true }) {
  return Response.json({ encoding: "base64", content: Buffer.from(JSON.stringify({
    date, delivery, note: "中文收據",
  })).toString("base64") });
}

test("UTC cron maps to next Taipei day and dispatches only rescue on main", async () => {
  assert.equal(taipeiDay(TIME), "2026-10-14");
  const io = fixture();
  assert.equal(await trigger(TICK, ENV, storage(), io), "dispatch_accepted");
  const posts = io.calls.filter(c => c.options.method === "POST");
  assert.equal(posts.length, 1);
  assert.ok(posts[0].url.endsWith("/morning-report-b.yml/dispatches"));
  assert.deepEqual(JSON.parse(posts[0].options.body), { ref: "main", inputs: { rescue: "true" } });
  assert.ok(io.calls[0].url.includes(encodeURIComponent(">=2026-10-13T16:00:00.000Z")));
});

test("disabled deployment never accesses GitHub", async () => {
  const io = fixture();
  assert.equal(await trigger(TICK, { ...ENV, ENABLED: "false" }, storage(), io), "disabled");
  assert.equal(io.calls.length, 0);
});

for (const [name, tick, now] of [
  ["wrong cron", { ...TICK, cron: "* * * * *" }, TIME],
  ["wrong hour", { ...TICK, scheduledTime: TIME + 3600000 }, TIME + 3600000],
  ["next-day replay", TICK, TIME + 86400000],
  ["a minute between the slots", { ...TICK, scheduledTime: TIME + 60000 }, TIME + 60000],
  ["the other cron's slot", { ...TICK, scheduledTime: TIME + 3600000 }, TIME + 3600000],
  ["too late", TICK, TIME + 900001],
  ["future event", TICK, TIME - 1],
  ["invalid time", { ...TICK, scheduledTime: "not-time" }, TIME],
]) {
  test(`reject ${name} without network`, async () => {
    const io = fixture();
    await assert.rejects(trigger(tick, ENV, storage(), { ...io, now: () => now }));
    assert.equal(io.calls.length, 0);
  });
}

test("concurrent cron invocations and replay reserve only one POST", async () => {
  const db = storage();
  const io = fixture();
  const outcomes = await Promise.all(Array.from({ length: 8 }, () => trigger(TICK, ENV, db, io)));
  assert.equal(outcomes.filter(x => x === "dispatch_accepted").length, 1);
  assert.equal(io.calls.filter(c => c.options.method === "POST").length, 1);
  assert.equal(await trigger(TICK, ENV, db, io), "already_reserved");
});

for (const kind of ["lost response", "HTTP error"]) {
  test(`${kind} keeps reservation and never retries a possibly accepted POST`, async () => {
    const db = storage();
    const io = fixture((url, options) => {
      if (options.method === "POST") {
        if (kind === "lost response") throw new Error("network timeout");
        return new Response(null, { status: 502 });
      }
    });
    await assert.rejects(trigger(TICK, ENV, db, io));
    assert.equal(await trigger(TICK, ENV, db, io), "already_reserved");
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 1);
  });
}

for (const status of [301, 302, 303, 307, 308]) {
  test(`GET ${status} redirect fails closed before dispatch or reservation`, async () => {
    const db = storage();
    const io = fixture(() => new Response(null, {
      status, headers: { Location: "https://example.com/redirect-target" },
    }));
    await assert.rejects(trigger(TICK, ENV, db, io), /github_read_failed/);
    assert.equal(io.calls.length, 1);
    assert.equal(io.calls[0].options.method, "GET");
    assert.equal(await db.get("attempts:2026-10-14"), undefined);
  });

  test(`POST ${status} redirect is unconfirmed and keeps reservation without retry`, async () => {
    const db = storage();
    const io = fixture((url, options) => options.method === "POST"
      ? new Response(null, { status, headers: { Location: "https://example.com/redirect-target" } })
      : undefined);
    await assert.rejects(trigger(TICK, ENV, db, io), /dispatch_not_confirmed/);
    assert.equal((await db.get("attempts:2026-10-14")).length, 1);
    const count = io.calls.length;
    assert.equal(await trigger(TICK, ENV, db, io), "already_reserved");
    assert.equal(io.calls.length, count);
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 1);
  });
}

test("new Taipei day has a separate reservation", async () => {
  const db = storage();
  const io = fixture();
  await trigger(TICK, ENV, db, io);
  assert.equal(await trigger({ ...TICK, scheduledTime: TIME + 86400000 }, ENV, db,
    { ...io, now: () => TIME + 86400000 }), "dispatch_accepted");
});

for (const status of ["today", "queued", "in_progress", "waiting", "requested", "pending"]) {
  test(`existing ${status} report prevents any second start`, async () => {
    const io = fixture(url => {
      if (url.includes(status === "today" ? "created=" : `status=${status}`)) {
        return Response.json({ total_count: 1, workflow_runs: [{ status: "completed" }] });
      }
    });
    assert.equal(await trigger(TICK, ENV, storage(), io),
      status === "today" ? "already_started_today" : "report_active");
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
  });
}

for (const source of ["delivery_receipt", "run_manifest"]) {
  test(`${source} today blocks even when run API is empty`, async () => {
    const io = fixture(url => url.includes(source) ? stateResponse("2026-10-14 06:00") : undefined);
    assert.equal(await trigger(TICK, ENV, storage(), io), "state_already_today");
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
  });
}

test("cross-midnight delivery timestamp blocks duplicate", async () => {
  const io = fixture(url => url.includes("delivery_receipt")
    ? stateResponse("2026-10-13 23:59", { success: true, delivered_at: "2026-10-14T00:01:00+08:00" }) : undefined);
  assert.equal(await trigger(TICK, ENV, storage(), io), "already_delivered");
});

for (const [name, override] of [
  ["401", () => new Response(null, { status: 401 })],
  ["429", () => new Response(null, { status: 429 })],
  ["inconsistent count", () => Response.json({ total_count: 0, workflow_runs: [{}] })],
  ["missing run count", () => Response.json({ workflow_runs: [] })],
  ["state 404", url => url.includes("/contents/") ? new Response(null, { status: 404 }) : undefined],
  ["bad state", url => url.includes("/contents/") ? Response.json({ content: "bad" }) : undefined],
  ["bad delivery", url => url.includes("/contents/") ? stateResponse("2026-10-13 00:00", null) : undefined],
  ["array delivery", url => url.includes("/contents/") ? stateResponse(undefined, []) : undefined],
  ["bad calendar date", url => url.includes("/contents/") ? stateResponse("2026-02-30 00:00") : undefined],
  ["bad delivery timestamp", url => url.includes("/contents/") ? stateResponse(undefined, { success: true, delivered_at: "bad" }) : undefined],
  ["ambiguous timestamp", url => url.includes("/contents/") ? stateResponse(undefined, { success: true, delivered_at: "2026-10-13T10:00:00" }) : undefined],
]) {
  test(`${name}: fail closed without POST`, async () => {
    const io = fixture(override);
    await assert.rejects(trigger(TICK, ENV, storage(), io));
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
  });
}

test("expired preflight cannot dispatch after the bounded window", async () => {
  const io = fixture();
  let call = 0;
  await assert.rejects(trigger(TICK, ENV, storage(), { ...io, now: () => call++ ? TIME + 900001 : TIME }));
  assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
});

for (const timestamp of [
  "2026-02-30T07:00:00+08:00", "2026-02-29T07:00:00Z",
  "2026-04-31T07:00:00Z", "2026-10-13T24:00:00Z",
  "2026-10-13T07:60:00Z", "2026-10-13T07:00:60Z",
  "2026-10-13T07:00:00+24:00", "2026-10-13T07:00:00+08:60",
]) {
  test(`invalid ISO delivery timestamp ${timestamp} never dispatches`, async () => {
    for (const key of ["delivered_at", "first_delivered_at"]) {
      const io = fixture(url => url.includes("/contents/")
        ? stateResponse(undefined, { success: true, [key]: timestamp }) : undefined);
      await assert.rejects(trigger(TICK, ENV, storage(), io), /invalid_delivery_time/);
      assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
    }
  });
}

test("valid leap-day/fractional delivery timestamp is accepted as prior evidence", async () => {
  const io = fixture(url => url.includes("/contents/")
    ? stateResponse(undefined, { success: true, delivered_at: "2024-02-29T07:00:00.123456+08:00" }) : undefined);
  assert.equal(await trigger(TICK, ENV, storage(), io), "dispatch_accepted");
});

test("storage failure fails closed", async () => {
  const io = fixture();
  const db = storage();
  db.transaction = async () => { throw new Error("storage unavailable"); };
  await assert.rejects(trigger(TICK, ENV, db, io));
  assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
});

test("public fetch cannot trigger; DO errors signal cron failure without secret output", async () => {
  assert.equal((await worker.fetch(new Request("https://example.com/"))).status, 404);
  const object = new MorningTrigger({ storage: storage() }, { ENABLED: "false" });
  assert.equal((await object.fetch(new Request("https://internal/"))).status, 405);
  const response = await object.fetch(new Request("https://internal/", { method: "POST", body: "{}" }));
  assert.deepEqual(await response.json(), { result: "disabled" });
  await assert.rejects(worker.scheduled(TICK, { MORNING_TRIGGER: {
    idFromName: () => "stable", get: () => ({ fetch: async () => new Response(null, { status: 503 }) }),
  } }), /failed_closed/);
});

test("deployment stays disabled by default, private, and on the agreed morning slots", async () => {
  const config = JSON.parse(await readFile(new URL("./wrangler.json", import.meta.url), "utf8"));
  assert.deepEqual(config.triggers.crons, CRONS);
  assert.equal(config.vars.ENABLED, "false");
  assert.equal(config.workers_dev, false);
  assert.equal(config.preview_urls, false);
  assert.equal(config.routes, undefined);
  assert.deepEqual(config.migrations[0].new_sqlite_classes, ["MorningTrigger"]);
});

test("runtime entry exports only handlers, never test constants", () => {
  assert.deepEqual(Object.keys(entry).sort(), ["MorningTrigger", "default"]);
});

test("a transient read failure is retried once, then dispatches normally", async () => {
  for (const failure of [() => new Response(null, { status: 503 }), () => { throw new TypeError("network down"); }]) {
    let first = true;
    const io = fixture((url, options) => {
      if (options.method === "GET" && first) { first = false; return failure(); }
    });
    assert.equal(await trigger(TICK, ENV, storage(), io), "dispatch_accepted");
    assert.deepEqual(io.sleeps, [2500]);
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 1);
  }
});

for (const [status, calls] of [[503, 2], [429, 2], [408, 2], [500, 2], [522, 2], [599, 2], [401, 1], [404, 1], [418, 1]]) {
  test(`read ${status} fails closed with a log-safe code after ${calls} attempt(s)`, async () => {
    const io = fixture(() => new Response(null, { status }));
    await assert.rejects(trigger(TICK, ENV, storage(), io), new RegExp(`^Error: github_read_failed:${status}$`));
    assert.equal(io.calls.length, calls);
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
  });
}

test("a read that keeps throwing reports only the error class", async () => {
  const io = fixture(() => { throw new TypeError("fetch https://token@example failed"); });
  await assert.rejects(trigger(TICK, ENV, storage(), io), /^Error: github_read_error:TypeError$/);
  assert.equal(io.calls.length, 2);
});

test("dispatch failure code carries the status, and the POST is still sent once", async () => {
  const db = storage();
  const io = fixture((url, options) => options.method === "POST" ? new Response(null, { status: 502 }) : undefined);
  await assert.rejects(trigger(TICK, ENV, db, io), /dispatch_not_confirmed:502/);
  assert.equal(io.calls.filter(c => c.options.method === "POST").length, 1);
  assert.deepEqual(io.sleeps, []);
});

test("failure codes never echo free-form messages", () => {
  for (const code of ["missing_secret", "invalid_tick", "github_read_failed:503", "github_read_error:TimeoutError"]) {
    assert.equal(failureCode(new Error(code)), code);
  }
  assert.equal(failureCode(new TypeError("https://api.github.com/x?token=abc")), "TypeError");
  assert.equal(failureCode(new Error("Bearer secret-value")), "Error");
  assert.equal(failureCode(Object.assign(new Error("x"), { name: "bad name!" })), "Error");
  assert.equal(failureCode(new Error("secretword")), "Error", "only this module's own codes pass through");
  assert.equal(failureCode(undefined), "Error");
});

test("the Durable Object logs the failure code as JSON, never the token", async () => {
  const lines = [];
  const original = console.error;
  console.error = line => lines.push(line);
  try {
    const object = new MorningTrigger({ storage: storage() }, { ENABLED: "true", GITHUB_TOKEN: "" });
    const response = await object.fetch(new Request("https://internal/", {
      method: "POST", body: JSON.stringify({ cron: CRONS[0], scheduledTime: Date.now() }),
    }));
    assert.equal(response.status, 503);
  } finally {
    console.error = original;
  }
  assert.equal(lines.length, 1);
  const logged = JSON.parse(lines[0]);
  assert.equal(logged.result, "failed_closed");
  assert.match(logged.code, /^(outside_dispatch_window|invalid_tick|missing_secret)$/);
});

function brokenBody(error) {
  return new Response(new ReadableStream({ pull(controller) { controller.error(error); } }), { status: 200 });
}

test("a body read that drops is retried once, then dispatches normally", async () => {
  let first = true;
  const io = fixture((url, options) => {
    if (options.method === "GET" && first) { first = false; return brokenBody(new TypeError("connection reset")); }
  });
  assert.equal(await trigger(TICK, ENV, storage(), io), "dispatch_accepted");
  assert.deepEqual(io.sleeps, [2500]);
});

test("a body read that keeps dropping fails closed with the error class only", async () => {
  const io = fixture(() => brokenBody(new DOMException("timed out", "TimeoutError")));
  await assert.rejects(trigger(TICK, ENV, storage(), io), /^Error: github_read_error:TimeoutError$/);
  assert.equal(io.calls.length, 2);
  assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
});

test("malformed JSON is not retried and fails closed", async () => {
  const io = fixture(() => new Response("not json", { status: 200 }));
  await assert.rejects(trigger(TICK, ENV, storage(), io), SyntaxError);
  assert.equal(io.calls.length, 1);
  assert.deepEqual(io.sleeps, []);
});

// 2026-12-16: yesterday's GitHub schedule started at 00:12 Taipei, sent nothing,
// and still blocked the 06:05 trigger. TICK's Taipei day is 2026-10-14.
const STALE = { event: "schedule", status: "completed", conclusion: "success",
  created_at: "2026-10-13T16:12:52Z", updated_at: "2026-10-13T16:13:51Z" };
const todayRuns = (runs, total = runs.length) => fixture(url => url.includes("created=")
  ? Response.json({ total_count: total, workflow_runs: runs }) : undefined);

test("yesterday's schedule delayed past midnight does not block today's report", async () => {
  for (const runs of [[STALE], [STALE, { ...STALE, conclusion: "cancelled" }],
    [{ ...STALE, updated_at: "2026-10-13T21:06:59Z" }]]) {
    const io = todayRuns(runs);
    assert.equal(await trigger(TICK, ENV, storage(), io), "dispatch_accepted");
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 1);
  }
});

for (const [name, run] of [
  ["a manual run", { ...STALE, event: "workflow_dispatch" }],
  ["a run still going", { ...STALE, status: "in_progress" }],
  ["a run queued before 05:07 that finished after it", { ...STALE, updated_at: "2026-10-13T21:07:00Z" }],
  ["today's own schedule", { ...STALE, created_at: "2026-10-13T21:12:00Z", updated_at: "2026-10-13T21:25:00Z" }],
  ["a run without a finish time", { ...STALE, updated_at: undefined }],
  ["a run with an unreadable finish time", { ...STALE, updated_at: "2026-10-13" }],
  ["a run created after 05:07 with an earlier finish time", { ...STALE, created_at: "2026-10-13T21:12:00Z" }],
  ["a run that finished before it was created", { ...STALE, created_at: "2026-10-13T16:20:00Z" }],
  ["a run created before midnight", { ...STALE, created_at: "2026-10-13T15:59:59Z" }],
  ["a run without a creation time", { ...STALE, created_at: undefined }],
  ["a run with an impossible creation time", { ...STALE, created_at: "2026-10-13T25:00:00Z" }],
  ["a run without an event", { ...STALE, event: undefined }],
  ["a null run", null],
]) {
  test(`${name} still blocks a second start, even beside a stale one`, async () => {
    const io = todayRuns([STALE, run]);
    assert.equal(await trigger(TICK, ENV, storage(), io), "already_started_today");
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
  });
}

test("run times that JavaScript would normalize still block", async () => {
  // Taipei day 2026-03-02: 2026-02-29 parses as March 1 and would pass the range check.
  const scheduledTime = Date.parse("2026-03-01T22:05:00Z");
  const good = { ...STALE, created_at: "2026-03-01T16:12:00Z", updated_at: "2026-03-01T16:13:00Z" };
  const decide = run => trigger({ cron: CRONS[0], scheduledTime }, ENV, storage(), { ...fixture(url =>
    url.includes("created=") ? Response.json({ total_count: 1, workflow_runs: [run] })
      : url.includes("/contents/") ? stateResponse("2026-03-01 06:06") : undefined), now: () => scheduledTime + 1000 });
  assert.equal(await decide(good), "dispatch_accepted");
  for (const bad of [{ created_at: "2026-02-29T16:12:00Z" }, { created_at: "2026-02-28T24:00:00Z", updated_at: "2026-03-01T16:13:00Z" },
    { updated_at: "2026-02-29T16:13:00Z" }, { created_at: "2026-03-01T16:12:00" }, { created_at: "2026-03-01T16:12:00+00:00" }]) {
    assert.equal(await decide({ ...good, ...bad }), "already_started_today", JSON.stringify(bad));
  }
});

test("a stale run never hides delivery evidence or an active report", async () => {
  const delivered = fixture(url => url.includes("created=") ? Response.json({ total_count: 1, workflow_runs: [STALE] })
    : url.includes("delivery_receipt") ? stateResponse("2026-10-14 00:33") : undefined);
  assert.equal(await trigger(TICK, ENV, storage(), delivered), "state_already_today");
  const active = fixture(url => url.includes("created=") ? Response.json({ total_count: 1, workflow_runs: [STALE] })
    : url.includes("status=queued") ? Response.json({ total_count: 1, workflow_runs: [{}] }) : undefined);
  assert.equal(await trigger(TICK, ENV, storage(), active), "report_active");
});

test("an incomplete page of today's runs never dispatches", async () => {
  await assert.rejects(trigger(TICK, ENV, storage(), todayRuns([STALE], 2)), /invalid_runs_response/);
  assert.equal(await trigger(TICK, ENV, storage(), todayRuns(Array(100).fill(STALE), 101)), "already_started_today");
});

test("the stale cutoff matches the report's own earliest schedule", async () => {
  const source = await readFile(new URL("../../schedule_window.py", import.meta.url), "utf8");
  const [, hour, minute] = /^EARLIEST_SCHEDULE = \((\d+), (\d+)\)/m.exec(source);
  assert.equal(EARLIEST_SCHEDULE, `${hour.padStart(2, "0")}:${minute.padStart(2, "0")}`);
});

// The mornings of 2026-10-29 to 12-27 that had no mail, replayed offline.
const RUN = { id: 7, run_attempt: 1, event: "workflow_dispatch", status: "completed", conclusion: "failure",
  created_at: "2026-10-13T22:05:10Z", updated_at: "2026-10-13T22:16:00Z" };
const steps = (proof = "success", job = {}) => [{ name: "send-report", status: "completed", conclusion: "failure",
  runner_id: 9, steps: [{ name: "Run morning report", conclusion: "failure" }, { name: UNSENT_STEP, conclusion: proof }], ...job }];
const FAILED = { attempted: true, success: false, error: "SMTPServerDisconnected" };
function morning({ runs = [], jobs = steps(), manifest, receipt } = {}) {
  return fixture(url => {
    if (url.includes("created=")) return Response.json({ total_count: runs.length, workflow_runs: runs });
    if (url.includes("/jobs?")) return Response.json({ total_count: jobs.length, jobs });
    if (manifest && url.includes("run_manifest")) return manifest;
    if (receipt && url.includes("delivery_receipt")) return receipt;
  });
}
const check = (minutes, io, db = storage()) =>
  trigger(at(minutes), ENV, db, { ...io, now: () => TIME + minutes * 60000 + 1000 });

test("12-05 and 12-12: nothing started at 06:05, so 06:25 starts it", async () => {
  const db = storage();
  await assert.rejects(check(0, fixture(() => new Response(null, { status: 401 })), db));
  assert.equal(await check(20, morning(), db), "dispatch_accepted");
});

test("11-12 cancelled and 12-22 crashed before sending: started again", async () => {
  for (const conclusion of ["cancelled", "failure"]) {
    const io = morning({ runs: [{ ...RUN, conclusion }] });
    assert.equal(await check(20, io), "dispatch_accepted");
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 1);
  }
});

test("12-04, 12-14 and 12-16: pushed out of the queue before any job existed", async () => {
  const evicted = { ...RUN, conclusion: "cancelled" };
  assert.equal(await check(20, morning({ runs: [evicted], jobs: [] })), "dispatch_accepted");
  const waiting = [{ name: "send-report", status: "completed", conclusion: "cancelled", runner_id: null, steps: [] }];
  assert.equal(await check(20, morning({ runs: [evicted], jobs: waiting })), "dispatch_accepted");
});

test("11-26: Gmail refused the login, the message never left, so it is started again", async () => {
  const io = morning({ runs: [RUN], manifest: stateResponse("2026-10-14 06:06", FAILED) });
  assert.equal(await check(20, io), "dispatch_accepted");
});

for (const [name, options] of [
  ["the message may have reached the mail server", { runs: [RUN], jobs: steps("skipped") }],
  ["it may have, and the cancelled run could not say", { runs: [{ ...RUN, conclusion: "cancelled" }], jobs: steps("skipped") }],
  ["it may have, whatever main says", { runs: [RUN], jobs: steps("skipped"), manifest: stateResponse("2026-10-14 06:06", FAILED) }],
  ["the proof was cut short", { runs: [RUN], jobs: steps("cancelled") }],
  ["the job has no steps", { runs: [RUN], jobs: [{ name: "send-report", status: "completed" }] }],
  ["a machine was lost", { runs: [{ ...RUN, conclusion: "cancelled" }], jobs: steps("", { conclusion: "cancelled", steps: [] }) }],
  ["a failed run lists no job", { runs: [RUN], jobs: [] }],
  ["the run succeeded", { runs: [{ ...RUN, conclusion: "success" }] }],
  ["the run timed out", { runs: [{ ...RUN, conclusion: "timed_out" }] }],
  ["the run was re-run by hand", { runs: [{ ...RUN, run_attempt: 2 }] }],
  ["one of two runs is unclear", { runs: [RUN, { ...RUN, conclusion: "success" }] }],
  ["a failed manifest has no run behind it", { manifest: stateResponse("2026-10-14 06:06", FAILED) }],
  ["the mail was skipped on purpose", { manifest: stateResponse("2026-10-14 06:06", { attempted: false, success: false }) }],
  ["a receipt exists beside a failed manifest", { runs: [RUN], manifest: stateResponse("2026-10-14 06:06", FAILED),
    receipt: stateResponse("2026-10-14 05:20") }],
]) {
  test(`no second mail when ${name}`, async () => {
    const io = morning(options);
    assert.match(await check(20, io), /^(already_started_today|state_already_today)$/);
    assert.equal(io.calls.filter(c => c.options.method === "POST").length, 0);
  });
}

test("a delivered morning costs one read per later slot", async () => {
  const io = morning({ runs: [{ ...RUN, conclusion: "success" }] });
  for (const minutes of [20, 40, 60, 80]) assert.equal(await check(minutes, io), "already_started_today");
  assert.equal(io.calls.length, 4);
});

test("a lost dispatch response is settled by the next slot, never by a blind retry", async () => {
  const db = storage();
  const lost = fixture((url, options) => { if (options.method === "POST") throw new Error("network timeout"); });
  await assert.rejects(check(0, lost, db));
  assert.equal(await check(20, morning({ runs: [{ ...RUN, status: "in_progress", conclusion: null }] }), db), "already_started_today");
  assert.equal(await check(40, morning(), db), "dispatch_accepted");
});

test(`at most ${MAX_ATTEMPTS} reports are started in one morning`, async () => {
  const db = storage();
  const answers = [];
  for (const [i, minutes] of [0, 20, 40, 60, 80].entries()) {
    answers.push(await check(minutes, morning({ runs: Array(Math.min(i, 2)).fill(RUN) }), db));
  }
  assert.deepEqual(answers, [...Array(3).fill("dispatch_accepted"), "attempts_exhausted", "attempts_exhausted"]);
  assert.equal(await check(20, morning({ runs: Array(3).fill(RUN) })), "attempts_exhausted");
});

test("the proof step runs only when the report left no mark", async () => {
  const yml = (await readFile(new URL("../../.github/workflows/morning-report-b.yml", import.meta.url), "utf8")).replaceAll("\r", "");
  assert.equal(yml.split(`- name: ${UNSENT_STEP}\n`).length, 2);
  assert.ok(yml.includes(`- name: ${UNSENT_STEP}\n        if: \${{ always() && steps.mail.outputs.untouched == 'true'`));
  assert.ok(yml.includes('MAIL_STARTED_MARK=$RUNNER_TEMP/mail_started"') && yml.includes('[ ! -e "$RUNNER_TEMP/mail_started" ]'));
  assert.ok(yml.indexOf("MAIL_STARTED_MARK=") < yml.indexOf("- name: Run morning report"));
  assert.match(yml, /\n  send-report:\n/);
});
