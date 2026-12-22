'use strict';
// node test.js — mock Coolify API + local app fixture over real HTTP on 127.0.0.1, fake clock.
const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');

const TOKEN = 'cftok_FixtureValue123';
const NEW = 'a1b2c3d4e5f60718293a4b5c6d7e8f9012345678';
const OLD = '0000111122223333444455556666777788889999';
const APP = 'appuuid0001';
const DEP = 'dep0000000a';

process.env.DW_STATE_DIR = fs.mkdtempSync(path.join(os.tmpdir(), 'dw-'));
const core = require('./core');
const { main } = require('./watch');
const { httpOutcome, makeVerify } = require('./verify');

const servers = [];
function listen(handler) {
  return new Promise((resolve) => {
    const s = http.createServer(handler).listen(0, '127.0.0.1', () => { servers.push(s); resolve(s); });
  });
}
const base = (s) => `http://127.0.0.1:${s.address().port}`;
test.after(() => servers.forEach((s) => s.close()));
test.beforeEach(() => { for (const f of fs.readdirSync(process.env.DW_STATE_DIR)) fs.rmSync(path.join(process.env.DW_STATE_DIR, f)); });

// Coolify mock: one `steps` entry is consumed per poll; the last entry repeats.
async function coolifyMock(steps, newer) {
  const seen = { auth: [], polls: 0 };
  const s = await listen((req, res) => {
    seen.auth.push(req.headers.authorization);
    if (!req.url.startsWith(`/api/v1/deployments/applications/${APP}`)) { res.writeHead(404); return res.end(); }
    const cur = steps.length > 1 ? steps.shift() : steps[0];
    seen.polls++;
    if (cur.http === 'drop') return req.socket.destroy();
    if (cur.http) { res.writeHead(cur.http, cur.headers || {}); return res.end('{"message":"nope"}'); }
    const list = [{ id: 10, deployment_uuid: DEP, status: cur.status, commit: NEW,
      logs: `building... COOLIFY_TOKEN=${TOKEN}`, configuration_snapshot: { DB_PASSWORD: 'hunter2hunter2' } }];
    if (newer) list.unshift({ id: 11, deployment_uuid: 'dep0000000b', status: newer, commit: OLD, logs: '' });
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ count: list.length, deployments: list }));
  });
  return { seen, url: base(s) };
}

// The app under verification.
async function appMock({ revision = NEW } = {}) {
  const seen = { hits: 0 };
  const s = await listen((req, res) => {
    seen.hits++;
    if (req.url === '/version.json') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(JSON.stringify(revision ? { commit: revision } : { ok: true }));
    }
    res.writeHead(200);
    res.end('<h1>Welcome</h1>');
  });
  return { seen, url: base(s) };
}

async function setup(steps, { newer, app: appOpts, edit } = {}) {
  const api = await coolifyMock(steps, newer);
  const app = await appMock(appOpts);
  const cfg = {
    project: 'fixture', environment: 'test',
    provider: { type: 'coolify', baseUrl: api.url, appUuid: APP, tokenEnv: 'COOLIFY_TOKEN', allowInsecureHttp: new URL(api.url).host },
    poll: { intervalSec: 150, maxIntervalSec: 600, deadlineMin: 30 },
    verify: { retries: 1, retryDelaySec: 1 },
    checks: [
      { name: 'home', type: 'http', url: `${app.url}/`, expectContains: 'Welcome' },
      { name: 'version', type: 'revision', url: `${app.url}/version.json`, jsonPath: 'commit' },
    ],
  };
  if (edit) edit(cfg);
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'dwcfg-')), 'deployment-watch.json');
  fs.writeFileSync(file, JSON.stringify(cfg));
  return { api, app, cfg: file };
}

function clock() {
  let t = Date.parse('2026-10-18T12:00:00Z');
  const sleeps = [];
  return { now: () => t, sleep: async (ms) => { sleeps.push(ms); t += ms; }, sleeps };
}

async function watch(argv, deps = {}) {
  const out = [];
  const orig = [console.log, console.error];
  console.log = console.error = (...a) => out.push(a.join(' '));
  try {
    const code = await main(argv, { env: { COOLIFY_TOKEN: TOKEN }, ...clock(), ...deps });
    return { code, out: out.join('\n') };
  } finally {
    [console.log, console.error] = orig;
  }
}
const state = () => core.load(`coolify-${DEP}`);
const attach = (cfg, ...extra) => watch(['attach', '--deployment', DEP, '--config', cfg, ...extra]);

test('successful deployment with matching live revision is verified', async () => {
  const { api, app, cfg } = await setup([{ status: 'queued' }, { status: 'in_progress' }, { status: 'finished' }]);
  const { code, out } = await attach(cfg);
  assert.equal(code, 0, out);
  const st = state();
  assert.equal(st.verdict, 'verified');
  assert.equal(st.status, 'succeeded');
  assert.equal(st.expectedRevision, NEW);
  assert.ok(st.results.every((r) => r.outcome === 'pass'));
  assert.ok(app.seen.hits >= 2);
  assert.ok(api.seen.auth.every((a) => a === `Bearer ${TOKEN}`));
});

test('failed run reports failed and runs no checks', async () => {
  const { app, cfg } = await setup([{ status: 'in_progress' }, { status: 'failed' }]);
  assert.equal((await attach(cfg)).code, 1);
  assert.equal(state().verdict, 'failed');
  assert.equal(app.seen.hits, 0);
});

test('canceled run reports canceled', async () => {
  const { cfg } = await setup([{ status: 'cancelled-by-user' }]);
  assert.equal((await attach(cfg)).code, 1);
  assert.equal(state().verdict, 'canceled');
});

test('unknown provider status keeps polling as unknown', async () => {
  const { cfg } = await setup([{ status: 'some-new-status' }, { status: 'finished' }]);
  assert.equal((await attach(cfg)).code, 0);
  assert.ok(state().history.some((h) => /unknown \(some-new-status\)/.test(h.msg)));
});

test('stale healthy release: HTTP 200 serving the old revision fails verification', async () => {
  const { cfg } = await setup([{ status: 'finished' }], { app: { revision: OLD } });
  assert.equal((await attach(cfg)).code, 1);
  const st = state();
  assert.equal(st.verdict, 'verification-failed');
  assert.equal(st.results.find((r) => r.name === 'home').outcome, 'pass');
  const v = st.results.find((r) => r.name === 'version');
  assert.equal(v.outcome, 'wrong-revision');
  assert.equal(v.attempts, 2); // bounded retry
});

test('HTTP-only checks pass but cannot prove the release: verified-with-limitations', async () => {
  const { cfg } = await setup([{ status: 'finished' }], { edit: (c) => { c.checks = [c.checks[0]]; } });
  assert.equal((await attach(cfg)).code, 3);
  const st = state();
  assert.equal(st.verdict, 'verified-with-limitations');
  assert.ok(st.limitations.some((l) => /cannot prove/.test(l)));
});

test('missing revision evidence is reported as such, never as a pass', async () => {
  const { cfg } = await setup([{ status: 'finished' }], { app: { revision: null } });
  await attach(cfg);
  assert.equal(state().results.find((r) => r.name === 'version').outcome, 'missing-revision');
  assert.equal(state().verdict, 'verification-failed');
});

test('--revision that differs from what the provider is building refuses to attach', async () => {
  const { cfg } = await setup([{ status: 'in_progress' }]);
  const { code, out } = await attach(cfg, '--revision', OLD);
  assert.equal(code, 64);
  assert.match(out, /refusing to attach/);
  assert.throws(state);
});

test('deadline expiry is incomplete, not failed', async () => {
  const { cfg } = await setup([{ status: 'in_progress' }]);
  assert.equal((await attach(cfg, '--deadline-min', '10')).code, 2);
  const st = state();
  assert.equal(st.verdict, 'incomplete');
  assert.equal(st.status, 'timed_out');
  assert.match(st.summary, /does NOT mean the deployment failed/);
});

test('transient server and network errors back off and recover', async () => {
  const { cfg } = await setup([{ status: 'queued' }, { http: 502 }, { http: 'drop' }, { status: 'finished' }]);
  const c = clock();
  assert.equal((await watch(['attach', '--deployment', DEP, '--config', cfg], c)).code, 0);
  assert.deepEqual(c.sleeps.slice(0, 3), [150000, 300000]); // attach polled 'queued'; then backoff doubles per consecutive error
  assert.ok(state().history.some((h) => /server talking to coolify/.test(h.msg)));
  assert.ok(state().history.some((h) => /network talking to coolify/.test(h.msg)));
});

test('rate limit honors Retry-After', async () => {
  const { cfg } = await setup([{ status: 'queued' }, { http: 429, headers: { 'Retry-After': '42' } }, { status: 'finished' }]);
  const c = clock();
  assert.equal((await watch(['attach', '--deployment', DEP, '--config', cfg], c)).code, 0);
  assert.equal(c.sleeps[0], 42000);
});

test('expired credentials stop monitoring as incomplete', async () => {
  const { cfg } = await setup([{ status: 'queued' }, { http: 401 }]);
  assert.equal((await attach(cfg)).code, 2);
  assert.match(state().summary, /credentials/);
});

test('concurrent deployment: a newer live deployment supersedes ours and skips checks', async () => {
  const { app, cfg } = await setup([{ status: 'in_progress' }, { status: 'finished' }], { newer: 'queued' });
  assert.equal((await attach(cfg)).code, 2);
  assert.equal(state().verdict, 'superseded');
  assert.equal(state().supersededBy, 'dep0000000b');
  assert.equal(app.seen.hits, 0);
});

test('a newer deployment that failed does not supersede ours', async () => {
  const { cfg } = await setup([{ status: 'finished' }], { newer: 'failed' });
  assert.equal((await attach(cfg)).code, 0);
});

test('a watch already running in a live process cannot be run twice', async () => {
  const { cfg } = await setup([{ status: 'in_progress' }]);
  await attach(cfg, '--no-run');
  const st = state();
  st.pid = process.ppid; // a live process that is not us
  core.save(st);
  const { code, out } = await watch(['resume', `coolify-${DEP}`]);
  assert.equal(code, 70);
  assert.match(out, /already running/);
});

test('restart/resume continues the same deployment and keeps the final verdict', async () => {
  const { api, cfg } = await setup([{ status: 'queued' }, { status: 'in_progress' }, { status: 'finished' }]);
  assert.equal((await attach(cfg, '--no-run')).code, 0);
  assert.equal(state().verdict, undefined);
  const r = await watch(['resume', `coolify-${DEP}`]); // new process: everything needed is in the state file
  assert.equal(r.code, 0, r.out);
  const polls = api.seen.polls;
  assert.equal((await watch(['resume', `coolify-${DEP}`])).code, 0);
  assert.equal(api.seen.polls, polls); // a finished watch is not re-polled
  assert.equal((await attach(cfg)).code, 64); // never silently re-attached
});

test('secrets never reach the state file or output', async () => {
  const { cfg } = await setup([{ status: 'finished' }]);
  const { out } = await attach(cfg);
  const raw = fs.readFileSync(path.join(process.env.DW_STATE_DIR, `coolify-${DEP}.json`), 'utf8');
  for (const s of [TOKEN, 'hunter2hunter2', 'building...', 'configuration_snapshot']) {
    assert.ok(!raw.includes(s), `state leaked ${s}`);
    assert.ok(!out.includes(s), `output leaked ${s}`);
  }
  core.registerSecret(TOKEN);
  assert.equal(core.clean(`Authorization: Bearer ${TOKEN}`), 'Authorization: Bearer [redacted]');
  assert.equal(core.clean(`see ${TOKEN} here`), 'see [redacted] here');
  assert.equal(core.clean('password=abc123 token: zzz'), 'password=[redacted] token: [redacted]');
  const pem = (w) => `-----${w} OPENSSH ${'PRIVATE'} KEY-----`;
  assert.equal(core.clean(`x ${pem('BEGIN')}\nAAAA\n${pem('END')} y`), 'x [redacted private key] y');
});

test('plain-HTTP provider is refused without an exact-host opt-in', async () => {
  const { api, cfg } = await setup([{ status: 'finished' }], { edit: (c) => { c.provider.allowInsecureHttp = 'other-host:8000'; } });
  const { code, out } = await attach(cfg);
  assert.equal(code, 64);
  assert.match(out, /refusing to send the Coolify token/);
  assert.equal(api.seen.polls, 0);
});

test('unsupported providers are rejected, not faked', async () => {
  const { cfg } = await setup([{ status: 'finished' }], { edit: (c) => { c.provider.type = 'github-actions'; } });
  const { code, out } = await attach(cfg);
  assert.equal(code, 64);
  assert.match(out, /not supported/);
});

test('HTTP outcomes are distinct: redirect, auth, unhealthy, unreachable', async () => {
  const mk = (status, headers = {}) => ({ res: { status, headers: new Headers(headers) }, body: '' });
  const c = { url: 'https://app.example/' };
  const redir = httpOutcome(c, mk(302, { location: 'https://login.example/sso?x=1' }));
  assert.equal(redir.outcome, 'redirect');
  assert.equal(redir.detail, 'redirects to login.example/sso');
  assert.equal(httpOutcome(c, mk(401)).outcome, 'auth');
  assert.equal(httpOutcome(c, mk(503)).outcome, 'unhealthy');
  const [r] = await makeVerify({ sleep: async () => {} })([{ name: 'dead', type: 'http', url: 'http://127.0.0.1:1/', timeoutMs: 2000 }], { verify: { retries: 0 } });
  assert.equal(r.outcome, 'unreachable');
});

test('ssh container check: exact labels, image-tag revision, health, host key', async () => {
  const calls = [];
  const fake = (result) => async (args) => { calls.push(args); return result; };
  const check = { name: 'ctr', type: 'ssh-container', host: 'deploy@203.0.113.10', labels: { 'coolify.name': APP } };
  const st = { expectedRevision: NEW, verify: { retries: 0 } };
  const run = async (r, c = check) => (await makeVerify({ exec: fake(r), sleep: async () => {} })([c], st))[0];

  const ok = await run({ code: 0, stdout: `abc123 ${APP}:${NEW} running Up 2 minutes (healthy)\n`, stderr: '' });
  assert.equal(ok.outcome, 'pass');
  assert.equal(ok.revisionMatched, true);
  assert.ok(calls[0].includes('BatchMode=yes'));
  assert.ok(!calls[0].some((a) => /StrictHostKeyChecking/.test(a)));
  assert.match(calls[0].at(-1), new RegExp(`--filter label=coolify.name=${APP}`));

  assert.equal((await run({ code: 0, stdout: `abc ${APP}:${OLD} running Up 3 days (healthy)\n`, stderr: '' })).outcome, 'wrong-revision');
  assert.equal((await run({ code: 0, stdout: `abc ${APP}:${NEW} running Up 1 minute (unhealthy)\n`, stderr: '' })).outcome, 'unhealthy');
  assert.equal((await run({ code: 0, stdout: '', stderr: '' })).outcome, 'not-running');
  assert.equal((await run({ code: 255, stdout: '', stderr: 'Host key verification failed.' })).outcome, 'host-key');
  assert.equal((await run({ code: 255, stdout: '', stderr: 'Permission denied (publickey).' })).outcome, 'auth');
  assert.equal((await run({ code: 0, stdout: '' }, { ...check, host: 'x; rm -rf /' })).outcome, 'config');
  assert.equal((await run({ code: 0, stdout: '' }, { ...check, labels: { 'coolify.name': '$(id)' } })).outcome, 'config');
});
