export const meta = {
  name: 'audit',
  description: 'Audit a whole repository: cuts the code into pieces, one audit-specialist reads each, a script merges the findings, and a last pass checks the serious ones and writes a ranked report',
  whenToUse: 'A whole repository or a very large module. For one feature or module start audit-specialist. Args: {task?, root?, surfaces?: [folders], run?, max_agents? (24), lines? (4000 per piece)}. It reads what changes most first and says what it did not read; the same run folder again reads the next pieces.',
  phases: [{ title: 'Cut' }, { title: 'Read' }, { title: 'Report' }],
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
  count: { type: 'integer' }, whole: { type: 'boolean' }, later: { type: 'integer' }, later_names: { type: 'array', items: { type: 'string' } }, error: { type: 'string' },
  others: { type: 'integer' }, others_file: { type: 'string' },
  now: { type: 'array', items: { type: 'object', required: ['id'], properties: { id: { type: 'string' }, name: { type: 'string' }, files: { type: 'integer' }, lines: { type: 'integer' } } } } } }
const MERGED = { type: 'object', properties: { path: { type: 'string' }, reported: { type: 'integer' }, after_merge: { type: 'integer' }, unread: { type: 'integer' }, whole: { type: 'boolean' },
  unfinished: { type: 'array', items: { type: 'string' } }, bad_lines: { type: 'integer' }, bad_file: { type: 'string' }, error: { type: 'string' } } }
const READ = { type: 'object', required: ['findings', 'summary'], properties: {
  findings: { type: 'integer', description: 'how many findings the file holds' }, summary: { type: 'string', description: 'the two that matter most, in two sentences' },
  not_read: { type: 'integer', description: 'how many files of the piece were not opened' } } }
const REPORT = { type: 'object', required: ['report', 'summary'], properties: {
  report: { type: 'string' }, summary: { type: 'string', description: 'the condition in two sentences and what to fix first' }, critical: { type: 'integer' }, high: { type: 'integer' },
  medium: { type: 'integer' }, low: { type: 'integer' }, dropped: { type: 'integer' } } }

phase('Cut')
const max = Number.isInteger(A.max_agents) && A.max_agents > 0 ? Math.min(A.max_agents, 200) : 24
const lines = Number.isInteger(A.lines) && A.lines >= 200 ? A.lines : 4000
const plan = await pieces(`tree --root . --max ${max} --lines ${lines}${opt('run', A.run)}${opt('only', A.surfaces)}`, 'cut the code', 'Cut', PLAN)
if (!plan || plan.error || !Array.isArray(plan.now)) {
  return { error: (plan && plan.error) || 'the code could not be cut into pieces', lost, paused: halted(), incomplete: true }
}
if (!plan.parts) return { error: 'no source files found', run: plan.run, root: plan.root, incomplete: true }
if (plan.now.length !== plan.count) lost.push(`cut the code: only ${plan.now.length} of ${plan.count} pieces were handed on`)
log(`${plan.files} files in ${plan.parts} pieces; ${plan.finished} read before, ${plan.now.length} now, ${plan.later} left for a later run`)

phase('Read')
const focus = A.task ? `What the owner wants to know: ${A.task}\n\n` : ''
const HOW = (id) => `Write what you find to ${plan.run}/findings/${id}.jsonl, one JSON object per line, as soon as it is confirmed:\n` +
  '{"file": "...", "line": 1, "severity": "critical|high|medium|low", "confidence": "confirmed|likely|unsure", "title": "...", "detail": "what happens and for whom", "fix": "...", "effort": "S|M|L"}\n' +
  'One finding per cause with its main place; further places go into detail. When you are through, the last line is {"done": true, "not_read": ["files you did not open"]}. A later run ' +
  'reads that line to see what is finished, so write it only then. Finding nothing is a fine result: the file then holds only that line. You change nothing else.'
const readers = plan.now.map(p => () => ask(
  `Audit one piece of ${plan.root}.\n\n${focus}Your files are listed in ${plan.run}/parts/${p.id}.txt (path, about how many lines): ${p.files} files around "${p.name}". ` +
  `Others read the rest at the same time; follow a call out of your piece only where you need it to judge something inside.\n\n${HOW(p.id)}`,
  { agentType: 'audit-specialist', label: `read ${p.id} ${String(p.name || '').slice(-40)}`, phase: 'Read', schema: READ }))
if (!plan.whole) readers.push(() => ask(
  `Audit ${plan.root} as a whole. Others read it piece by piece, so look for what no single piece shows: a button or call without a handler, a handler nobody calls, two versions of the ` +
  `same thing, contracts that differ between client and server, settings nobody reads, important paths without a test, parts nobody uses.\n\n${focus}${HOW('0000')}`,
  { agentType: 'audit-specialist', label: 'read the whole', phase: 'Read', schema: READ }))
const answers = await parallel(readers)
if (!answers.some(Boolean) && !plan.finished) return { error: 'no reader gave an answer', run: plan.run, lost, paused: halted(), incomplete: true }

phase('Report')
// What counts as read is the file that a reader finished, not its word. The next run in this folder reads what is named here.
const merged = await pieces(`merge --run ${quote(plan.run)}`, 'merge the findings', 'Report', MERGED)
const ready = merged && !merged.error
const unopened = answers.slice(0, plan.now.length).reduce((n, r) => n + ((r && r.not_read) || 0), 0)
const silentReaders = ready ? Math.max(0, merged.unread - plan.later) : 0
const unread = [
  plan.later > 0 && `${plan.later} pieces are left for a later run: ${list(plan.later_names).join(', ')}`,
  silentReaders > 0 && `${silentReaders} pieces whose reader left no file`,
  ...list(ready && merged.unfinished).map(id => `piece ${id}, whose reader did not finish`),
  unopened > 0 && `${unopened} files that a reader did not open`,
  ready && !merged.whole && 'the repository as a whole',
].filter(Boolean)
const aside = plan.others > 0 && `nobody opened the ${plan.others} files that are no source text (pictures, fonts, lock files, output of tools), listed in ${plan.others_file}`
const report = ready ? await ask(
  `The readers of ${plan.root} are through. ${merged.path} holds their ${merged.after_merge} findings, the most serious first.` +
  `${merged.bad_lines ? ` ${merged.bad_lines} lines were not valid JSON and stand in ${merged.bad_file}: take what they say into account.` : ''}\n\n${focus}` +
  'Check the critical and high ones against the code in one pass: open the place, follow the path, correct the severity, or drop it and say why. Each reader saw one piece, so look for ' +
  'findings that belong together and for one cause behind several.\n\n' +
  `Then write ${plan.run}/AUDIT.md: the condition in a few sentences, what to fix first and why, the findings by severity with file and line, what looked wrong and is fine, and what was not ` +
  `read (${unread.join('; ') || 'all source text was read'}${aside ? `; ${aside}` : ''}).`,
  { agentType: 'audit-specialist', model: 'opus', effort: 'high', label: 'check and rank', phase: 'Report', schema: REPORT }) : null

const open = [...unread.map(n => `not read: ${n}`), !ready && `the findings are not merged${merged ? `: ${merged.error}` : ''}`, !report && 'the report is not written'].filter(Boolean)
const incomplete = Boolean(paused || lost.length || open.length)
return {
  run: plan.run, report: report ? report.report : null, summary: report ? report.summary : null,
  counts: report && { critical: report.critical, high: report.high, medium: report.medium, low: report.low, dropped: report.dropped },
  pieces: plan.parts, read: ready ? plan.parts - merged.unread - list(merged.unfinished).filter(id => id !== '0000').length : null, later: plan.later,
  open_points: open, remarks: list(aside), lost, paused: halted(), incomplete,
  next: incomplete && !paused ? `Start audit again with run "${plan.run}": it reads what is left${plan.later ? `, now the next ${Math.min(plan.later, max)} pieces` : ''}, and writes the report again.` : null,
}
