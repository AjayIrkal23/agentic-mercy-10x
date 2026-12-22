// The wiring of features/model-caps.ts: what it reads, and what it does at agent.spawn and turn.step. The rules themselves
// (lib/modelcaps.ts) are tested against the real policy, the shared cases and Python in hooks/tests/test_model_cases.py.

import type { On } from 'claude-code'
import { describe, expect, mock, test } from 'claude-code/testing'

const NEVER = '(?!)'
const POLICY = {
  owner_only: 'fable',
  guard_model: 'sonnet',
  roles: { 'santa-reviewer': 'review', 'implementation-engineer': 'impl', explore: 'explore' },
  tiers: {
    ultra: {
      ceiling: 'fable',
      roles: { impl: 'sonnet/medium', review: 'sonnet/high', explore: 'sonnet/low', default: 'sonnet/medium' },
      critical: { impl: 'opus/high', default: 'opus/high', review: 'opus/high' },
      retry: { '*': 'opus/medium' },
    },
  },
  critical: { readers: ['review'], judges_task: ['review'], opening: 400, always: 'refund', subject: NEVER, no_change: NEVER, surface: NEVER, verb: 'fix', skip: NEVER, file: NEVER, ignore_file: NEVER, critical_file: NEVER },
}
const POLICY_FILE = { 'hooks/model-policy.json': JSON.stringify(POLICY), 'state/plan-tier.json': '{"tier":"ultra"}' }
const WORDS = 'model-modes/sessions/s1.json' // what the prompt hook stores of his words
const mode = (m: object): Record<string, string> => ({ [WORDS]: JSON.stringify({ active: m }) })
const effort = (level: string, own?: string): Record<string, string> => ({ [WORDS]: JSON.stringify({ active: null, effort: { level, own } }) })
const T0 = 1_000_000 // ms; `since` in the files is in seconds

type Started = { model?: string; description: string }
type Step = { model: string; effort?: unknown }
type Seen = { spawned: Started[]; steps: Step[]; env: Record<string, unknown>; asked: string[][]; pass: (ms: number) => Promise<unknown> }

/** `python`: what scripts/model-mode.py says about whether his words on effort still count, null when it cannot run. `prompt`: what he typed last. */
function engine(on: On, files: Record<string, string>, { python = '' as string | null, prompt = 'go on', settings = {} } = {}): Seen {
  const clock = mock.clock(on, { now: T0 })
  mock.store(on)
  mock.env(on, {})
  on('session.start', (_$, e) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: 's1' }))
  on('session.repo', () => ({ value: undefined }) as never)
  on('session.messages', () => ({ value: [{ role: 'user', text: prompt, toolUses: [] }] }) as never)
  on('settings.read', () => ({ value: settings }))
  on('process.run', (_$, e) => {
    if (e.argv.includes('own')) seen.asked.push(e.argv.slice(e.argv.indexOf('own')))
    return { value: { exitCode: python === null ? 1 : 0, stdout: e.argv.includes('own') ? `${python ?? ''}\n` : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('tool.register', () => ({ value: undefined }) as never)
  on('command.register', () => ({ value: undefined }) as never)
  on('fs.read', (_$, e) => {
    const hit = Object.entries(files).find(([suffix]) => e.path.replace(/\\/g, '/').endsWith(suffix))
    if (!hit) throw new Error('ENOENT')
    return { value: hit[1] }
  })
  on('fs.exists', () => ({ value: false }))
  on('fs.write', () => ({ value: undefined }))
  on('ui.open', () => ({ value: { isPlaced: true } }) as never)
  on('ui.status', () => ({ value: undefined }))
  const seen: Seen = { spawned: [], steps: [], env: {}, asked: [], pass: ms => clock.advance(ms) }
  on('env.set', (_$, e) => {
    seen.env[e.name] = e.value
    return { value: undefined } as never
  })
  on('agent.spawn', (_$, e) => {
    seen.spawned.push({ model: e.model, description: e.description })
    return { model: e.model ?? 'inherit', agentId: `a${seen.spawned.length}` } as never
  })
  on('turn.step', async function* (_$, e) {
    seen.steps.push({ model: e.model, effort: e.effort })
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null } as never
  })
  return seen
}

/** Reads one model request to its end. */
async function request(stream: AsyncIterable<unknown>): Promise<void> {
  for await (const _ of stream);
}

const START = { cwd: '/r', surface: 'terminal', isInteractive: true } as const
const SPAWN = { prompt: 'do it', description: 'Add export', subagentType: 'implementation-engineer', tool_use_id: 't1', provider: { plugin: 'engine', tier: 'core' }, parentModel: 'claude-opus-5-6', background: false, fork: false } as const
const STEP = { turnId: 't', index: 0, messageCount: 1 }

describe('model-caps at agent.spawn', () => {
  test('the role decides, critical work and his mode win, the title names the model', async ($, on) => {
    const { spawned } = engine(on, POLICY_FILE)
    await $.session.start(START)
    await $.agent.spawn(SPAWN)
    await $.agent.spawn({ ...SPAWN, description: '[sonnet] Fix the refund rounding' })
    await $.agent.spawn({ ...SPAWN, model: 'fable' })
    expect(spawned).toEqual([
      { model: 'sonnet', description: '[sonnet] Add export' },
      { model: 'opus', description: '[opus] Fix the refund rounding' },
      { model: 'opus', description: '[opus] Add export' }, // Fable only on his word
    ])
  })
  test('"only opus" holds for an agent type nobody listed', async ($, on) => {
    const { spawned } = engine(on, { ...POLICY_FILE, ...mode({ model: 'opus', scope: 'only' }) })
    await $.session.start(START)
    await $.agent.spawn({ ...SPAWN, subagentType: 'general-purpose', model: 'haiku' })
    expect(spawned[0]?.model).toBe('opus')
  })
  test('a model he does not want is replaced where it would have run, also when the call names it', async ($, on) => {
    const { spawned } = engine(on, { ...POLICY_FILE, ...mode({ model: null, scope: 'ban', no: [{ model: 'sonnet', roles: ['*'], since: 5 }] }) })
    await $.session.start(START)
    for (const model of [undefined, 'sonnet', 'haiku']) await $.agent.spawn({ ...SPAWN, model })
    expect(spawned.map(s => s.model)).toEqual(['opus', 'opus', 'haiku'])
  })
  test('an agent type that the policy does not know keeps its own file', async ($, on) => {
    const { spawned } = engine(on, POLICY_FILE)
    await $.session.start(START)
    await $.agent.spawn({ ...SPAWN, subagentType: 'some-plugin:agent' })
    await $.agent.spawn({ ...SPAWN, subagentType: 'some-plugin:agent', description: 'Fix the refund rounding' })
    expect(spawned).toEqual([{ model: undefined, description: 'Add export' }, { model: 'opus', description: '[opus] Fix the refund rounding' }])
  })
  test('the usage guard ends at its reset, also when nobody rewrites its file', async ($, on) => {
    const { spawned, pass } = engine(on, { ...POLICY_FILE, 'usage-guard.json': JSON.stringify({ active: true, resets_at: T0 / 1000 + 90 }) })
    await $.session.start(START)
    await $.agent.spawn({ ...SPAWN, model: 'opus' })
    await pass(120_000)
    await $.agent.spawn({ ...SPAWN, model: 'opus' })
    expect(spawned.map(s => s.model)).toEqual(['sonnet', 'opus'])
  })
  test('the next agent after a login with another account is not held back any more', async ($, on) => {
    const files: Record<string, string> = { ...POLICY_FILE, 'usage-guard.json': '{"active":true}' }
    const { spawned } = engine(on, files)
    await $.session.start(START)
    await $.agent.spawn({ ...SPAWN, model: 'opus' })
    files['usage-guard.json'] = '{"active":false}' // hooks/opus-guard.py, just before the agent starts
    await $.agent.spawn({ ...SPAWN, model: 'opus' })
    expect(spawned.map(s => s.model)).toEqual(['sonnet', 'opus'])
  })
  test('a failed attempt at the same file moves the next one up', async ($, on) => {
    const runs = [{ role: 'impl', ok: false, why: 'said FAIL', files: ['cart/total.ts'], words: [] }]
    const { spawned } = engine(on, { ...POLICY_FILE, 'spawn-ledger/s1.json': JSON.stringify({ runs }) })
    await $.session.start(START)
    await $.agent.spawn({ ...SPAWN, prompt: 'Repair src/cart/total.ts' })
    expect(spawned[0]?.model).toBe('opus')
  })
  test('without a policy file nothing changes', async ($, on) => {
    const { spawned } = engine(on, { 'state/plan-tier.json': '{"tier":"ultra"}' })
    await $.session.start(START)
    await $.agent.spawn({ ...SPAWN, model: 'opus' })
    expect(spawned).toEqual([{ model: 'opus', description: 'Add export' }])
  })
})

describe('model-caps at turn.step', () => {
  test('critical work thinks harder, ordinary work keeps its level', async ($, on) => {
    const { steps } = engine(on, POLICY_FILE)
    await $.session.start(START)
    await $.agent.spawn({ ...SPAWN, description: 'Fix the refund rounding' })
    await $.agent.spawn(SPAWN)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'medium', agentId: 'a1' }))
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId: 'a2' }))
    expect(steps).toEqual([{ model: 'claude-opus-5-6', effort: 'high' }, { model: 'claude-sonnet-5-6', effort: 'medium' }])
  })
  test('his word for maximum effort raises the main session and every agent, a model without levels is left alone', async ($, on) => {
    const { steps } = engine(on, { ...POLICY_FILE, ...effort('max', 'opus/xhigh') })
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'xhigh' }))
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'low', agentId: 'running' }))
    await request($.turn.step({ ...STEP, model: 'claude-haiku-4-5', agentId: 'small' }))
    await $.agent.spawn({ ...SPAWN, subagentType: 'fork', fork: true })
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'xhigh', agentId: 'a1' }))
    expect(steps.map(s => s.effort)).toEqual(['max', 'max', undefined, 'max'])
  })
  test('a level that he picks after his words ends them', async ($, on) => {
    const { steps, asked } = engine(on, { ...POLICY_FILE, ...effort('max', 'opus/medium') }, { python: '' })
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'low' }))
    expect(asked).toEqual([['own', 's1', 'opus', 'low']])
    expect(steps[0]?.effort).toBe('low')
  })
  test('when that cannot be asked, his words count', async ($, on) => {
    const { steps } = engine(on, { ...POLICY_FILE, ...effort('max') }, { python: null })
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'medium' }))
    expect(steps[0]?.effort).toBe('max')
  })
  for (const prompt of ['ultrathink about the footer', '/invoke-audit the app'])
    test(`a level for one turn is no choice: ${prompt}`, async ($, on) => {
      const { steps, asked } = engine(on, { ...POLICY_FILE, ...effort('max', 'opus/medium') }, { prompt })
      await $.session.start(START)
      await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'xhigh' }))
      expect(asked).toEqual([])
      expect(steps[0]?.effort).toBe('max')
    })
  test('his words count from the request that carries them, also in the middle of a turn', async ($, on) => {
    const files: Record<string, string> = { ...POLICY_FILE }
    const { steps } = engine(on, files)
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'medium' }))
    Object.assign(files, effort('high'))
    await request($.turn.step({ ...STEP, index: 3, model: 'claude-opus-5-6', effort: 'medium' }))
    expect(steps.map(s => s.effort)).toEqual(['medium', 'high'])
  })
  test('"normal effort" stands above a max that he picked: the saved level counts', async ($, on) => {
    const settings = { modelSettings: { 'claude-opus-5-6': { effortLevel: 'high' } } }
    const { steps } = engine(on, { ...POLICY_FILE, ...effort('usual', 'opus/max') }, { settings })
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'max' }))
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId: 'a9' }))
    expect(steps.map(s => s.effort)).toEqual(['high', 'medium'])
  })
  test('a workflow agent on the level of the main session gets the one of its role', async ($, on) => {
    const { steps } = engine(on, POLICY_FILE)
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'xhigh' }))
    await $.agent.spawn({ ...SPAWN, workflow: { runId: 'w', agentIndex: 1 } } as never)
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'xhigh', agentId: 'a1' }))
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'low', agentId: 'a1' })) // its script said so
    expect(steps.slice(1).map(s => s.effort)).toEqual(['medium', 'low'])
  })
  for (const [what, script, runs] of [
    ['an effort that the script names stays, also when it is the level of the main session', "agent('x', { effort: 'xhigh' })", ['xhigh', 'medium']],
    ['one that the script works out stays', 'agent(p, { effort: level })', ['xhigh', 'low']],
    ['one that a saved workflow names, which the script starts, stays', "await workflow('deep-look')", ['xhigh', 'medium']],
    ['where the script names none, the role decides', "agent('x', { model: 'opus' }) // effort is not set here", ['medium', 'medium']],
    ['the effort of another agent in the script is not its own', "agent('x', { label: 'Look', effort: 'xhigh' })\nagent('y', { label: 'Add export' })\nagent('z', { effort: 'low' })", ['medium', 'medium']],
  ] as const)
    test(what, async ($, on) => {
      const { steps } = engine(on, { ...POLICY_FILE, 'workflows/deep-look.js': "agent('y', { effort: \"xhigh\" })" })
      on('session.cwd', () => ({ value: '/r' }))
      on('tool.call', () => ({ result: {} }) as never)
      await $.session.start(START)
      await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'xhigh' }))
      await $.tool.call({ tool: 'Workflow', tool_use_id: 'w1', script } as never)
      await $.agent.spawn({ ...SPAWN, tool_use_id: 'w1', workflow: { runId: 'w', agentIndex: 1 } } as never)
      await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'xhigh', agentId: 'a1' }))
      await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'low', agentId: 'a1' }))
      expect(steps.slice(1).map(s => s.effort)).toEqual([...runs])
    })
  test('the pin of a project can name the least effort of its agents: the main session and a level on a call or in a script stay, his words go before it', async ($, on) => {
    const files: Record<string, string> = { ...POLICY_FILE, [WORDS]: JSON.stringify({ active: { model: 'opus', scope: 'project' }, pin_effort: 'xhigh' }) }
    const { steps, pass } = engine(on, files)
    on('session.cwd', () => ({ value: '/r' }))
    on('tool.call', () => ({ result: {} }) as never)
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'medium' }))
    await $.tool.call({ tool: 'Workflow', tool_use_id: 'w1', script: "agent('x')\nagent('y', { label: 'Look', effort: 'low' })" } as never)
    await $.tool.call({ tool: 'Agent', tool_use_id: 'c1', description: 'Add export', prompt: 'do it', effort: 'low' } as never)
    const workflow = { runId: 'w', agentIndex: 1 }
    const agents = [ // how it was started, the level of its requests, what goes out
      [{ tool_use_id: 'w1', workflow }, 'medium', 'xhigh'], [{ tool_use_id: 'w1', workflow, description: 'Look' }, 'low', 'low'],
      [{ tool_use_id: 'c1' }, 'low', 'low'], [{ tool_use_id: 'a-skill' }, 'medium', 'xhigh'],
    ] as const
    for (const [how] of agents) await $.agent.spawn({ ...SPAWN, ...how } as never)
    const all = async (): Promise<unknown[]> => {
      steps.length = 0
      for (const [i, [, effort]] of agents.entries()) await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort, agentId: `a${i + 1}` }))
      return steps.map(s => s.effort)
    }
    expect(steps[0]?.effort).toBe('medium')
    expect(await all()).toEqual(agents.map(a => a[2]))
    Object.assign(files, { [WORDS]: JSON.stringify({ active: null, effort: { level: 'high' }, pin_effort: 'xhigh' }) })
    await pass(10_000)
    expect(await all()).toEqual(['high', 'high', 'high', 'high'])
  })
  test('on a plan with a least effort every agent thinks at least that hard, whoever named another level; only his words go below it', async ($, on) => {
    const policy = { ...POLICY, tiers: { ultra: { ...POLICY.tiers.ultra, least_effort: 'xhigh' } } }
    const files: Record<string, string> = { ...POLICY_FILE, 'hooks/model-policy.json': JSON.stringify(policy) }
    const { steps, pass } = engine(on, files)
    on('session.cwd', () => ({ value: '/r' }))
    on('tool.call', () => ({ result: {} }) as never)
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'medium' }))
    await $.tool.call({ tool: 'Workflow', tool_use_id: 'w1', script: "agent('x')\nagent('y', { label: 'Look', effort: 'low' })\nagent('z', { label: 'Prove', effort: 'max' })" } as never)
    await $.tool.call({ tool: 'Agent', tool_use_id: 'c1', description: 'Add export', prompt: 'do it', effort: 'low' } as never)
    const workflow = { runId: 'w', agentIndex: 1 }
    const agents = [ // how it was started, the level of its requests, what goes out
      [{ tool_use_id: 'w1', workflow }, 'medium', 'xhigh'], [{ tool_use_id: 'w1', workflow, subagentType: 'some-plugin:reader' }, 'medium', 'xhigh'],
      [{ tool_use_id: 'w1', workflow, description: 'Look' }, 'low', 'xhigh'], [{ tool_use_id: 'w1', workflow, description: 'Prove' }, 'max', 'max'],
      [{ tool_use_id: 'gone', workflow }, 'low', 'xhigh'], // a run that was resumed: its script is not known
      [{ tool_use_id: 'c1' }, 'low', 'xhigh'], [{ tool_use_id: 'a-skill' }, 'medium', 'xhigh'], [{ tool_use_id: 'f1', subagentType: 'fork', fork: true }, 'medium', 'xhigh'],
    ] as const
    for (const [how] of agents) await $.agent.spawn({ ...SPAWN, ...how } as never)
    const all = async (): Promise<unknown[]> => {
      steps.length = 0
      for (const [i, [, effort]] of agents.entries()) await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort, agentId: `a${i + 1}` }))
      await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'low', agentId: 'nobody-announced' }))
      return steps.map(s => s.effort)
    }
    const usual = [...agents.map(a => a[2]), 'xhigh']
    expect(steps[0]?.effort).toBe('medium') // the main session is his own choice
    expect(await all()).toEqual(usual)
    for (const [words, runs] of [[{ effort: { level: 'medium' } }, usual.map(() => 'medium')], [{ effort: { level: 'usual' } }, usual],
      [{ pin_effort: 'medium' }, ['medium', 'medium', 'medium', 'max', 'medium', 'medium', 'medium', 'medium', 'medium']]] as const) {
      files[WORDS] = JSON.stringify({ active: null, ...words })
      await pass(10_000)
      expect(await all()).toEqual([...runs])
    }
  })
  test('a model and a level that he named for a part count on the calls of the lead, not in a saved workflow; a stored part reaches only its agents', async ($, on) => {
    const policy = { ...POLICY, owner_only: 'fable', tiers: { ultra: { ...POLICY.tiers.ultra, least_effort: 'xhigh' } } }
    const named = { models: ['fable'], levels: ['low'] }
    const files: Record<string, string> = { ...POLICY_FILE, 'hooks/model-policy.json': JSON.stringify(policy), [WORDS]: JSON.stringify({ active: { model: 'opus', scope: 'only', since: 5 }, named }),
      'workflows/deep-look.js': "agent('y', { model: 'fable', effort: 'low' })" }
    const { steps, spawned, pass } = engine(on, files)
    on('session.cwd', () => ({ value: '/r' }))
    on('tool.call', () => ({ result: {} }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Workflow', tool_use_id: 'w1', script: "agent('x', { model: 'fable', effort: 'low' })" } as never)
    await $.tool.call({ tool: 'Workflow', tool_use_id: 'w2', name: 'deep-look' } as never)
    await $.tool.call({ tool: 'Agent', tool_use_id: 'c1', description: 'Add export', prompt: 'do it', model: 'fable', effort: 'low' } as never)
    const workflow = { runId: 'w', agentIndex: 1 }
    const agents = [[{ tool_use_id: 'c1' }, 'fable', 'low'], [{ tool_use_id: 'w1', workflow }, 'fable', 'low'], [{ tool_use_id: 'w2', workflow }, 'opus', 'xhigh']] as const
    for (const [how] of agents) await $.agent.spawn({ ...SPAWN, ...how, model: 'fable' } as never)
    expect(spawned.map(s => s.model)).toEqual(agents.map(a => a[1]))
    const all = async (): Promise<unknown[]> => {
      steps.length = 0
      for (const i of [1, 2, 3]) await request($.turn.step({ ...STEP, model: `claude-${spawned[i - 1]!.model}-5`, effort: 'low', agentId: `a${i}` }))
      return steps.map(s => s.effort)
    }
    expect(await all()).toEqual(agents.map(a => a[2]))
    files[WORDS] = JSON.stringify({ active: null, levels: { of: { review: 'max' } } }) // "max effort for the reviews", stored by the lead
    await pass(10_000)
    expect(await all()).toEqual(['xhigh', 'xhigh', 'xhigh'])
    await $.agent.spawn({ ...SPAWN, tool_use_id: 'c4', subagentType: 'santa-reviewer' } as never)
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId: 'a4' }))
    expect(steps.at(-1)?.effort).toBe('max')
  })
  test('on a smaller plan the level in the file of an agent is nobody\'s choice: the table decides', async ($, on) => {
    const max5 = { ceiling: 'fable', roles: { ...POLICY.tiers.ultra.roles, review: 'sonnet/low' }, critical: { review: 'opus/medium' }, retry: {} }
    const files: Record<string, string> = { 'hooks/model-policy.json': JSON.stringify({ ...POLICY, tiers: { ...POLICY.tiers, max5 } }), 'state/plan-tier.json': '{"tier":"max5"}' }
    const { steps, pass } = engine(on, files)
    on('agent.list', () => ({ value: ['r1', 'r2', 'r3'].map(id => ({ id, type: 'santa-reviewer' })) }) as never)
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort: 'medium' }))
    const ask = async (agentId: string, effort: string): Promise<unknown> => {
      await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort, agentId } as never))
      return steps.at(-1)
    }
    expect(await ask('r1', 'high')).toEqual({ model: 'claude-sonnet-5-6', effort: 'low' }) // /santa-review, the file says high
    expect(await ask('r2', 'max')).toEqual({ model: 'claude-sonnet-5-6', effort: 'max' }) // the skill named a level of its own
    await $.agent.spawn({ ...SPAWN, subagentType: 'santa-reviewer', workflow: { runId: 'w', agentIndex: 1 } } as never) // of a run that was resumed
    expect(await ask('a1', 'high')).toEqual({ model: 'claude-sonnet-5-6', effort: 'low' })
    files['s1.turn.json'] = '{"task":{"critical":["payment"]}}'
    await pass(10_000)
    expect(await ask('r3', 'high')).toEqual({ model: 'opus', effort: 'medium' })
  })
  test('agents follow a main session that he set to max, not one on a lower level', async ($, on) => {
    const { steps } = engine(on, POLICY_FILE)
    await $.session.start(START)
    for (const effort of ['xhigh', 'max', 'medium'] as const) {
      await request($.turn.step({ ...STEP, model: 'claude-opus-5-6', effort }))
      await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId: 'a9' }))
    }
    expect(steps.map(s => s.effort)).toEqual(['xhigh', 'medium', 'max', 'max', 'medium', 'medium'])
  })
  test('"only" reaches an agent that was already there, never the main session', async ($, on) => {
    const { steps, env } = engine(on, { ...POLICY_FILE, ...mode({ model: 'opus', scope: 'only', since: 5 }) })
    await $.session.start(START)
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium' }))
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId: 'resumed' }))
    expect(steps.map(s => s.model)).toEqual(['claude-sonnet-5-6', 'opus'])
    expect(env['MERCY_MODEL_ROUTER']).toBe('s1')
  })
  const later = T0 / 1000 + 5
  for (const [words, said, runs] of [
    ['"use opus" reaches the running agents of the task', { model: 'opus', scope: 'turn', since: later }, 'opus'],
    ['a model for one thing does not', { model: 'opus', scope: 'turn', since: later, tied: true }, 'claude-sonnet-5-6'],
    ['what he said before the agent started does not', { model: 'opus', scope: 'only', since: 5 }, 'claude-sonnet-5-6'],
    ['"no sonnet" does', { model: null, scope: 'ban', no: [{ model: 'sonnet', roles: ['*'], since: later }] }, 'opus'],
    ['"no sonnet for the readme" does not', { model: null, scope: 'ban', no: [{ model: 'sonnet', roles: ['*'], since: later, task: true }] }, 'claude-sonnet-5-6'],
  ] as const)
    test(words, async ($, on) => {
      const files: Record<string, string> = { ...POLICY_FILE }
      const { steps, spawned, pass } = engine(on, files)
      await $.session.start(START)
      await $.agent.spawn(SPAWN)
      expect(spawned[0]?.model).toBe('sonnet')
      Object.assign(files, mode(said))
      await pass(10_000)
      await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId: 'a1' }))
      expect(steps[0]?.model).toBe(runs)
    })
  test('a skill that runs in an agent of its own has no agent.spawn: his words and a critical task count for it, too', async ($, on) => {
    const files: Record<string, string> = { ...POLICY_FILE, 's1.turn.json': '{"task":{"critical":["payment"]}}' }
    const { steps, pass } = engine(on, files)
    on('agent.list', () => ({ value: [{ id: 'review', type: 'santa-reviewer' }, { id: 'look', type: 'Explore' }] }) as never)
    await $.session.start(START)
    const ask = async (agentId: string): Promise<unknown> => {
      await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId }))
      return steps.at(-1)
    }
    expect(await ask('review')).toEqual({ model: 'opus', effort: 'high' })
    expect(await ask('look')).toEqual({ model: 'claude-sonnet-5-6', effort: 'medium' }) // it judges nothing
    Object.assign(files, mode({ model: 'opus', scope: 'only', since: 5 }))
    await pass(10_000)
    expect(await ask('look')).toEqual({ model: 'opus', effort: 'medium' })
  })
  test('what is shown of a running agent follows', async ($, on) => {
    const files: Record<string, string> = { ...POLICY_FILE }
    const { pass } = engine(on, files)
    on('tool.call', () => ({ result: { agentId: 'a1', resolvedModel: 'claude-sonnet-5-6' } }) as never)
    await $.session.start(START)
    await $.agent.spawn(SPAWN)
    await $.tool.call({ tool: 'Agent', tool_use_id: 't1', subagent_type: 'implementation-engineer', description: 'Add export', prompt: 'Do it' } as never)
    Object.assign(files, mode({ model: 'opus', scope: 'only', since: later }))
    await pass(10_000)
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId: 'a1' }))
    const { result } = await $.tool.call({ tool: 'mcp__mercy__session_state' } as never)
    expect(JSON.parse(result as string).agents.running).toEqual([{ type: 'implementation-engineer', description: 'Add export', model: 'opus' }])
  })
  test('an agent started on his model stays on the engine\'s fallback', async ($, on) => {
    const { steps } = engine(on, { ...POLICY_FILE, ...mode({ model: 'opus', scope: 'only' }) })
    await $.session.start(START)
    await $.agent.spawn(SPAWN)
    await request($.turn.step({ ...STEP, model: 'claude-sonnet-5-6', effort: 'medium', agentId: 'a1' }))
    expect(steps[0]?.model).toBe('claude-sonnet-5-6')
  })
})
