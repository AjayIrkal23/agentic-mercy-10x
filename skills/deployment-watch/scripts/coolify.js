'use strict';
// Coolify v4 adapter. Read-only: GET /api/v1/deployments/... only. Never calls /deploy.
const fs = require('fs');
const os = require('os');
const { registerSecret, clean } = require('./core');

const MAP = { queued: 'queued', in_progress: 'running', finished: 'succeeded', failed: 'failed', 'cancelled-by-user': 'canceled', skipped: 'skipped' };
const LIVE = new Set(['queued', 'in_progress', 'finished']); // a newer deployment in these states supersedes ours

const ID = /^[a-z0-9]{6,64}$/i;

function err(kind, message, retryAfterMs) {
  return Object.assign(new Error(message), { kind, retryAfterMs });
}

function retryAfter(h, now) {
  if (!h) return undefined;
  if (/^\d+$/.test(h)) return Number(h) * 1000;
  const t = Date.parse(h);
  return Number.isNaN(t) ? undefined : Math.max(0, t - now());
}

// Token comes from an env var or an existing dotenv-style credential file. Never stored.
function readToken(p, env) {
  const name = p.tokenEnv || 'COOLIFY_TOKEN';
  if (env[name]) return env[name];
  if (p.tokenFile) {
    const file = p.tokenFile.replace(/^~(?=$|[\\/])/, os.homedir());
    const line = fs.existsSync(file) && fs.readFileSync(file, 'utf8').split(/\r?\n/).find((l) => l.startsWith(`${name}=`));
    if (line) return line.slice(name.length + 1).trim().replace(/^["']|["']$/g, '');
  }
  throw err('config', `Coolify token not found: set env ${name}${p.tokenFile ? ` or add ${name}= to ${p.tokenFile}` : ''}`);
}

function create(p, { fetch = globalThis.fetch, env = process.env, now = Date.now } = {}) {
  const base = new URL(p.baseUrl);
  if (base.protocol !== 'https:') {
    if (base.protocol !== 'http:' || p.allowInsecureHttp !== base.host) {
      throw err('config', `refusing to send the Coolify token over ${base.protocol}//${base.host}. Use https, or set provider.allowInsecureHttp to "${base.host}" in the project config to accept plain HTTP for exactly this host.`);
    }
  }
  if (!ID.test(p.appUuid || '')) throw err('config', 'provider.appUuid must be the Coolify application UUID');
  const token = readToken(p, env);
  registerSecret(token);
  const insecure = base.protocol === 'http:';

  async function get(pathname) {
    let res;
    try {
      res = await fetch(new URL(pathname, base), {
        headers: { Authorization: `Bearer ${token}`, Accept: 'application/json', 'User-Agent': 'claude-deployment-watch' },
        redirect: 'error',
        signal: AbortSignal.timeout(p.requestTimeoutMs || 30000),
      });
    } catch (e) {
      throw err('network', clean(e.cause?.code || e.name || e.message, 80));
    }
    if (res.status === 401 || res.status === 403) throw err('auth', `HTTP ${res.status}`);
    if (res.status === 404) throw err('notfound', 'HTTP 404');
    if (res.status === 429) throw err('ratelimit', 'HTTP 429', retryAfter(res.headers.get('retry-after'), now));
    if (!res.ok) throw err('server', `HTTP ${res.status}`);
    try { return await res.json(); } catch { throw err('server', 'response was not JSON'); }
  }

  // Keep only these fields. Coolify responses also carry `logs` and `configuration_snapshot`,
  // which can contain build output and env values, so they are dropped here and never stored.
  const pick = (d) => ({ id: d.deployment_uuid, seq: Number(d.id), status: d.status, commit: d.commit || null });

  return {
    name: 'coolify',
    insecure,
    async poll(st) {
      if (!ID.test(st.deploymentId || '')) throw err('config', 'invalid deployment id');
      const body = await get(`/api/v1/deployments/applications/${encodeURIComponent(p.appUuid)}?take=20`);
      const all = (Array.isArray(body) ? body : body.deployments || []).map(pick);
      let mine = all.find((d) => d.id === st.deploymentId);
      const listed = Boolean(mine);
      if (!mine) {
        const one = pick(await get(`/api/v1/deployments/${encodeURIComponent(st.deploymentId)}`));
        if (one.id !== st.deploymentId) throw err('mismatch', `asked for ${st.deploymentId}, got ${one.id}`);
        mine = one;
      }
      const newer = all.filter((d) => d.seq > mine.seq && LIVE.has(d.status)).sort((a, b) => a.seq - b.seq)[0];
      return { state: MAP[mine.status] || 'unknown', rawStatus: clean(mine.status, 40), commit: mine.commit, supersededBy: newer ? newer.id : null, listed };
    },
  };
}

module.exports = { create, MAP };
