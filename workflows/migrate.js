export const meta = {
  name: 'migrate',
  description: 'Plan a port or a large move without losing anything: every file of the source gets a decision (keep, change, merge, drop), a script proves that none was forgotten, then packages for the workflow `build` and one critical review',
  whenToUse: 'Moving a product, module or setup into another one. It plans and builds nothing. Args: {source, target, task?, surfaces?: [folders of the source], run?, max_agents? (24), lines? (4000 per piece)}. When the source is larger than one run, start it again with the same run folder until everything is decided.',
  phases: [{ title: 'Cut' }, { title: 'Decide' }, { title: 'Plan' }, { title: 'Review' }],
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

const PLAN = { type: 'object', properties: {
  run: { type: 'string' }, root: { type: 'string' }, parts: { type: 'integer' }, finished: { type: 'integer' }, files: { type: 'integer' }, lines: { type: 'integer' },
  count: { type: 'integer' }, later: { type: 'integer' }, later_names: { type: 'array', items: { type: 'string' } }, error: { type: 'string' },
  now: { type: 'array', items: { type: 'object', required: ['id'], properties: { id: { type: 'string' }, name: { type: 'string' }, files: { type: 'integer' }, lines: { type: 'integer' } } } } } }
const DECIDED = { type: 'object', required: ['decisions', 'summary'], properties: {
  decisions: { type: 'integer' }, summary: { type: 'string', description: 'what is easy to lose here, in two sentences' } } }
const MERGED = { type: 'object', properties: { path: { type: 'string' }, decisions: { type: 'integer' }, undecided: { type: 'integer' }, undecided_file: { type: 'string' }, rest: { type: 'string' },
  unread: { type: 'integer' }, unfinished: { type: 'array', items: { type: 'string' } }, bad_lines: { type: 'integer' }, error: { type: 'string' } } }
const PACKAGES = { type: 'object', required: ['packages_file', 'summary'], properties: {
  packages_file: { type: 'string' }, plan: { type: 'string' }, count: { type: 'integer' }, summary: { type: 'string' }, open: { type: 'array', items: { type: 'string' }, description: 'decisions only the owner can make, each with the default you planned for' } } }
const NOTES = { type: 'object', properties: { count: { type: 'integer' }, notes: { type: 'array', items: { type: 'string' } }, error: { type: 'string' } } }
const ISSUES = { type: 'object', required: ['issues'], properties: { issues: { type: 'array', items: { type: 'object', required: ['severity', 'text'], properties: {
  severity: { type: 'string', enum: ['high', 'medium', 'low'] }, text: { type: 'string' } } } } } }

const source = A.source || A.root
const target = A.target || (A.source ? 'the current repository' : '')
if (!source || !target) return { error: 'migrate needs source and target (folders or repositories)', incomplete: true }

phase('Cut')
const max = Number.isInteger(A.max_agents) && A.max_agents > 0 ? Math.min(A.max_agents, 200) : 24
const lines = Number.isInteger(A.lines) && A.lines >= 200 ? A.lines : 4000
const plan = await pieces(`tree --all --root ${quote(source)} --max ${max} --lines ${lines}${opt('run', A.run)}${opt('only', A.surfaces)}`, 'cut the source', 'Cut', PLAN)
if (!plan || plan.error || !Array.isArray(plan.now) || !plan.parts) {
  return { error: (plan && plan.error) || 'the source could not be cut into pieces', lost, paused: halted(), incomplete: true }
}
if (plan.now.length !== plan.count) lost.push(`cut the source: only ${plan.now.length} of ${plan.count} pieces were handed on`)
log(`${plan.files} files in ${plan.parts} pieces; ${plan.finished} decided before, ${plan.now.length} now, ${plan.later} left for a later run`)

phase('Decide')
const task = `${source} moves into ${target}.${A.task ? ` ${A.task}` : ''}\n\n`
const HOW = (id) => 'For each file: what it does and what only this file knows, whether the target already has something for the same purpose, and what happens to it. ' +
  '"keep" moves it as it is, "change" moves it in another form, "merge" adds its missing part to something the target has, "drop" leaves it behind and needs the reason why nobody misses it. ' +
  'The running source is the specification: write down behaviour that must still be true afterwards, and how that can be checked.\n\n' +
  `Write ${plan.run}/findings/${id}.jsonl, one JSON object per line: {"path": "file, or a folder ending in / when one answer fits all of your files below it", "what": "...", ` +
  '"decision": "keep|change|merge|drop", "into": "path in the target", "reason": "...", "behaviour": "..."}. A line with a star, like docs/img/*.png, stands for all files of this kind in that folder: ' +
  'one answer for the line, with the line as its path. When every line has its answer, the last line is {"done": true}; a later run reads it to ' +
  'see what is finished. You change nothing else.'
await parallel(plan.now.map(p => () => ask(
  `${task}Your files are listed in ${plan.run}/parts/${p.id}.txt, paths relative to ${plan.root}: ${p.files} files around "${p.name}". Others decide the rest at the same time.\n\n${HOW(p.id)}`,
  { agentType: 'audit-specialist', label: `decide ${p.id} ${String(p.name || '').slice(-40)}`, phase: 'Decide', schema: DECIDED })))
const mergeCmd = `merge --decisions --run ${quote(plan.run)}`
let merged = await pieces(mergeCmd, 'count the decisions', 'Decide', MERGED)
if (merged && merged.undecided > 0) {   // the script found files nobody decided
  await ask(`${task}${merged.undecided} files of the source have no decision yet. They are listed in ${merged.undecided_file}, paths relative to ${plan.root}.\n\n${HOW(merged.rest)}`,
    { agentType: 'audit-specialist', label: 'decide the rest', phase: 'Decide', schema: DECIDED })
  merged = await pieces(mergeCmd, 'count again', 'Decide', MERGED)
}
const left = plan.later + (merged ? (merged.unread || 0) + list(merged.unfinished).length + (merged.undecided || 0) : 1)
if (paused || !merged || merged.error || plan.later || merged.unread) {
  return { run: plan.run, decisions: merged && merged.path, packages_file: null, later: plan.later, lost, paused: halted(), incomplete: true,
    next: `Not every file is decided, so there is no plan yet. Start migrate again with run "${plan.run}" and the same source and target.` }
}

phase('Plan')
const file = `${plan.run}/PACKAGES.json`
const planned = await ask(
  `${task}Every file of the source has a decision in ${merged.path}${left ? `, except those in ${merged.undecided_file}: give them a package too` : ''}. Plan the move.\n\n` +
  `Write ${file}, a JSON list of {id, title, goal, brief, owned_paths, depends_on, acceptance, risk} for the workflow build: every decision except "drop" belongs to exactly one package, no two ` +
  'packages own the same file, and acceptance holds commands that exit and can fail. Where the old behaviour can be recorded, the first package records it, so that later ones compare against it. ' +
  `Write ${plan.run}/PLAN.md beside it: the order, what cannot be undone and the way back, what is dropped and why.`,
  { agentType: 'planning-director', label: 'plan the packages', phase: 'Plan', schema: PACKAGES })
const packagesFile = planned ? planned.packages_file || file : null

let issues = []
let revised = false
let open = planned ? [] : ['there is no plan']
const checkFile = async (label) => {   // what a script sees: ids, owners, dependencies, acceptance
  const n = await pieces(`packages --root . --file ${quote(packagesFile)} --run ${quote(`${plan.run}/check`)}`, label, 'Review', NOTES)
  return n ? list(n.error || n.notes) : ['no script has checked the packages file']
}
if (planned) {
  phase('Review')
  const [notes, critic] = await parallel([
    () => checkFile('check the packages file'),
    () => ask(`${task}Try to break the plan in ${packagesFile} before anybody builds it. Compare it with the decisions in ${merged.path}: something of the source that no package carries, behaviour that ` +
      'changes without a word, a wrong order, two packages that need the same file, a check that cannot fail, a step without a way back. Report only what you can show from the files. You write nothing.',
    { agentType: 'santa-reviewer', label: 'try to break the plan', phase: 'Review', schema: ISSUES })])
  issues = list(notes).map(text => ({ severity: 'high', text })).concat(critic && Array.isArray(critic.issues) ? critic.issues : [])
  const serious = issues.filter(i => i.severity !== 'low').map(i => i.text)
  if (serious.length) {
    revised = Boolean(await ask(`${task}These points were raised against ${packagesFile} (decisions: ${merged.path}). Correct the file and PLAN.md beside it; where a point is wrong, say why in PLAN.md.\n\n` +
      issues.map(i => `- [${i.severity}] ${i.text}`).join('\n'),
    { agentType: 'planning-director', label: 'correct the plan', phase: 'Review', schema: PACKAGES }))
    open = revised ? (await checkFile('check the corrected file')).map(n => `still there after the correction: ${n}`) : serious.map(t => `not corrected: ${t}`)
  }
}
if (left) open.push(`${left} files or pieces without a decision, see ${merged.undecided_file}`)

const planFile = planned ? planned.plan || `${plan.run}/PLAN.md` : null
return {
  run: plan.run, decisions: merged.path, packages_file: packagesFile, plan: planFile, summary: planned ? planned.summary : null, open: planned ? planned.open || [] : [],
  undecided: merged.undecided || 0, issues, revised, open_points: open, lost, paused: halted(),
  incomplete: Boolean(paused || lost.length || open.length),
  next: planned ? `Let fresh readers test the plan: start spec with document "${planFile}" and the owner's words as task; it keeps the packages file in line. Then start build with packages_file "${packagesFile}" and spec "${planFile}".` : null,
}
