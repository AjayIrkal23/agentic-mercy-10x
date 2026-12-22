'use strict';
// Read-only verification checks: http, revision, ssh-container. Response bodies are inspected
// in memory and never stored; results carry an outcome, a status code and a short clean detail.
const { execFile } = require('child_process');
const { clean, isSha, sameRev } = require('./core');

const RETRYABLE = new Set(['unreachable', 'unhealthy', 'fail', 'wrong-revision', 'starting', 'not-running']);
const SAFE = /^[A-Za-z0-9][A-Za-z0-9._:\/@=-]*$/; // ssh host and docker label filters; no shell metacharacters

function netOutcome(e) {
  const code = String(e.cause?.code || e.code || e.name || '');
  if (/CERT|TLS|SSL|SELF_SIGNED|UNABLE_TO_VERIFY/i.test(code)) return { outcome: 'tls', detail: `TLS error ${code}` };
  return { outcome: 'unreachable', detail: code || 'request failed' };
}

async function fetchOnce(check, fetch) {
  try {
    const res = await fetch(check.url, {
      redirect: 'manual', // a redirect is its own outcome, never silently followed to another host
      headers: { 'User-Agent': 'claude-deployment-watch', 'Cache-Control': 'no-cache' },
      signal: AbortSignal.timeout(check.timeoutMs || 15000),
    });
    const body = await res.text();
    return { res, body: body.slice(0, 1_000_000) };
  } catch (e) {
    return { error: netOutcome(e) };
  }
}

function httpOutcome(check, { res, body, error }) {
  if (error) return error;
  const s = res.status;
  const want = check.expectStatus || 200;
  if (s === want) {
    if (check.expectContains && !body.includes(check.expectContains)) return { outcome: 'fail', status: s, detail: 'expected text not found in response' };
    return { outcome: 'pass', status: s };
  }
  if (s >= 300 && s < 400) {
    let to = res.headers.get('location') || '';
    try { const u = new URL(to, check.url); to = `${u.host}${u.pathname}`; } catch {}
    return { outcome: 'redirect', status: s, detail: `redirects to ${to}` };
  }
  if (s === 401 || s === 403) return { outcome: 'auth', status: s, detail: 'authentication required or forbidden' };
  if (s >= 500) return { outcome: 'unhealthy', status: s, detail: `server error ${s}` };
  return { outcome: 'fail', status: s, detail: `expected ${want}, got ${s}` };
}

function dig(obj, dotted) {
  return dotted.split('.').reduce((o, k) => (o == null ? undefined : o[k]), obj);
}

async function revisionCheck(check, expected, fetch) {
  const got = await fetchOnce(check, fetch);
  const base = httpOutcome({ ...check, expectContains: undefined }, got);
  if (base.outcome !== 'pass') return base;
  if (!isSha(expected)) return { outcome: 'missing-revision', status: base.status, detail: 'no expected revision recorded to compare against' };
  let found;
  if (check.jsonPath) {
    try { found = dig(JSON.parse(got.body), check.jsonPath); } catch { return { outcome: 'missing-revision', status: base.status, detail: 'response is not JSON' }; }
  } else {
    found = (got.body.match(/\b[0-9a-f]{7,40}\b/gi) || []).find((x) => sameRev(x, expected)) || (got.body.match(/\b[0-9a-f]{40}\b/i) || [])[0];
  }
  if (found == null || found === '') return { outcome: 'missing-revision', status: base.status, detail: 'no revision found in response' };
  if (!isSha(String(found))) return { outcome: 'missing-revision', status: base.status, detail: 'revision field is not a commit SHA' };
  if (!sameRev(String(found), expected)) return { outcome: 'wrong-revision', status: base.status, detail: `live ${String(found).slice(0, 12)}, expected ${expected.slice(0, 12)}`, found: String(found).slice(0, 40) };
  return { outcome: 'pass', status: base.status, revisionMatched: true, found: String(found).slice(0, 40) };
}

function runSsh(args, timeoutMs) {
  return new Promise((resolve) => {
    execFile('ssh', args, { timeout: timeoutMs, windowsHide: true, maxBuffer: 1 << 20 }, (e, stdout, stderr) => {
      resolve({ code: e ? (typeof e.code === 'number' ? e.code : 255) : 0, stdout: String(stdout), stderr: String(stderr) });
    });
  });
}

// Selects containers by exact labels (e.g. coolify.name=<app uuid>), never by loose name match.
// Coolify tags images <app uuid>:<commit sha>, so the tag is revision evidence.
async function sshContainerCheck(check, expected, exec) {
  const labels = Object.entries(check.labels || {});
  if (!SAFE.test(check.host || '') || !labels.length || labels.some(([k, v]) => !SAFE.test(`${k}=${v}`))) {
    return { outcome: 'config', detail: 'ssh-container needs a plain host and at least one label=value without shell metacharacters' };
  }
  const filters = labels.map(([k, v]) => `--filter label=${k}=${v}`).join(' ');
  const remote = `docker ps --no-trunc ${filters} --format '{{.ID}} {{.Image}} {{.State}} {{.Status}}'`;
  const timeoutMs = check.timeoutMs || 30000;
  const args = ['-o', 'BatchMode=yes', '-o', `ConnectTimeout=${Math.ceil(timeoutMs / 1000)}`, check.host, remote];
  const r = await exec(args, timeoutMs);
  if (r.code !== 0) {
    const msg = clean(r.stderr.split(/\r?\n/).find(Boolean) || `exit ${r.code}`, 160);
    if (/host key verification failed|REMOTE HOST IDENTIFICATION HAS CHANGED/i.test(r.stderr)) return { outcome: 'host-key', detail: msg };
    if (/permission denied/i.test(r.stderr)) return { outcome: 'auth', detail: msg };
    return { outcome: r.code === 255 ? 'unreachable' : 'fail', detail: msg };
  }
  const rows = r.stdout.split(/\r?\n/).filter(Boolean).map((l) => {
    const [id, image, state, ...status] = l.split(' ');
    return { id: id.slice(0, 12), tag: image.includes(':') ? image.split(':').pop() : '', state, status: status.join(' ') };
  });
  const running = rows.filter((c) => c.state === 'running');
  if (!running.length) return { outcome: 'not-running', detail: `${rows.length} matching container(s), none running` };
  const mine = running.filter((c) => sameRev(c.tag, expected || ''));
  if (!mine.length) {
    const tags = running.map((c) => c.tag.slice(0, 12)).join(', ');
    if (running.some((c) => isSha(c.tag)) && isSha(expected)) return { outcome: 'wrong-revision', detail: `running image tag(s) ${tags}, expected ${expected.slice(0, 12)}` };
    return { outcome: 'pass', revisionMatched: false, detail: `running, but image tag (${tags || 'none'}) cannot be tied to the expected revision` };
  }
  if (mine.some((c) => /\(unhealthy\)/.test(c.status))) return { outcome: 'unhealthy', detail: `container ${mine[0].id} reports unhealthy` };
  if (mine.every((c) => /health: starting/.test(c.status))) return { outcome: 'starting', detail: `container ${mine[0].id} health check still starting` };
  return { outcome: 'pass', revisionMatched: true, detail: `container ${mine[0].id} running image tag ${mine[0].tag.slice(0, 12)}`, found: mine[0].tag };
}

async function runCheck(check, expected, deps) {
  if (check.type === 'http') return httpOutcome(check, await fetchOnce(check, deps.fetch));
  if (check.type === 'revision') return revisionCheck(check, expected, deps.fetch);
  if (check.type === 'ssh-container') return sshContainerCheck(check, expected, deps.exec);
  return { outcome: 'config', detail: `unknown check type ${clean(check.type, 30)}` };
}

// Runs every check with bounded retries. Returns one sanitized result per check.
function makeVerify({ fetch = globalThis.fetch, exec = runSsh, sleep, retries = 3, retryDelayMs = 10000 } = {}) {
  return async function verify(checks, st, opts = {}) {
    const max = opts.retries ?? st.verify?.retries ?? retries;
    const delay = st.verify?.retryDelayMs ?? retryDelayMs;
    const out = [];
    for (const check of checks) {
      let r;
      for (let attempt = 0; ; attempt++) {
        r = await runCheck(check, st.expectedRevision, { fetch, exec });
        if (r.outcome === 'pass' || !RETRYABLE.has(r.outcome) || attempt >= max) { r.attempts = attempt + 1; break; }
        await sleep(delay);
      }
      out.push({ name: clean(check.name || check.type, 60), type: check.type, required: check.required !== false, ...r, detail: r.detail && clean(r.detail, 200) });
    }
    return out;
  };
}

module.exports = { makeVerify, runCheck, runSsh, httpOutcome };
