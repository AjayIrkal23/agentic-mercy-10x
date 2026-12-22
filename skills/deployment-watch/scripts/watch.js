#!/usr/bin/env node
'use strict';
// Deployment Watch CLI. Attaches to an existing deployment; never triggers, retries, cancels or rolls back.
const fs = require('fs');
const path = require('path');
const core = require('./core');
const coolify = require('./coolify');
const { makeVerify } = require('./verify');

const ADAPTERS = { coolify }; // GitHub Actions and Azure adapters are not implemented yet.
const CHECK_TYPES = new Set(['http', 'revision', 'ssh-container']);
const USAGE = `usage:
  node watch.js attach --deployment <id> [--revision <sha>] [--config <file>] [--deadline-min <n>] [--no-run]
  node watch.js resume <watch-id> [--extend-min <n>]
  node watch.js status [<watch-id>]`;

function args(argv) {
  const out = { _: [] };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith('--')) out._.push(a);
    else if (a === '--no-run' || a === '--force') out[a.slice(2)] = true;
    else out[a.slice(2)] = argv[++i];
  }
  return out;
}

function fail(msg) { const e = new Error(msg); e.usage = true; throw e; }

function loadConfig(file) {
  if (!fs.existsSync(file)) fail(`no config at ${file} (the deployment-watch skill shows one)`);
  const c = JSON.parse(fs.readFileSync(file, 'utf8'));
  const type = c.provider && c.provider.type;
  if (!ADAPTERS[type]) fail(`provider "${type}" is not supported. Supported: ${Object.keys(ADAPTERS).join(', ')}`);
  for (const ch of c.checks || []) if (!CHECK_TYPES.has(ch.type)) fail(`check "${ch.name}" has unknown type "${ch.type}"`);
  return c;
}

// Only non-secret provider settings are kept in state, so resume works from any directory.
const providerSettings = (p) => ({ type: p.type, baseUrl: p.baseUrl, appUuid: p.appUuid, tokenEnv: p.tokenEnv, tokenFile: p.tokenFile, allowInsecureHttp: p.allowInsecureHttp, requestTimeoutMs: p.requestTimeoutMs });

const ts = () => new Date().toTimeString().slice(0, 8);
const log = (line) => console.log(`[dw ${ts()}] ${line.msg}`);

function report(st) {
  const L = [];
  const row = (k, v) => L.push(`  ${k.padEnd(12)}${v}`);
  L.push(`Deployment Watch: ${st.id}`);
  row('project', `${st.project} / ${st.environment}`);
  row('deployment', `${st.deploymentId} (${st.provider} app ${st.providerConfig.appUuid})`);
  row('revision', `expected ${st.expectedRevision ? st.expectedRevision.slice(0, 12) : '(none)'} [${st.revisionSource}]; provider built ${st.providerRevision ? String(st.providerRevision).slice(0, 12) : '(unknown)'}`);
  row('provider', st.status);
  for (const r of st.results || []) row(r === st.results[0] ? 'checks' : '', `${r.required ? '' : '(optional) '}${r.name}: ${r.outcome}${r.status ? ` ${r.status}` : ''}${r.detail ? `, ${r.detail}` : ''}`);
  row('verdict', st.verdict || `in progress (deadline ${st.deadlineAt})`);
  if (st.summary) row('summary', st.summary);
  for (const l of st.limitations || []) row('limitation', l);
  return L.join('\n');
}

async function attach(o, deps) {
  if (!o.deployment) fail('attach needs --deployment <id>');
  const cfgFile = path.resolve(o.config || path.join('.claude', 'deployment-watch.json'));
  const cfg = loadConfig(cfgFile);
  const adapter = ADAPTERS[cfg.provider.type].create(cfg.provider, deps);
  const id = `${cfg.provider.type}-${o.deployment}`.toLowerCase();
  try { const old = core.load(id); fail(`already attached as ${id} (${old.verdict || 'in progress'}); use: node watch.js resume ${id}`); } catch (e) { if (e.usage) throw e; }

  const r = await adapter.poll({ deploymentId: o.deployment });
  if (!r.listed) fail(`deployment ${o.deployment} is not listed under app ${cfg.provider.appUuid}; refusing to attach`);

  const limitations = [];
  let expected = null;
  let source = 'none';
  if (o.revision) {
    if (!core.isSha(o.revision)) fail('--revision must be a commit SHA (7-40 hex chars)');
    if (core.isSha(r.commit) && !core.sameRev(r.commit, o.revision)) fail(`deployment ${o.deployment} is building ${r.commit.slice(0, 12)}, not ${o.revision.slice(0, 12)}; refusing to attach`);
    expected = o.revision.toLowerCase();
    source = 'user';
  } else if (core.isSha(r.commit)) {
    expected = r.commit.toLowerCase();
    source = 'provider';
  } else limitations.push('no expected revision: the provider reported none and --revision was not given');
  if (adapter.insecure) limitations.push(`provider API is plain HTTP (allowed for ${cfg.provider.allowInsecureHttp} by project config)`);
  if (!(cfg.checks || []).some((c) => c.type === 'revision' || c.type === 'ssh-container')) limitations.push('no revision or container check configured; a passing HTTP check cannot prove the new release is live');
  limitations.push('monitoring runs only while this process runs; nothing continues after it exits');

  const now = deps.now();
  const p = cfg.poll || {};
  const deadlineMin = Number(o['deadline-min'] || p.deadlineMin || 30);
  const st = {
    id,
    provider: cfg.provider.type,
    providerConfig: providerSettings(cfg.provider),
    project: cfg.project || path.basename(path.dirname(path.dirname(cfgFile))),
    environment: cfg.environment || 'production',
    deploymentId: o.deployment,
    expectedRevision: expected,
    revisionSource: source,
    providerRevision: r.commit,
    startedAt: new Date(now).toISOString(),
    deadlineAt: new Date(now + deadlineMin * 60000).toISOString(),
    poll: {
      intervalMs: Math.max(5, p.intervalSec || 20) * 1000,
      maxIntervalMs: Math.max(5, p.maxIntervalSec || 120) * 1000,
      stuckAfterMs: (p.stuckAfterMin ?? 10) * 60000,
    },
    verify: { retries: cfg.verify?.retries ?? 3, retryDelayMs: (cfg.verify?.retryDelaySec ?? 10) * 1000 },
    checks: cfg.checks || [],
    limitations,
    status: r.state,
    lastProviderState: r.state,
    history: [{ at: new Date(now).toISOString(), msg: core.clean(`attached; provider status: ${r.state} (${r.rawStatus})`) }],
  };
  core.save(st);
  console.log(`attached ${id}: ${r.state}, expected revision ${expected ? expected.slice(0, 12) : '(none)'}; resume with: node watch.js resume ${id}`);
  return o['no-run'] ? st : core.run(st, { adapter, verify: makeVerify(deps), ...deps, log });
}

async function resume(o, deps) {
  const st = core.load(o._[1] || fail('resume needs a watch id'));
  if (st.verdict) return st;
  if (o['extend-min']) st.deadlineAt = new Date(Math.max(Date.parse(st.deadlineAt), deps.now()) + Number(o['extend-min']) * 60000).toISOString();
  if (o.force) st.pid = null;
  const adapter = ADAPTERS[st.provider].create(st.providerConfig, deps);
  console.log(`resuming ${st.id} (deployment ${st.deploymentId}, last status ${st.status}, deadline ${st.deadlineAt})`);
  return core.run(st, { adapter, verify: makeVerify(deps), ...deps, log });
}

async function main(argv, deps = {}) {
  deps = { now: Date.now, sleep: (ms) => new Promise((r) => setTimeout(r, ms)), ...deps };
  const o = args(argv);
  try {
    if (o._[0] === 'status') {
      const all = o._[1] ? [core.load(o._[1])] : core.list();
      console.log(all.length ? all.map(report).join('\n\n') : 'no watches recorded');
      return 0;
    }
    const st = o._[0] === 'attach' ? await attach(o, deps) : o._[0] === 'resume' ? await resume(o, deps) : fail(USAGE);
    console.log('\n' + report(st));
    return st.verdict ? core.EXIT[st.verdict] : 0;
  } catch (e) {
    console.error(`deployment-watch: ${core.clean(e.message, 400)}`);
    return e.usage || e.kind === 'config' ? 64 : 70;
  }
}

if (require.main === module) main(process.argv.slice(2)).then((code) => { process.exitCode = code; });
module.exports = { main };
