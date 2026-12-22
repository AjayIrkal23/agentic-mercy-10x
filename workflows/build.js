export const meta = {
  name: 'build',
  description: 'Build a packages file: one worker per package does code, tests and docs, in waves that respect dependencies, file owners and free memory; then a fresh reader compares the code with the specification, one review reads the whole and all checks run once, each with one round of fixes',
  whenToUse: 'The packages file that the workflow spec or migrate leaves, or a plan with four or more independent packages. For less, start the workers directly. Args: {packages_file, spec?: the document it was made from, run?: only the folder of an earlier build, root?, notes?, waves?: [[ids]], max_parallel?}. The same run folder again builds only what is not done.',
  phases: [{ title: 'Read' }, { title: 'Build' }, { title: 'Compare' }, { title: 'Review' }, { title: 'Check' }],
}

// --- shared: the same text in every workflow (tests/test_workflows.py compares the copies) ---
const A = (() => {
  if (args && typeof args === 'object' && !Array.isArray(args)) return args
  if (typeof args !== 'string') return {}
  try { const v = JSON.parse(args); if (v && typeof v === 'object' && !Array.isArray(v)) return v } catch { /* plain words */ }
  return { task: args }
})()
const list = (v) => (Array.isArray(v) ? v : v ? [v] : []).map(String)
const quote = (s) => '"' + String(s).replace(/(["\\$`])/g, '\\$1') + '"'
const opt = (name, v) => (list(v).length ? ` --${name} ${list(v).map(quote).join(' ')}` : '')
const AGAIN = 'An earlier attempt at exactly this ended without an answer. What it already changed or wrote is still there: look at it first and ' +
  'go on from it. Finish by returning the structured result.\n\n'
const LIMIT = /limit|budget|quota|overloaded|\b429\b/i
const lost = []             // agents that gave no answer, with the reason
const silent = new Set()    // different agents in a row that gave no answer: two of them look like a usage limit
let paused = false
// Every agent goes through here. It never throws: a lost agent is tried once more, then listed in `lost`, and the run goes on.
async function ask(prompt, opts) {
  let why = ''
  for (const again of [false, true]) {
    if (paused) return null
    try {
      const r = await agent(again ? AGAIN + prompt : prompt, again ? { ...opts, label: opts.label + ' again' } : opts)
      if (r !== null && r !== undefined) { silent.clear(); return r }
      why = 'no answer'
    } catch (e) { why = String((e && e.message) || e).slice(0, 200) }
    log(`${opts.label}: ${why}`)
    if (why === 'no answer' || LIMIT.test(why)) silent.add(opts.label)
    if (silent.size >= 2) { paused = true; log('Two agents in a row gave no answer, as at a usage limit. Nothing new is started.') }
  }
  lost.push(`${opts.label}: ${why}`)
  return null
}
// Scripts have no file access: an agent runs pieces.py and hands its JSON line back.
const pieces = (cmd, label, title, schema) => ask(
  `Run this command${A.root ? ` in ${A.root}` : ' in the current repository'} and return the JSON object it prints, every field unchanged. Do nothing else.\n\n` +
  `python3 "\${CLAUDE_CONFIG_DIR:-$HOME/.claude}/workflows/pieces.py" ${cmd}\n\nOn Windows the first word is "py -3". When the command fails, return its message as "error".`,
  { agentType: 'Explore', label, phase: title, schema })
// What to tell the lead when the last agents ended in silence; false in a normal end.
const halted = () => (paused || silent.size > 0) && 'The last agents gave no answer, as at a usage limit. What is finished is on disk. After the reset start this ' +
  'workflow again with resumeFromRunId, or in a new session with the same args and run folder.'
// --- end of shared ---

const strings = { type: 'array', items: { type: 'string' } }
const REMARKS = { ...strings, description: 'anything else worth knowing: another version of a tool, a doubt, an older fault nobody asked about' }   // without this place they end up among the open points
const PLAN = { type: 'object', properties: { run: { type: 'string' }, root: { type: 'string' }, file: { type: 'string' }, spec: { type: 'string' }, base: { type: 'string' }, state: { type: 'string' }, open: strings,
  count: { type: 'integer' }, at_once: { type: 'integer' }, waves: { type: 'array', items: strings }, notes: strings, error: { type: 'string' },
  packages: { type: 'array', items: { type: 'object', required: ['id', 'agent', 'report'], properties: { id: { type: 'string' }, title: { type: 'string' }, goal: { type: 'string' },
    depends_on: strings, owns: strings, apart: strings, agent: { type: 'string' }, report: { type: 'string' }, done: { type: 'boolean' }, begun: { type: 'boolean' } } } } } }
const WORK = { type: 'object', required: ['status', 'summary', 'checks'], properties: {
  status: { type: 'string', enum: ['done', 'partly', 'blocked'], description: 'blocked: something is missing that only the lead or the owner can give' },
  summary: { type: 'string', description: 'at most three sentences, doubts included' }, files: { ...strings, description: 'every file you changed or made that your package does not own, from the top of the repository; for points of no single package all of them' },
  document: { type: 'string', description: 'only when the task asks for it: what the specification has to say instead, with its heading' },
  checks: { type: 'array', description: 'the last run of each command after your last change. These are no checks and belong into the summary: a test that had to fail first, on the old code or on a broken copy; a tool that cannot judge here; a command that is red only because of something older or of somebody else',
    items: { type: 'object', required: ['command', 'passed'], properties: { command: { type: 'string' }, passed: { type: 'boolean' }, output: { type: 'string', description: 'the decisive lines' } } } } } }
const CHECK = { type: 'object', required: ['pass', 'ran', 'failures', 'not_checked'], properties: { pass: { type: 'boolean', description: 'true when nothing is left that this build broke or left undone' },
  ran: { ...strings, description: 'every command you ran' }, not_checked: { ...strings, description: 'what you were asked to check and could not, and why: an acceptance command that did not run, a promised behaviour nobody could look at' }, remarks: REMARKS,
  older: { ...strings, description: 'only what is proven to be red before this build: file:line, what is wrong and who notices it' },
  failures: { type: 'array', items: { type: 'object', required: ['command', 'output'], properties: { package: { type: 'string', description: 'its id, empty when it belongs to none' }, command: { type: 'string' }, output: { type: 'string' },
    needed: { type: 'boolean', description: 'true when it was red before, and the build cannot work without the repair' } } } } } }
const GAPS = { type: 'object', required: ['gaps', 'not_compared'], properties: { not_compared: { ...strings, description: 'what the specification promises about the product and you could not compare, and why' }, remarks: REMARKS,
  gaps: { type: 'array', items: { type: 'object', required: ['kind', 'where', 'file', 'point'], properties: { kind: { type: 'string', enum: ['missing', 'simpler', 'different', 'undescribed'] },
    where: { type: 'string', description: 'heading in the specification' }, file: { type: 'string', description: 'the file where it is or belongs' }, point: { type: 'string', description: 'what the specification says and what the code does' } } } } } }
phase('Read')
if (!A.packages_file) return { error: 'build needs packages_file', incomplete: true }
const most = Number.isInteger(A.max_parallel) && A.max_parallel > 0 ? ` --at-once ${A.max_parallel}` : ''
const plan = await pieces(`packages --root . --file ${quote(A.packages_file)}${opt('run', A.run)}${opt('spec', A.spec)}${opt('waves', Array.isArray(A.waves) ? A.waves.map(w => list(w).join(',')) : [])}${most}`,
  'read the packages', 'Read', PLAN)
const whole = plan && !plan.error && Array.isArray(plan.packages) && plan.packages.length && plan.count === plan.packages.length
if (!whole) return { error: (plan && plan.error) || 'the packages file could not be read completely', lost, paused: halted(), incomplete: true }
const byId = Object.fromEntries(plan.packages.map(p => [p.id, p])), atOnce = Math.max(1, plan.at_once || 1)
const state = Object.fromEntries(plan.packages.map(p => [p.id, { id: p.id, status: p.done ? 'done' : 'not started', report: p.report }]))
const waves = (Array.isArray(plan.waves) ? plan.waves : []).map(w => list(w).filter(i => byId[i]))   // pieces.py keeps owners of the same file apart
for (const n of list(plan.notes)) log(n)
// The owner of a file: the package with the longest matching path. `src/pay*` owns everything that begins like this (pieces_packages.py).
const local = (file) => String(file || '').replace(/\\/g, '/').replace(`${plan.root}/`, '')
const covers = (own, file) => (own.endsWith('*') ? file.startsWith(own.slice(0, -1)) : own === '' || file === own || file.startsWith(`${own}/`))
const ownerOf = (file) => plan.packages.flatMap(p => list(p.owns).filter(o => covers(o, local(file))).map(o => [o.length, p])).sort((a, b) => b[0] - a[0]).map(x => x[1])[0]
const joints = []           // files the workers changed and no package owns: the review reads them too
let others = [], reviewed = 0, compared = null, review = null, checks = null   // others: files that changed and nobody names, so somebody else works here at the same time
const claim = (w) => { joints.push(...list(w && w.files).map(f => local(f).split(' (')[0]).filter(f => !f.includes('.claude/runs/') && !ownerOf(f) && !joints.includes(f))); return w }
const HIS = list(plan.open).length ? `Before this build began, the owner had uncommitted changes in ${list(plan.open).join(', ')} (every file he had changed: ${plan.run}/before.txt). This build starts from them. They are no deviation: never undo one because it differs from the last commit, and change ` +
  `such a place only where the task asks for exactly that${plan.state ? ` (git show ${plan.state}:<file> shows a file as it was then)` : ''}. ` : ''   // a comparison with the start commit called one a difference, and a worker took it back
const RULES = (p) => `The repository is ${plan.root}. ${HIS}${p ? `Other workers build the other packages in the same tree at the same time, each in its own files (${plan.file}). Change only files under this package's owned_paths; ` +
  'when something outside has to change, write it into your report as a request, and return it under "files" when you changed it all the same.' : 'You may change what the points need, also files that a package owns. Return all of them under "files".'} ` +
  `${others.length ? `Somebody else works on ${others.join(', ')} at the same time.` : 'Somebody else may work here at the same time: a changed file that no package and no point of your task names is theirs.'} ` +
  'Never touch, format, reset or stage their files. A check that is red only because of them, or was red before you began, is no failed check: name it in the summary. ' +
  `No commits, no stash or checkout, no servers, nothing outside the repository. Run heavy suites one at a time, because the machine is shared.${A.notes ? `\n\n${A.notes}` : ''}`
const REPORT = (p) => `Write ${p.report}. Its first line is "status: done", "status: partly" or "status: blocked", which a later run reads to see what is finished. Below it: what changed and why, the files, each ` +
  'command with its result, doubts, and requests to other packages. Return the same in short.'
const bad = (w) => w.status !== 'done' || (Array.isArray(w.checks) && w.checks.some(c => c && c.passed === false)), failed = (w) => (w.checks || []).filter(c => c && c.passed === false).map(c => `$ ${c.command}\n${c.output || ''}`).join('\n\n')
async function buildOne(p) {
  const waiting = list(p.depends_on).filter(d => state[d] && state[d].status === 'partly')
  const first = await ask(
    `Build the package "${p.id}": ${p.title}. ${p.goal}\n\nIts whole entry (brief, owned_paths, acceptance) is in ${plan.file}; that is your brief. ` +
    (plan.spec ? `The specification behind it is ${plan.spec}: read the parts that concern your package. Where the two differ, the specification counts, and your report says so. ` : '') +
    (p.begun ? `An earlier run began it and did not finish. Look first at ${p.report}, when it exists, and at what changed below its owned_paths since commit ${plan.base}, and go on from there. ` : '') +
    (waiting.length ? `It depends on ${waiting.join(', ')}, which is not finished: ${waiting.map(d => state[d].report).join(', ')} says what is open. ` : '') +
    `You do the whole piece: the code, tests that fail without it, the docs your change makes wrong, and removing what it leaves unused. Run every acceptance command of the entry.\n\n${RULES(p)}\n\n${REPORT(p)}`,
    { agentType: p.agent, label: p.id, phase: 'Build', schema: WORK })
  let w = first
  if (first && first.status !== 'blocked' && bad(first)) {   // one more try by a fresh, stronger worker, with the exact output
    w = await ask(
      `Another worker built the package "${p.id}" (${p.title}) and could not finish it. Go on from its changes: its entry is in ${plan.file}, its report in ${p.report}. ` +
      `${first.summary}\n\n${failed(first) || 'It named no failing command.'}\n\nFind the cause before you change more.\n\n${RULES(p)}\n\n${REPORT(p)}`,
      { agentType: p.agent, model: 'opus', label: `${p.id} second try`, phase: 'Build', schema: WORK }) || first
  }
  claim(first); if (!claim(w)) return { id: p.id, status: paused ? 'interrupted' : 'lost', report: p.report }
  return { id: p.id, status: w.status === 'blocked' ? 'blocked' : bad(w) ? 'partly' : 'done', summary: w.summary, report: p.report }
}
phase('Build')
for (const [n, wave] of waves.entries()) {
  if (paused) break
  const ready = wave.map(i => byId[i]).filter(p => {
    const done = state[p.id].status === 'done', missing = list(p.depends_on).filter(d => state[d] && !['done', 'partly'].includes(state[d].status))
    if (!done && missing.length) state[p.id].status = `waits for ${missing.join(', ')}`
    return !done && !missing.length
  })
  if (ready.length) log(`wave ${n + 1} of ${waves.length}: ${ready.map(p => p.id).join(', ')}`)
  const got = await parallel(ready.map(p => () => buildOne(p)))
  ready.forEach((p, i) => { state[p.id] = got[i] || { ...state[p.id], status: 'lost' } })
}
const rows = Object.values(state), built = rows.filter(s => s.status === 'done' || s.status === 'partly'), left = rows.filter(s => s.status !== 'done')
const THIS = `The packages in ${plan.file} were built in ${plan.root}, starting from commit ${plan.base}${plan.spec ? `, from the specification ${plan.spec}` : ''}.` +
  `${left.length ? ` Not finished: ${left.map(s => `${s.id} (${s.status})`).join(', ')}.` : ''} ${HIS}`
const group = (rows, pkg, text) => { const m = new Map(); for (const r of rows) { const p = pkg(r) || null; m.set(p, [...(m.get(p) || []), text(r)]) } return m }
const asked = []            // every point a worker was asked to correct; the final check looks at each of them
const unfixed = new Map()   // package or null -> what its last worker left open; the next worker of the package gets it too
const corrections = []      // what the specification has to say instead; one author writes it, so that no two workers change it at once
async function fix(groups, title, model, how) {      // groups: Map(package or null -> texts, each with its point in the first line)
  const rounds = []         // side by side, but never two that own the same file; what belongs to no package runs alone
  for (const p of groups.keys()) {
    const free = p && rounds.find(r => r.length < atOnce && r.every(q => q && !list(q.apart).includes(p.id)))
    if (free) free.push(p); else rounds.push([p])
  }
  for (const some of rounds) await parallel(some.map(p => async () => {
    const points = groups.get(p).map(t => t.split('\n')[0])
    asked.push(...points); const r = await ask(
      `${p ? `Correct the package "${p.id}" (${p.title}; entry in ${plan.file}, report in ${p.report}).` : `Correct problems that belong to no single package of ${plan.file}.`} ` +
      `${how || 'Find the cause of each and run its check again.'} Where a point is wrong, leave the code and say why.\n\n${groups.get(p).join('\n\n')}` +
      `${unfixed.has(p) ? `\n\nStill open from before: ${unfixed.get(p)}` : ''}\n\n${RULES(p)} Add what you did to ${p ? p.report : `${plan.run}/joints.md`}.`,
      { agentType: p ? p.agent : 'implementation-engineer', ...(model ? { model } : {}), label: `fix ${p ? p.id : 'the joints'}`, phase: title, schema: WORK })
    if (claim(r)) corrections.push(...list(r.document))
    if (r && !bad(r)) unfixed.delete(p)
    else unfixed.set(p, `${p ? `package ${p.id}` : 'no single package'}: ${r ? `${r.status === 'done' ? 'a check still fails' : r.status}, ${r.summary}` : 'nobody answered'} (to correct: ${points.join('; ')})`)
  }))
}
// The code against the specification, by a reader who knows neither the talk nor the reports. The final check then looks at each point.
if (plan.spec && built.length && !paused) {
  phase('Compare')
  compared = await ask(
    `${THIS}Compare the code with the specification. Workers report what they did, and nobody reports what was left out; that is why you are asked. Leave the reports in ${plan.run} closed.\n\n` +
    'Go through the specification from the first line to the last and find each promise in the code: every rule, value, message, state of a screen, endpoint, field, limit and test, and the documents it wants changed. Open ' +
    'the code: a fitting name or a comment proves nothing. Then look the other way round: what does the change do that the specification does not say?\n\nReturn only the differences. "missing" is not built, "simpler" does ' +
    'less than described, "different" does it in another way that somebody notices or relies on, "undescribed" is built and worth a sentence: a route, a setting, a stored field, a behaviour, not a helper. What the ' +
    'specification leaves out of this version, and what belongs only to an unfinished package, is no difference. Whether the code is good is for others to judge. An empty list is a good answer. You change nothing.',
    { agentType: 'audit-specialist', label: 'compare with the specification', phase: 'Compare', schema: GAPS })
  if (compared && compared.gaps.length) await fix(group(compared.gaps, g => ownerOf(g.file), g => `[${g.kind}] ${g.where}: ${g.point}\nPlace: ${g.file || 'not known'}`), 'Compare', undefined,
      'A fresh reader compared the finished code with the specification and found these differences. Finish the code, with its tests. Only where the code already gives the owner the same or something better in another way, ' +
      'leave it and return under "document" what the specification has to say instead, with its heading. What is simply not there is never settled in the document.')
  if (corrections.length && !paused) {
    const r = await ask(`${THIS}In these places the workers found that the code is right and the specification has to say something else:\n\n${corrections.map(c => `- ${c}`).join('\n')}\n\nCorrect the specification, so that it reads ` +
      'as if written in one go and no longer says that nothing is built. Look at the code before you believe it. Where a correction would take away something the owner asked for, leave that place as it is and return "partly" with the reason.',
    { agentType: 'planning-director', label: 'correct the specification', phase: 'Compare', schema: WORK })
    if (!r || bad(r)) unfixed.set('specification', `the specification is not corrected: ${r ? r.summary : 'nobody answered'} (to correct: ${corrections.join('; ')})`)
  }
}
const confirmed = (low) => (review && Array.isArray(review.confirmed) ? review.confirmed : []).filter(f => (f.severity === 'low') === low)
if (built.length && !paused) {
  phase('Review')
  try {
    review = await workflow('review', { root: plan.root, base: plan.base, state: plan.state, packages: plan.file, also: joints, run: plan.run, task: `The packages in ${plan.file}${plan.spec ? `, built from ${plan.spec}` : ''}. ${HIS}${A.task || ''}` })
  } catch (e) { lost.push(`review: ${String((e && e.message) || e).slice(0, 200)}`) }
  if (review) { paused = paused || Boolean(review.paused); others = list(review.others); reviewed = joints.length }
  if (confirmed(false).length && !paused) await fix(group(confirmed(false), f => ownerOf(f.file), f => `[${f.severity}] ${f.file}:${f.line || '?'} ${f.title}\nFails when: ${f.failure}\nSmallest fix: ${f.fix}`), 'Review')
}

const failures = () => (checks && Array.isArray(checks.failures) ? checks.failures : []), older = [], needed = [], proven = (c) => (plan.state ? list(c && c.older) : [])   // no proof without the state before
if (built.length && !paused) {
  phase('Check')
  const script = 'python3 "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/workflows/pieces.py"', where = `--root ${quote(plan.root)} --run ${quote(plan.run)}`   // on Windows the first word is py -3
  const PROOF = (plan.state ? `A failure is what this build broke or left undone. Everything else needs a proof: ${script} before ${where} --command "<the failing command>" runs it on the state before the build. What is red ` +
    'there in the same way is older: return it under "older" and leave it as it is, unless the build cannot work without the repair; then it is a failure with "needed". '
    : 'The state before the build was not kept, so nothing counts as older than it, and a remark has to say so. ') +
    (others.length ? `Somebody else changed ${others.join(', ')} at the same time. When a command fails because of that, run it with --without ${others.map(quote).join(' ')} in front of --command: it then runs without their work, and ` +
      'what is green there is no failure but a remark. ' : '')
  checks = await ask(
    `${THIS}Find out whether the result works. Run the acceptance commands of every finished package, then the repository's own type check, linter, build and full test suite, each once.\n\n${PROOF}\n\n` +
    (asked.length ? `Workers were asked to correct the points below. Look at each place and return what still fails, with the point as its command; when a worker found that a point is wrong, the report of the ` +
      `package says why.\n${asked.map(t => `- ${t}`).join('\n')}\n\n` : '') +
    `Run also ${script} screens ${where} (on Windows with py -3). It measures the changed screens for faults a visitor would meet, such as text nobody can read. A real one is a failure with this command; a false alarm is a remark. ` +
    `Look in the reports in ${plan.run} for requests that nobody answered. Write ${plan.run}/CHECKS.md with each command and the end of its output. Return each failure with the package it belongs to, and under ` +
    'not_checked only what you were asked to check and could not; the rest are remarks.', { agentType: 'qa-verifier', label: 'run all checks', phase: 'Check', schema: CHECK })
  older.push(...proven(checks)); needed.push(...failures().filter(f => f.needed).map(f => f.command))
  if (failures().length) {      // also when the answer says `pass`
    const first = checks
    await fix(group(failures(), f => byId[f.package], f => `$ ${f.command}\n${f.output}`), 'Check', 'opus')
    checks = await ask(
      `${THIS}These checks failed and were worked on:\n\n${first.failures.map(f => `- ${f.command}`).join('\n')}\n\nRun them again, then the full test suite once. Add the result to ${plan.run}/CHECKS.md. ${PROOF}` +
      (older.length ? `Known to be older already, so do not return them again:\n${older.map(o => `- ${o}`).join('\n')}\n` : '') +
      (list(first.not_checked).length ? `The first time nobody could check the following. Check it now, or return it under not_checked again:\n${list(first.not_checked).map(n => `- ${n}`).join('\n')}` : ''),
      { agentType: 'qa-verifier', label: 'run the failed checks again', phase: 'Check', schema: CHECK }) ||
      { ...first, older: [], pass: false, not_checked: [...list(first.not_checked), 'the fixes: the second run gave no answer'] }
    older.push(...proven(checks))
  }
}

// Complete means that nothing is left in this list. Whoever adds a step says here how it can end without a result.
const open = [
  ...left.map(s => `package ${s.id}: ${s.status}${s.summary ? `, ${s.summary}` : ''}`),
  ...unfixed.values(),
  ...(compared ? list(compared.not_compared).map(n => `not compared with the specification: ${n}`) : [plan.spec && built.length > 0 && 'nobody compared the code with the specification']),
  ...(review ? [
    review.error && `the review failed: ${review.error}`, review.verdict === 'nothing to review' && 'the review found no change to read, although packages are built',
    ...list(review.not_read).map(n => `not reviewed: ${n}`),
    ...(review.unsure || []).map(f => `not settled: ${f.file}:${f.line || '?'} ${f.title}`),
  ] : [built.length > 0 && 'nobody reviewed the change']),
  ...(checks ? [
    ...failures().map(f => `fails: ${f.command}${f.package ? ` (package ${f.package})` : ''}`),
    !checks.pass && !failures().length && `the final checks did not pass, and ${older.length ? 'they name only older faults' : 'nobody said why'}`, !list(checks.ran).length && 'the final checks name no command that ran',
    ...(plan.state ? [] : list(checks.older).map(o => `red, and nobody can say since when: ${o}`)), ...list(checks.not_checked).map(n => `not checked: ${n}`),
  ] : [built.length > 0 && 'nobody ran the final checks']),
].filter(Boolean)
const gone = lost.concat(review && Array.isArray(review.lost) ? review.lost : []), incomplete = Boolean(paused || gone.length || open.length)
// What is open comes first, because the lead gets a long result cut off at the end. Settled points are in the past tense, and none is called settled while something is open: the final check words a point its own way.
const bug = (f) => `[${f.severity}] ${f.file}:${f.line || '?'} ${f.title}`, bugs = confirmed(false).map(f => `was wrong: ${bug(f)}`), found = compared ? compared.gaps.map(g => `was ${g.kind}: ${g.where}`) : []
const became = !checks ? 'given_to_workers_and_never_checked' : incomplete ? 'given_to_workers' : 'found_and_settled'
const seen = [found.length && `${found.length} differences from the specification`, bugs.length && `${bugs.length} faults`].filter(Boolean).join(' and '), finished = rows.length - left.length
return {
  summary: `${finished} of ${rows.length} packages are built${built.length > finished ? `, ${built.length - finished} only partly` : ''}. ${seen && `${seen} were found on the way and given to workers. `}${incomplete ? `Still open: ${open.length} points${gone.length ? `, and ${gone.length} agents gave no answer` : ''}.` : 'Nothing is open.'}`,
  incomplete, open_points: open,
  next: !incomplete || halted() ? null : left.length || (review && review.next) ? `Start build again with run "${plan.run}": it builds what is not done, reviews what nobody has read yet, and checks again.`
      : 'Every package is built, so a new run would only compare, review and check again. Settle the open_points yourself, or give each to the agent that fits.',
  older_than_this_build_and_left_alone: [...(review && Array.isArray(review.older) ? review.older : []).map(bug), ...older], changed_by_somebody_else_and_left_alone: others,
  paused: halted(), lost: gone, run: plan.run, packages: rows.map(({ id, status, report }) => ({ id, status, report })),
  checks: checks && { pass: checks.pass, commands: list(checks.ran).length, report: `${plan.run}/CHECKS.md` }, notes: list(plan.notes),
  compared: plan.spec ? compared && { spec: plan.spec, [became]: found, corrected_in_the_document: corrections } : 'no specification was given or found beside the packages file',
  review: review && { [became]: bugs, report: review.report },
  remarks: [...confirmed(true).concat((review && review.low) || []).map(f => `${bug(f)} (small, not corrected)`), ...list(compared && compared.remarks), ...list(checks && checks.remarks),
    ...needed.map(c => `red before this build and repaired, because it could not work without: ${c}`), ...list(review && joints.length > reviewed && `changed after the review and in no package, so only the last check has seen it: ${joints.slice(reviewed).join(', ')}`),
    ...list(review && review.skipped).filter(n => !/ (the build|a tool)\)$/.test(n)).map(n => `no reviewer read ${n}: a picture, data or generated`)],
}
