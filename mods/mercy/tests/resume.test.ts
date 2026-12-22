import type { On } from 'claude-code'
import { describe, expect, mock, test } from 'claude-code/testing'

import { clockLabel, nextWallClock, ownWait, parseResetText, resumePlan, RESUME_PROMPT } from '../hooks/lib/resume'

const HOUR = 3_600_000
const DAY = 24 * HOUR
const NOW = 400 * DAY

describe('reset text', () => {
  // Sunday 2026-10-04 19:35 UTC = Monday 01:05 in Asia/Kolkata (+330)
  const now = Date.UTC(2026, 9, 4, 19, 35)
  test('a time in the zone it names, today or tomorrow', () => {
    expect(parseResetText("You've hit your session limit · resets 5:10am (Asia/Kolkata)", now, 0)).toBe(Date.UTC(2026, 9, 4, 23, 40))
    expect(parseResetText('resets 5:10am', now, 330)).toBe(Date.UTC(2026, 9, 4, 23, 40))
    expect(parseResetText('resets 05:10', now, 330)).toBe(Date.UTC(2026, 9, 4, 23, 40))
    expect(parseResetText('resets 5:10am UTC', now, 330)).toBe(Date.UTC(2026, 9, 5, 5, 10))
    expect(parseResetText('resets 5:10am GMT+5:30', now, 0)).toBe(Date.UTC(2026, 9, 4, 23, 40))
    expect(nextWallClock(Date.UTC(2026, 9, 5, 0, 0), 5, 10, 330)).toBe(Date.UTC(2026, 9, 5, 23, 40))
  })
  test('weekday and date forms of the weekly limit', () => {
    expect(parseResetText('Weekly limit reached · resets Tue 5am', now, 330)).toBe(Date.UTC(2026, 9, 5, 23, 30))
    expect(parseResetText("You've hit your weekly limit · resets Oct 9, 3:30pm (Asia/Kolkata)", now, 0)).toBe(Date.UTC(2026, 9, 9, 10, 0))
    expect(parseResetText('resets Oct 6 at 5:00am (Asia/Kolkata)', now, 0)).toBe(Date.UTC(2026, 9, 5, 23, 30))
  })
  test('a stop that arrives in the minute of the reset means now, not tomorrow', () => {
    const reset = Date.UTC(2026, 9, 4, 23, 40)
    for (const t of ['resets 5:10am', 'resets Mon 5:10am', 'resets Oct 5, 5:10am']) {
      expect(parseResetText(t, reset + 20_000, 330), t).toBe(reset)
      expect(resumePlan(reset + 240_000, { error: 'rate_limit', details: t, limits: [], offsetMinutes: 330, nativeOn: false })?.at, t).toBe(reset + 330_000)
    }
    expect(parseResetText('resets 5:10am', reset + 20 * 60_000, 330)).toBe(reset + DAY)
  })
  test('a date already past, a day without a time, or no time at all is no reset', () => {
    for (const t of ['resets Oct 1, 5am', 'resets Mon', 'no time here']) expect(parseResetText(t, now, 330), t).toBeUndefined()
  })
  test('the label names the day only when it is more than a day away', () => {
    expect(clockLabel(Date.UTC(2026, 9, 4, 23, 40), now, 330)).toBe('05:10')
    expect(clockLabel(Date.UTC(2026, 9, 9, 10, 0), now, 330)).toBe('Fri 15:30')
  })
})

describe('when to go on', () => {
  const stop = { error: 'rate_limit', limits: [], offsetMinutes: 0, nativeOn: true }
  const window = (ms: number) => ({ kind: 'five_hour', percentUsed: 100, resetsAt: new Date(NOW + ms).toISOString() })
  test('where Claude Code may act itself it gets a head start; a reset days away does not need one', () => {
    expect(resumePlan(NOW, { ...stop, limits: [window(HOUR)] })).toEqual({ at: NOW + HOUR + 300_000, native: true })
    expect(resumePlan(NOW, { ...stop, limits: [window(3 * DAY)] })).toEqual({ at: NOW + 3 * DAY + 90_000, native: false })
    expect(resumePlan(NOW, { ...stop, limits: [window(HOUR)], nativeOn: false })).toEqual({ at: NOW + HOUR + 90_000, native: false })
  })
  test('the reset named in the message wins over another window that is also full', () => {
    const details = "You've hit your session limit · resets 2:00am (UTC)" // NOW is midnight UTC
    expect(resumePlan(NOW, { ...stop, details, limits: [window(3 * DAY)], nativeOn: false })?.at).toBe(NOW + 2 * HOUR + 90_000)
  })
  test('an overload is tried again soon; an error a retry cannot fix never', () => {
    expect(resumePlan(NOW, { ...stop, error: 'overloaded' })).toEqual({ at: NOW + 180_000, native: false })
    expect(resumePlan(NOW, { ...stop, error: 'invalid_request' })).toBeUndefined()
  })
  test('a limit without a readable reset is tried twice in a row, then given up', () => {
    const at = (attempts: number) => resumePlan(NOW, { ...stop, details: 'gibberish', attempts })?.at
    expect([at(0), at(1), at(2)]).toEqual([NOW + 1_800_000, NOW + 1_800_000, undefined])
  })
})

/** A quiet engine: clock, a store the test can read, one usage limit, the stop that hooks/stop-failure-log.py saved, and a sink for prompts. */
function engine(on: On, resetMs: number, o: { settings?: Record<string, unknown>; stored?: Record<string, unknown>; env?: Record<string, string>; closed?: boolean } = {}) {
  const { settings = {}, stored = {} } = o
  const files = new Set(o.closed ? [] : ['s1.stop-failure.json'])
  const name = (path: string): string => path.split(/[\\/]/).pop() ?? ''
  on('fs.exists', (_$, e) => ({ value: files.has(name(e.path)) }))
  on('fs.remove', (_$, e) => {
    files.delete(name(e.path))
    return { value: undefined }
  })
  on('session.append', (_$, e, next) => next(e))
  const clock = mock.clock(on, { now: NOW })
  mock.env(on, { OS: 'Windows_NT', ...o.env }) // no memory guard there: no poll to step through while days pass
  const store = new Map<string, unknown>(Object.entries(stored))
  on('store.get', (_$, e) => ({ value: store.get(e.key) as never }))
  on('store.keys', () => ({ value: [...store.keys()] }))
  on('store.set', (_$, e) => {
    store.set(e.key, e.value)
    return { value: undefined }
  })
  on('store.delete', (_$, e) => {
    store.delete(e.key)
    return { value: undefined }
  })
  on('session.usage', () => ({ value: { startedAt: 0, context: { window: 200_000 }, rateLimits: [{ kind: 'seven_day', percentUsed: 100, resetsAt: new Date(NOW + resetMs).toISOString() }] } }))
  on('settings.read', () => ({ value: settings }))
  on('classic.StopFailure', () => ({}))
  on('session.start', (_$, e) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: 's1' }))
  on('session.repo', () => ({ value: undefined }) as never)
  on('tool.register', () => ({ value: undefined }) as never)
  on('command.register', () => ({ value: undefined }) as never)
  on('ui.status', () => ({ value: undefined }))
  on('ui.open', () => ({ value: { isPlaced: true } }) as never)
  on('turn.start', (_$, e) => ({ turnId: e.turnId }))
  const toasts: string[] = []
  on('ui.toast', (_$, e) => {
    toasts.push(e.text)
    return { value: undefined }
  })
  const sent: string[] = []
  on('prompt.submit', (_$, e) => {
    sent.push(e.text)
    return { text: e.text }
  })
  return { clock, store, toasts, sent, files }
}

const start = { cwd: '/r', surface: 'terminal', isInteractive: true } as const
/** A row that Claude Code writes into the conversation for him, not for the model. */
const notice = (text: string) => ({ message: { type: 'system', name: 'informational', content: [{ type: 'text', text }] }, door: 'notice', origin: { kind: 'engine' }, uuid: 'u1' }) as never

describe('going on after a stop', () => {
  test('a weekly limit days away: one prompt after the reset, not before, and he is told', async ($, on) => {
    const { clock, sent, toasts } = engine(on, 3 * DAY)
    await $.session.start(start)
    await $.classic.StopFailure({ error: 'rate_limit' })
    expect(toasts.join()).toContain('continues by itself')
    await clock.advance(3 * DAY) // reset, but not yet the 90 s after it
    expect(sent).toEqual([])
    await clock.advance(2 * 60_000)
    expect(sent).toEqual([RESUME_PROMPT])
  })
  test('a reset within a day: when Claude Code goes on by itself, there is no second prompt', async ($, on) => {
    const { clock, sent, toasts } = engine(on, HOUR)
    await $.session.start(start)
    await $.classic.StopFailure({ error: 'rate_limit' })
    expect(toasts).toEqual([])
    await clock.advance(HOUR + 60_000)
    await $.turn.start({ text: '', turnId: 't2' }) // its own continuation
    await clock.advance(HOUR)
    expect(sent).toEqual([])
  })
  test('when it does not (Remote Control on, or three times in a row), the mod does, minutes later', async ($, on) => {
    const { clock, sent } = engine(on, HOUR)
    await $.session.start(start)
    await $.classic.StopFailure({ error: 'rate_limit' })
    await clock.advance(HOUR + 4 * 60_000)
    expect(sent).toEqual([])
    await clock.advance(2 * 60_000)
    expect(sent).toEqual([RESUME_PROMPT])
  })
  test('a session served to Remote Control has no terminal and goes on all the same', async ($, on) => {
    const { clock, sent } = engine(on, HOUR, { env: { CLAUDE_CODE_ENVIRONMENT_KIND: 'bridge' } })
    await $.session.start({ ...start, isInteractive: false })
    await $.classic.StopFailure({ error: 'rate_limit' })
    await clock.advance(HOUR + 2 * 60_000)
    expect(sent).toEqual([RESUME_PROMPT])
  })
  test('a session that crashed after the stop goes on a minute after he opens it again', async ($, on) => {
    const { clock, sent } = engine(on, HOUR, { stored: { 'resume:s1': { at: NOW - HOUR, reason: 'rate_limit' } } })
    await $.session.start(start)
    await clock.advance(50_000)
    expect(sent).toEqual([])
    await clock.advance(15_000)
    expect(sent).toEqual([RESUME_PROMPT])
  })
  test('one that he closed does not: opening it again is not the wish to go on', async ($, on) => {
    const { clock, sent, store } = engine(on, HOUR, { closed: true, stored: { 'resume:s1': { at: NOW - HOUR, reason: 'rate_limit' } } })
    await $.session.start(start)
    await clock.advance(HOUR)
    expect([sent, store.has('resume:s1')]).toEqual([[], false])
  })
  test('his Esc at the limit ends the wait here and for the restore, and while Claude Code waits only its own time is shown', async ($, on) => {
    const { clock, sent, store, files } = engine(on, HOUR)
    const status = async (): Promise<string> =>
      String((await $.command.run({ command: 'mercy', args: 'status', origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 120 } })).text)
    await $.session.start(start)
    await $.session.append(notice('Usage limit reached · set to continue automatically at 9:28pm'))
    await $.classic.StopFailure({ error: 'rate_limit' })
    expect(await status()).toContain('Claude Code itself waits')
    await $.session.append(notice('Automatic continue cancelled · /rate-limit-options to wait again'))
    expect([await status().then(t => t.includes('auto-resume: idle')), store.has('resume:s1'), files.size]).toEqual([true, false, 0])
    await clock.advance(DAY)
    expect(sent).toEqual([])
  })
  test('when Claude Code gives up by itself, the mod goes on', async ($, on) => {
    const { clock, sent } = engine(on, HOUR)
    await $.session.start(start)
    await $.classic.StopFailure({ error: 'rate_limit' })
    await $.session.append(notice('Automatic continue stopped after repeated usage-limit hits · /rate-limit-options to try again'))
    await clock.advance(HOUR + 6 * 60_000)
    expect(sent).toEqual([RESUME_PROMPT])
  })
  test('that its process ended says nothing about his wish: at a shutdown the stop has to survive', () => {
    expect(ownWait('Automatic continue cancelled · Claude Code exited during the wait, so the task will not resume on its own')).toBeUndefined()
    for (const t of ['Automatic continue cancelled. Your session will wait for you instead', 'Automatic continue was turned off · this task will not resume on its own',
      'Automatic continue cancelled · this session moved to Claude Desktop']) expect(ownWait(t), t).toBe('over')
  })
  test('any main turn ends the wait; a subagent run does not', async ($, on) => {
    const { clock, sent, store } = engine(on, 3 * DAY)
    await $.session.start(start)
    await $.classic.StopFailure({ error: 'rate_limit' })
    await $.turn.start({ text: '', turnId: 't1', agentId: 'agent-1' })
    expect(store.has('resume:s1')).toBe(true)
    await $.turn.start({ text: 'back already', turnId: 't2' })
    expect(store.has('resume:s1')).toBe(false)
    await clock.advance(4 * DAY)
    expect(sent).toEqual([])
  })
  test("a subagent's API error schedules nothing, nor does a run that ends after its answer", async ($, on) => {
    const { clock, sent } = engine(on, 3 * DAY)
    await $.session.start(start)
    await $.classic.StopFailure({ error: 'overloaded', agent_id: 'agent-1' })
    await $.session.start({ ...start, isInteractive: false })
    await $.classic.StopFailure({ error: 'overloaded' })
    await clock.advance(HOUR)
    expect(sent).toEqual([])
  })
})

describe('/mercy', () => {
  const run = { origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 120 } } as const
  test('status names the features and whether something is scheduled', async ($, on) => {
    engine(on, 3 * DAY)
    await $.session.start(start)
    const text = async (args: string): Promise<string> => String((await $.command.run({ command: 'mercy', args, ...run })).text)
    expect(await text('status')).toContain('auto-resume: idle')
    await $.classic.StopFailure({ error: 'rate_limit' })
    expect(await text('status')).toContain('auto-resume scheduled for')
    expect(await text('resume-cancel')).toContain('cancelled')
    expect(await text('resume-cancel')).toContain('No auto-resume')
  })
})
