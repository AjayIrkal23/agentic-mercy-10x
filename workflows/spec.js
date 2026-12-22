export const meta = {
  name: 'spec',
  description: 'Write the specification and plan of a large or unclear feature and test it before anybody builds (Elephant-Goldfish): one agent that knows the project compares the ways and writes, fresh readers who know nothing report what is unclear, missing or wrong, and it is corrected until a round finds nothing serious',
  whenToUse: 'A large feature, a new module or app, a rewrite; a request that names a problem and leaves the solution open ("make something good for that"); an existing plan that has to be tested before it is built. Not for small or clear work. Args: {task: the owner\'s own words, complete and unchanged, notes?: what the conversation settled, document?: an existing plan to test, file?: where a new one goes, context?: [files that matter], answers?: what the owner decided after an earlier run, run?, root?, rounds? (4)}.',
  phases: [{ title: 'Write' }, { title: 'Idea' }, { title: 'Read' }, { title: 'Slices' }],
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

const text = { type: 'string' }, said = (description) => ({ type: 'string', description }), one = (...names) => ({ type: 'string', enum: names })
const table = (required, properties, description = '') => ({ type: 'array', description, items: { type: 'object', required, properties } })
const PLAN = { slices: { type: 'integer', description: 'how many slices the plan has now' }, summary: said('what will be built, in at most three sentences'),
  open: table(['question', 'default'], { question: text, default: said('what the plan builds on'), otherwise: said('what changes when the owner decides differently') },
    'every decision that only the owner can make, as the document lists them now') }
const STATE = { type: 'object', properties: { run: text, root: text, document: text, file: text, stage: one('start', 'idea', 'document'), begun: { type: 'boolean' }, rounds: { type: 'integer' }, count: { type: 'integer' },
  contested: table(['id'], { id: text, point: text, evidence: text, settled: { type: 'boolean' } }), open: PLAN.open, slices: { type: 'integer' }, packages: text, behind: { type: 'boolean' }, error: text } }
const WRITTEN = { type: 'object', required: ['stage', 'document', 'open', 'slices', 'summary'], properties: { stage: one('document', 'idea'), document: said('its absolute path; empty while only the ways are compared'), ...PLAN } }
const FOUND = { type: 'object', required: ['read', 'findings'], properties: { read: { type: 'boolean', description: 'false only when you could not open the document or the standard' },
  findings: table(['severity', 'where', 'problem'], { severity: one('blocker', 'major', 'nit'), where: said('heading or line'), problem: text,
    otherwise: said('blocker and major: what the owner would get that is wrong or missing'), advice: said('what would settle it') }),
  contested: table(['id', 'holds', 'why'], { id: text, holds: { type: 'boolean' }, why: text }, 'only when the task lists contested points'),
  proposes: said('only the comprehension reader: what the document proposes, in your own words'), today: said('the same for how things work today') } }
const ANSWERED = { type: 'object', required: ['answers', 'open', 'slices'], properties: { ...PLAN,
  answers: table(['id', 'answer', 'why'], { id: text, answer: one('fixed', 'contested', 'owner', 'declined'), point: said('contested only: the point of the reader in one sentence'),
    why: said('fixed: what changed. contested: the evidence. owner: the open decision that holds it. declined: why the nit is not worth it') }) } }
const CUT = { type: 'object', required: ['packages_file', 'open', 'slices'], properties: { packages_file: said('empty when the whole is work for one worker'), ...PLAN } }

const words = String(A.task || '').trim()
if (!words && !A.document) return { error: 'spec needs task (the owner\'s own words) or document (an existing plan)', incomplete: true }

phase('Write')
const state = await pieces(`spec --root .${opt('run', A.run)}${opt('document', A.document)}${opt('file', A.file)}`, 'open the run folder', 'Write', STATE)
const { run, root, contested: held = [], open: decided = [] } = state || {}
const stop = (error) => ({ error, run: run || null, document: (state && state.document) || null, lost, paused: halted(), incomplete: true })
if (!run || state.error || state.count !== held.length + decided.length) return stop((state && state.error) || 'the run folder could not be read completely')
const say = (v) => (typeof v === 'string' ? v : JSON.stringify(v, null, 1)), context = list(A.context).join(', ')
const DECIDED = A.answers ? `Decided by the owner since then:\n${say(A.answers)}\n\n` : ''

// ---------- the Elephant is planning-director; what it knows stays in elephant.md from step to step ----------
const ASKED = `${words ? `The owner's words, unchanged:\n<words>\n${words}\n</words>\n\n` : ''}${DECIDED}${A.notes ? `What the lead knows from the conversation:\n${say(A.notes)}\n\n` : ''}` +
  `The repository is ${root}.${context ? ` Files that matter: ${context}.` : ''}\n\n` +
  `Each step of this work starts without the memory of the one before, so ${run}/elephant.md is your memory. Read it first when it exists, and add what the next step needs: every single request in the owner's words, ` +
  'also one in a side sentence, and where the words contradict each other; facts with file and line; ways you rejected and why; decisions; how you answered the readers. If that folder is closed to you, go on without it.\n\n'
const FORMAT = 'The document has the form of your skill planning-and-task-breakdown, in one file, with the problem, the goals and the risks (access, load, data) as well. Its open questions stand under "Open decisions", each ' +
  'with the default the plan builds on. The slices come last, below the heading "## Detailed Implementation Plan": each with its files, the names and values others rely on, what it waits for, and the command that proves ' +
  'it. Readers and workers get only this file and the code, so it explains what they need and never points to this conversation or to your notes. Where the owner\'s words contradict each other, it says which reading it ' +
  'takes. What he did not ask for stays out, unless the request does not work without it, and a small feature gets a short document. A packages file is cut later, when the readers are through.\n\n'
const save = (name) => `Before you return, save the object you return as ${run}/${name}; a later run reads it to see what is finished.`
const elephant = (prompt, label, title, schema) => ask(prompt, { agentType: 'planning-director', label, phase: title, schema })

// ---------- the Goldfish are the readers of the plugin egm@egm; `own` and `idea` are their tasks in our words, for a machine without it ----------
const WHOLE = 'the whole document', ABOVE = 'what stands above "Detailed Implementation Plan"', BELOW = 'the part "Detailed Implementation Plan"'
const LENSES = [
  { id: 'zoom-out', part: WHOLE, standard: 'zoom-out-standard', code: true, idea: 'whether it has to be built at all, and what the code or a library already does',
    own: 'Ask whether this is the simplest thing that solves the real problem. Name what is not needed now, what the code or a library already does (search for it), and where it only treats a symptom.' },
  { id: 'comprehension', part: WHOLE, idea: 'how easy it is to use and to understand',
    own: 'You are new here. Say in your own words what is proposed and how things work today, and name every place you could not follow, every term nobody explains, and every step that assumes what you were not told.' },
  { id: 'design', part: ABOVE, standard: 'feature-spec-standard', code: true, idea: 'cost, load, limits and what happens when a part fails',
    own: 'Look for the ways this design fails: claims nobody proved, cases and errors it does not handle, risks for data, access or load, and other ways that were not weighed.' },
  { id: 'structural', part: ABOVE, standard: 'feature-spec-standard', idea: 'what it costs to maintain in two years',
    own: 'Check how the document is built: problem, goals, what is out of scope, design, alternatives and risks each have a place, and no part is missing, says a thing twice or contradicts another.' },
  { id: 'style', part: WHOLE, own: 'Mark sentences that hide something: a claim without a number or proof, a vague word where a value belongs, praise, filler.' },
  { id: 'implementation-readiness', part: BELOW, standard: 'implementation-readiness-standard', code: true, idea: 'existing data and users: migration, old versions, the way back',
    own: 'You are the one who builds this. Name every place where you would have to ask or decide something yourself: a missing file, name, type, value, error case, order or test.' },
  { id: 'codebase-details', part: WHOLE, standard: 'implementation-readiness-standard', code: true, idea: 'how somebody finds out what went wrong when it fails at night',
    own: 'Check every file, function, endpoint, field and command that the document says exists against the code, and name code that the change touches and the document forgets. What the plan will create is not missing.' },
]
const own = new Set()       // readers whose type does not exist on this machine
async function goldfish(l, round, title, mode, about, task) {
  const label = `${l.id} ${round}`, opts = { effort: l.code ? 'high' : 'medium', phase: title, schema: FOUND }
  if (!own.has(l.id)) {
    const r = await ask(`Mode: ${mode}\n\n${about}${l.standard && mode === 'REVIEW' ? `\nTarget Standard: resources/document_standards/${l.standard}.md` : ''}\n\n${task}`, { agentType: `egm:egm-${l.id}`, label, ...opts })
    if (r && r.read === false) lost.push(`${label}: could not open the document or its standard`)
    const gone = r || paused ? -1 : lost.findIndex(x => x.startsWith(`${label}: `) && /agent type .* not found/.test(x))
    if (gone < 0) return r
    lost.splice(gone, 1); own.add(l.id)
  }
  return ask(`${mode === 'REVIEW' ? l.own : `Look at it from one side only: ${l.idea}.`}\n\n${about}\n\n${task}`, { agentType: 'Explore', label: `${label}, own words`, ...opts })
}
const LOOK = (l) => (l.code ? `The repository is ${root}: open the files that are named there${context ? ` and ${context}` : ''}, and search the code where you need to.` : 'Judge it by what it says; other files do not count.')
const HONEST = 'Report what you really found; an empty list is a good answer. Of the nits only the three that help most. You change nothing.'
const all = (answers, who, key) => answers.flatMap((r, i) => (r && Array.isArray(r[key]) ? r[key] : []).map((f, j) => ({ reader: who[i].id, n: j + 1, ...f })))

// ---------- write the document; when the direction is open, compare the ways first ----------
let doc = state.document, open = decided, slices = state.slices || 0, summary = '', changed = Boolean(state.behind)
const take = (r) => { open = r.open || open; slices = Number.isInteger(r.slices) ? r.slices : slices; summary = r.summary || summary; changed = true }
if (!doc) {
  const HEAD = `Write the specification and the plan for this request, in one document. Readers who know nothing about the project will test it, and workers build from it.\n\n${ASKED}`
  const WRITE = `write the document to ${state.file}, with a short slug where the name has one, and return stage "document".\n\n${FORMAT}${save('draft.json')}`
  let first = state.stage === 'idea' ? { stage: 'idea' } : await elephant(
    `${HEAD}${state.begun ? 'An earlier attempt was interrupted; go on from what it left.\n\n' : ''}First decide whether the direction is open: the problem itself is unclear, or there are several sensible ways that lead to different work.\n\n` +
    `If it is open, compare before you plan. Write ${run}/brief.md, one page for somebody without this conversation: the problem, what exists today, and at least two ways with what each brings, costs and breaks. ` +
    `Fresh readers look at it, then you choose. Return stage "idea" and save the object as ${run}/brief.json.\n\nOtherwise ${WRITE}`, 'write the document', 'Write', WRITTEN)
  if (first && first.stage === 'idea') {
    phase('Idea')
    const who = LENSES.filter(l => l.idea)
    const views = await parallel(who.map(l => () => goldfish(l, 'on the idea', 'Idea', 'BRAINSTORM', `Feature concept: ${run}/brief.md`,
      `The brief compares several ways, and one of them will be planned next. Say from your point of view what speaks against each, what all of them miss, and which one you would take. ${LOOK(l)}\n\n` +
      `Severity: blocker when a way cannot work, major when it costs or breaks far more than the brief says, nit for the rest. "where" names the way. ${HONEST}`)))
    if (paused) return stop('stopped while the ways were compared')
    phase('Write')
    first = await elephant(`${HEAD}You compared the ways in ${run}/brief.md, and fresh readers looked at them:\n\n${say(all(views, who, 'findings'))}\n\nChoose one way, and write into your memory why and what the readers ` +
      `changed about it. Then ${WRITE}`, 'choose and write', 'Write', WRITTEN)
  }
  if (!first || first.stage !== 'document' || !first.document) return stop('the document was not written')
  doc = /^([/\\~]|[A-Za-z]:)/.test(first.document) ? first.document : `${root}/${first.document}`; take(first)
} else if (A.answers) {
  const r = await elephant(`The owner read the plan ${doc} and decided. Work the decisions into the document, with everything that depends on them, and take them off the open ones. "answers" stays empty.\n\n${ASKED}`,
    'work in the decisions', 'Write', ANSWERED)
  if (!r) return stop('the decisions of the owner were not worked in')
  take(r)
}

// ---------- fresh readers test it, the Elephant answers, fresh readers test it again ----------
const REQUESTS = { id: 'requests' }   // no lens of the plugin: this reader gets only the owner's words and the document
let settled = held.filter(p => p.settled), pending = held.filter(p => !p.settled).map(p => ({ reader: p.id.replace(/^r\d+-|-\d+$/g, ''), severity: 'major', ...p }))
const contested = () => (pending.length ? 'Earlier readers raised the points below; the author holds them to be wrong and gives evidence. Look at the evidence and say for each id under "contested" whether it holds. Do not ' +
  `raise a point again whose evidence holds.\n${say(pending.map(p => ({ id: p.id, point: p.point, evidence: p.evidence })))}\n\n` : '') +
  (settled.length ? `Answered and checked in earlier rounds, so leave them out: ${JSON.stringify(settled.map(p => p.point))}\n\n` : '')
const read = (l, n) => (l === REQUESTS
  ? ask(`Compare what the owner asked for with the plan that was made of it. You get only these two, and you change nothing.\n\n<words>\n${words}\n</words>\n\n${DECIDED}The plan: ${doc}\n\n` +
    'List for yourself every separate request in the words: also one in a side sentence, a condition, a limit, a wish at the end. Then find its place in the plan: a slice that builds it, the list of what is not in this version, ' +
    'or an open decision. A request without a place is a blocker. Where the plan does something else than the words ask, that is a blocker or major. Where the words contradict each other, the plan has to say which reading it ' +
    'takes. Whether the plan is good otherwise is for others to judge.\n\nReturn these findings; "where" quotes the words in question. An empty list is a good answer.',
  { agentType: 'Explore', effort: 'high', label: `requests ${n}`, phase: 'Read', schema: FOUND })
  : goldfish(l, n, 'Read', 'REVIEW', `Target document: ${doc}\nYour part: ${l.part}`, `Somebody who never saw the discussion will build from this document. Read all of it and judge your part. ${LOOK(l)}\n\n` +
    'Severity: blocker when they would get stuck or build something else than was asked; major when building from the text as it stands would give the owner something wrong or missing in normal use, such as a row that ' +
    'vanishes, a wrong sum, or a promise of the document that its own details break. For both, "otherwise" says what he would get. The rest are nits, also what a good worker settles well alone, and a loose sentence whose ' +
    `meaning another place settles. ${HONEST}\n\nWhat stands under "Open decisions" waits for the owner, and the plan builds on the default named there.\n\n${l.code ? contested() : ''}Return each finding with its place and what would settle it.`))

const limit = Number.isInteger(A.rounds) ? Math.min(Math.max(A.rounds, 2), 5) : 4, found = { blocker: 0, major: 0, nit: 0 }, answered = { fixed: 0, contested: 0, owner: 0, declined: 0 }
let clean = false, round = state.rounds || 0, only = null   // `only`: the readers still missing, when the text did not change since the others read it
let quiet = [], owed = [], last = [], small = []   // of the last round: readers without an answer, points the Elephant did not settle, serious points and what became of them, nits nobody answered
phase('Read')
for (let k = 1; k <= limit && !clean && !paused; k++) {
  round += 1
  const now = only || (words ? [...LENSES, REQUESTS] : LENSES)
  const got = await parallel(now.map(l => () => read(l, round)))
  quiet = now.filter((l, i) => !got[i] || got[i].read === false)
  const points = all(got, now, 'findings').map(({ n, ...p }) => ({ id: `r${round}-${p.reader}-${n}`, ...p }))
  for (const p of points) found[p.severity] += 1
  const verdicts = all(got, now, 'contested')
  const against = (p) => verdicts.filter(v => v.id === p.id && v.holds === false).map(v => v.why || 'it does not hold').join(' | ')
  const back = owed.concat(pending.filter(against).map(p => ({ ...p, problem: p.point, note: `You contested this with "${p.evidence}". A reader checked: ${against(p)}` })))
  settled = settled.concat(pending.filter(p => !against(p) && verdicts.some(v => v.id === p.id)))
  pending = pending.filter(p => !verdicts.some(v => v.id === p.id))
  const serious = points.filter(p => p.severity !== 'nit').concat(back), nits = points.filter(p => p.severity === 'nit')
  small = only ? small.concat(nits) : nits
  log(`round ${round}: ${serious.length} serious points${back.length ? ` (${back.length} came back)` : ''}, ${nits.length} nits${quiet.length ? `; no answer from ${quiet.map(l => l.id).join(', ')}` : ''}`)
  last = serious.map(p => ({ ...p, state: 'not answered' }))
  if (paused || (now.length > 1 && quiet.length === now.length)) break   // nobody could read it: another round would not either
  if (!serious.length && (round >= 2 || !nits.length)) {   // the first round is answered for its nits too: the second one shall read a corrected text
    clean = round >= 2 && !quiet.length && !pending.length
    only = round >= 2 ? [...LENSES, REQUESTS].filter(l => quiet.includes(l) || (pending.length && l.code)) : null
    continue
  }
  const view = got[now.findIndex(l => l.id === 'comprehension')]
  const r = await elephant(`Fresh readers tested the plan ${doc}. Answer every point below and correct the document.\n\n${ASKED}` +
    (view && view.proposes ? `This is what a reader understood. If it is not what the owner wants, the document misleads.\nProposed: ${view.proposes}\nToday: ${view.today || ''}\n\n` : '') +
    `The points of round ${round}; "requests" compares the plan with the owner's words:\n${say(points.concat(back).map(({ point, evidence, settled: s, ...p }) => p))}\n\n` +
    (back.length ? 'Those with a note came back: correct them or give them to the owner, because contesting them again does not count.\n\n' : '') +
    'Answer each id in one of the four ways of your instructions; when a point names several cases, settle each. Correct the document in place, so that it reads as if written in one go, without a trace of the review. It does ' +
    'not grow because readers ask for more: what a worker needs to build the right thing goes in, what would only please a reader does not, and a rare case gets one sentence. When points pile up on something the owner did ' +
    'not ask for, take that thing out instead of describing it further. What you decided in an earlier round stays, unless a reader shows that it is wrong. At the end read it once from the top: a correction in one place often makes another place wrong.\n\n' + save(`round-${round}.json`),
  `answer round ${round}`, 'Read', ANSWERED)
  if (!r) break
  take(r)
  const by = new Map((r.answers || []).map(a => [a.id, a]))
  for (const p of points.concat(back)) if (by.has(p.id)) answered[by.get(p.id).answer] += 1
  owed = []; last = []; small = []; only = null
  for (const p of serious) {
    const { answer, why, point } = by.get(p.id) || {}
    if (answer === 'owner' && open.length) continue
    if (answer === 'fixed') last.push({ ...p, state: 'corrected, and no reader has seen the correction' })
    else if (answer === 'contested' && why && !p.note && p.reader !== 'comprehension') pending.push({ ...p, point: point || p.problem, evidence: why })
    else owed.push({ ...p, state: 'not settled', note: `Your answer "${answer || 'none'}" does not settle this.${p.note ? ` ${p.note}` : ''}` })
  }
}
const openPoints = clean ? [] : last.concat(owed.filter(p => !last.some(x => x.id === p.id)), pending.map(p => ({ ...p, problem: p.point, state: 'contested, and no reader has checked the evidence' })))
  .map(({ reader, severity, where, problem, advice, state: s }) => ({ reader, severity, where, problem, advice, state: s }))

// ---------- packages for `build` ----------
let packagesFile = state.packages || '', cut = null
// Two slices are enough, also when they follow each other: `build` then does the comparison, the review and the checks, and nobody has to remember them.
const wanted = !paused && (!slices || (packagesFile ? changed : slices >= 2))   // no number of slices: nobody has reported on this plan yet, so this step does
if (wanted) {
  phase('Slices')
  const target = packagesFile || `${run}/PACKAGES.json`
  cut = await elephant(`The plan ${doc} is ready. ${packagesFile ? `Bring its packages file ${target} in line with it.` : `Cut its slices into packages for the saved workflow build: ${target}.`}\n\n${ASKED}` +
    'It is a JSON list of {id, title, goal, brief, owned_paths, depends_on, acceptance, risk}. Every slice is in exactly one package. Packages that can be built side by side own no common file; one that needs the result of ' +
    'another, or goes on in its files, depends on it. A worker gets its entry and the plan: the brief names the sections to read and adds what the plan does not say. acceptance holds commands that exit and can fail.\n\n' +
    `Check it with python3 "\${CLAUDE_CONFIG_DIR:-$HOME/.claude}/workflows/pieces.py" packages --root ${quote(root)} --file ${quote(target)} --run ${quote(`${run}/check`)} (on Windows "py -3"), and correct what its ` +
    `notes name. If the whole is work for one worker, write no file and return an empty path.${small.length ? `\n\nSmall points of the last readers; those that help a worker go into the brief of its package:\n${say(small)}` : ''}`, 'cut the packages', 'Slices', CUT)
  packagesFile = (cut && cut.packages_file) || ''
  if (cut) take(cut)
}

return {
  incomplete: Boolean(paused || !clean || (wanted && !cut)), document: doc, packages_file: packagesFile || null, summary, decisions: open, open_points: openPoints, silent_readers: quiet.map(l => l.id), paused: halted(), lost, run,
  slices, rounds: round, clean, found, answered, readers: own.size ? `the plugin egm@egm is missing or switched off: ${own.size} readers ran with a short task of ours` : 'plugin egm@egm',
  small_points: (cut && packagesFile ? [] : small).map(({ where, problem, advice }) => ({ where, problem, advice })),
  next: paused ? null : [
    !clean && `The document is not through: look at open_points and silent_readers yourself, or start spec again with run "${run}" and document "${doc}" for more rounds.`,
    open.length > 0 && 'Show the owner the decisions with their defaults, and go on with the defaults unless a wrong guess would be expensive. If an answer changes the plan, start spec again with the same run, this document and answers.',
    packagesFile ? `Build it with build: packages_file "${packagesFile}", spec "${doc}".` : wanted && !cut ? `The packages file is missing: start spec again with run "${run}".`
      : `Give the plan to the agent that fits${small.length ? ', with the small_points' : ''}; when it is built, let a fresh reader compare the code with ${doc} (skill egm).`,
  ].filter(Boolean).join(' '),
}
