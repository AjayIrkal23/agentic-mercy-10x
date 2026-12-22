'use strict';
// Shared monitoring model: provider-neutral states, the poll loop, verdicts and sanitized state.
const fs = require('fs');
const os = require('os');
const path = require('path');

const STATES = ['queued', 'running', 'succeeded', 'failed', 'canceled', 'skipped', 'timed_out', 'unknown'];
const TERMINAL = new Set(['succeeded', 'failed', 'canceled', 'skipped']);
const EXIT = { skipped: 2, verified: 0, 'verified-with-limitations': 3, failed: 1, canceled: 1, 'verification-failed': 1, incomplete: 2, superseded: 2 };

// ---- redaction: every string that reaches disk or stdout goes through clean() ----
const SECRETS = new Set();
function registerSecret(s) { if (s && String(s).length >= 6) SECRETS.add(String(s)); }
function clean(text, max = 300) {
  let s = String(text ?? '');
  for (const v of SECRETS) s = s.split(v).join('[redacted]');
  s = s
    .replace(/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)/g, '[redacted private key]')
    .replace(/\b(Bearer|Basic|token)\s+[A-Za-z0-9._~+/=|-]{8,}/gi, '$1 [redacted]')
    .replace(/\b(authorization|token|secret|password|passwd|api[_-]?key|access[_-]?key)(["']?\s*[:=]\s*["']?)(?!Bearer |Basic |token |\[redacted)[^\s"',&]+/gi, '$1$2[redacted]');
  return s.length > max ? s.slice(0, max) + '…' : s;
}

// ---- revisions ----
const isSha = (v) => typeof v === 'string' && /^[0-9a-f]{7,40}$/i.test(v);
const sameRev = (a, b) => isSha(a) && isSha(b) && (a.toLowerCase().startsWith(b.toLowerCase()) || b.toLowerCase().startsWith(a.toLowerCase()));

// ---- state files: ~/.claude/state/deployment-watch/<id>.json, written atomically ----
const stateDir = () => process.env.DW_STATE_DIR || path.join(process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude'), 'state', 'deployment-watch');
const stateFile = (id) => {
  if (!/^[a-z0-9_-]+$/i.test(id)) throw new Error(`invalid watch id: ${clean(id, 60)}`);
  return path.join(stateDir(), `${id}.json`);
};
function save(st) {
  fs.mkdirSync(stateDir(), { recursive: true });
  const f = stateFile(st.id);
  fs.writeFileSync(f + '.tmp', JSON.stringify(st, null, 2));
  fs.renameSync(f + '.tmp', f);
}
function load(id) {
  const f = stateFile(id);
  if (!fs.existsSync(f)) throw new Error(`no watch named ${id} (looked in ${stateDir()})`);
  return JSON.parse(fs.readFileSync(f, 'utf8'));
}
function list() {
  if (!fs.existsSync(stateDir())) return [];
  return fs.readdirSync(stateDir()).filter((f) => f.endsWith('.json')).map((f) => JSON.parse(fs.readFileSync(path.join(stateDir(), f), 'utf8')));
}
function alive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

function note(st, msg, now) {
  const line = { at: new Date(now()).toISOString(), msg: clean(msg) };
  st.history = [...(st.history || []), line].slice(-40);
  return line;
}

function verdictFrom(results) {
  if (results.some((r) => r.required && r.outcome !== 'pass')) return 'verification-failed';
  if (results.some((r) => r.outcome === 'pass' && r.revisionMatched)) return 'verified';
  return 'verified-with-limitations';
}

// The loop. Never mutates infrastructure: adapter.poll and verify() are read-only by contract.
async function run(st, { adapter, verify, now = Date.now, sleep, log = () => {} }) {
  if (st.verdict) return st;
  if (st.pid && st.pid !== process.pid && alive(st.pid)) throw new Error(`watch ${st.id} is already running in pid ${st.pid}`);
  // ponytail: pid liveness lock; a reused pid after a crash needs a manual `resume --force`.
  st.pid = process.pid;
  save(st);
  const say = (m) => log(note(st, m, now));
  const finish = (verdict, summary) => {
    st.verdict = verdict;
    st.summary = clean(summary, 600);
    st.finishedAt = new Date(now()).toISOString();
    st.pid = null;
    say(`${verdict}: ${summary}`);
    save(st);
    return st;
  };
  const deadline = Date.parse(st.deadlineAt);
  const { intervalMs, maxIntervalMs, stuckAfterMs } = st.poll;
  let delay = 0;
  let errors = 0;

  for (;;) {
    if (delay) await sleep(Math.max(0, Math.min(delay, deadline - now())));
    if (now() >= deadline) {
      st.status = TERMINAL.has(st.status) ? st.status : 'timed_out';
      return finish('incomplete', `monitoring deadline reached (provider status "${st.lastProviderState || 'unknown'}"). Verification is incomplete; this does NOT mean the deployment failed.`);
    }

    let r;
    try {
      r = await adapter.poll(st);
      errors = 0;
    } catch (e) {
      if (e.kind === 'auth') return finish('incomplete', `provider rejected the credentials (${e.message}); they may be expired. Deployment state unknown.`);
      if (e.kind === 'mismatch') return finish('incomplete', `provider returned a different deployment than the one attached (${e.message}); refusing to continue.`);
      errors++;
      delay = e.retryAfterMs != null ? Math.max(e.retryAfterMs, 1000) : Math.min(intervalMs * 2 ** (errors - 1), maxIntervalMs);
      say(`${e.kind || 'error'} talking to ${st.provider}: ${e.message}; retry in ${Math.round(delay / 1000)}s (${errors} in a row)`);
      save(st);
      continue;
    }

    if (r.state !== st.lastProviderState) say(`provider status: ${r.state} (${r.rawStatus})`);
    st.lastProviderState = st.status = r.state;
    if (r.commit) st.providerRevision = r.commit;
    if (r.supersededBy && st.supersededBy !== r.supersededBy) say(`newer deployment ${r.supersededBy} exists for this app`);
    st.supersededBy = r.supersededBy || null;
    save(st);

    if (!TERMINAL.has(r.state)) {
      const ssh = st.checks.find((c) => c.type === 'ssh-container');
      if (stuckAfterMs && !st.stuckChecked && ssh && now() - Date.parse(st.startedAt) >= stuckAfterMs) {
        st.stuckChecked = true;
        const [d] = await verify([ssh], st, { retries: 0 });
        say(`still ${r.state} after ${Math.round(stuckAfterMs / 60000)} min; diagnostic container check: ${d.outcome}${d.detail ? ` (${d.detail})` : ''}. Informational only; the provider status may be stuck.`);
      }
      delay = intervalMs;
      continue;
    }
    if (r.state === 'failed') return finish('failed', `provider reports deployment ${st.deploymentId} failed. Nothing was retried or rolled back.`);
    if (r.state === 'canceled') return finish('canceled', `provider reports deployment ${st.deploymentId} was canceled.`);
    if (r.state === 'skipped') return finish('skipped', `Coolify skipped deployment ${st.deploymentId}: nothing was built and the previous release is still live. A forced deploy builds the same commit again.`);
    if (st.supersededBy) return finish('superseded', `deployment ${st.deploymentId} succeeded but newer deployment ${st.supersededBy} is queued/running/finished; live checks could reflect it, so verification was skipped. Attach to ${st.supersededBy} explicitly if that is the one you mean.`);

    say(`provider reports success; running ${st.checks.length} verification check(s)`);
    st.results = await verify(st.checks, st);
    save(st);
    const verdict = verdictFrom(st.results);
    const bad = st.results.filter((x) => x.outcome !== 'pass').map((x) => `${x.name}=${x.outcome}`);
    const summary = {
      verified: `all required checks pass and the live app reports revision ${st.expectedRevision}.`,
      'verified-with-limitations': `required checks pass, but no check tied the live app to revision ${st.expectedRevision || '(unknown)'}. An HTTP 200 may be the previous release.`,
      'verification-failed': `provider succeeded but checks failed: ${bad.join(', ')}.`,
    }[verdict];
    return finish(verdict, summary + (verdict !== 'verification-failed' && bad.length ? ` Optional checks not passing: ${bad.join(', ')}.` : ''));
  }
}

module.exports = { STATES, TERMINAL, EXIT, clean, registerSecret, isSha, sameRev, save, load, list, alive, stateDir, run, verdictFrom };
