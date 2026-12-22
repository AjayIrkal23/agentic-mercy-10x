import { describe, expect, test } from 'claude-code/testing'

import type { Runner, World } from './world'
import { boot, cmd, world } from './world'

// Alerts end to end: what plays and what is shown on Linux and on Windows.

const LONG = { reason: 'answer', answer: '## All tests pass.\nDetails', durationMs: 70_000, isAborted: false } as const
const WAIT = { message: 'Claude needs your permission to use Bash', title: 'Permission needed', notification_type: 'permission_prompt' } as const
const errors = async ($: Runner): Promise<number> => Number(/health: (\d+) hook errors/.exec(await cmd($, 'mercy', 'status'))?.[1])
const powershell = (w: World) => w.calls.filter(c => /powershell/i.test(c.argv[0] ?? ''))

describe('Linux', () => {
  test('a long answer plays the done sound and notifies; a short one and quiet mode stay silent', async ($, on) => {
    const w = world(on)
    await $.turn.complete({ ...LONG, turnId: 't1' })
    await w.clock.advance(10)
    expect(w.runs).toContain('canberra-gtk-play -i complete -d claude-code')
    expect(w.runs.some(r => r.startsWith('notify-send') && r.includes('All tests pass.'))).toBe(true)
    expect(w.toasts.some(t => t.startsWith('✓ done in 1m10s'))).toBe(true)
    w.runs.length = 0
    await w.clock.advance(5000)
    await $.turn.complete({ ...LONG, durationMs: 3000, turnId: 't2' })
    await w.clock.advance(10)
    expect(w.runs.some(r => r.startsWith('canberra'))).toBe(false)
    await cmd($, 'ui', 'quiet')
    await $.turn.complete({ ...LONG, durationMs: 90_000, turnId: 't3' })
    await w.clock.advance(10)
    expect(w.runs.some(r => r.startsWith('canberra') || r.startsWith('notify-send'))).toBe(false)
  })
  test('a permission wait plays the input sound and sends a critical notification', async ($, on) => {
    const w = world(on)
    await $.classic.Notification(WAIT as never)
    await w.clock.advance(10)
    expect(w.runs).toContain('canberra-gtk-play -i message-new-instant -d claude-code')
    expect(w.runs.some(r => r.startsWith('notify-send') && r.includes('-u critical'))).toBe(true)
  })
  test('without notify-send (macOS) the notification goes through osascript, with the text as arguments', async ($, on) => {
    const w = world(on, { exit: { 'notify-send': 127 } })
    await $.turn.complete({ ...LONG, answer: 'He said "done" & left', turnId: 't1' })
    await w.clock.advance(10)
    const mac = w.calls.find(c => c.argv[0] === 'osascript')?.argv ?? []
    expect(mac.slice(-2)).toEqual(['Claude Code finished in 1m10s', 'He said "done" & left'])
    expect(mac.slice(1, -2).join(' ')).not.toContain('He said')
  })
  test('a missing first player is remembered; /sound test names the ones tried', async ($, on) => {
    const w = world(on, { exit: { 'canberra-gtk-play': 1 } })
    await boot($, w)
    for (let i = 0; i < 3; i++) {
      await $.turn.complete({ ...LONG, turnId: `t${i}` })
      await w.clock.advance(10_000) // past the 3 s sound throttle
    }
    const tried = w.runs.filter(r => /^(canberra-gtk-play|pw-play)/.test(r)).map(r => r.split(' ')[0])
    expect(tried).toEqual(['canberra-gtk-play', 'pw-play', 'pw-play', 'pw-play'])
  })
  test('/sound test with no working player says which were tried', async ($, on) => {
    world(on, { exit: { 'canberra-gtk-play': 1, 'pw-play': 1, paplay: 1, afplay: 1 } })
    expect(await cmd($, 'sound', 'test')).toBe('mercy sound: no player worked (tried canberra-gtk-play, pw-play, paplay, afplay)')
  })
})

describe('Windows (OS=Windows_NT)', () => {
  test('a long turn plays the ding and sends a toast; no Linux player or notify-send is spawned', async ($, on) => {
    const w = world(on, { windows: true })
    await boot($, w)
    await $.turn.complete({ ...LONG, turnId: 't1' })
    await w.clock.advance(10)
    expect(powershell(w).find(c => c.env?.['MERCY_WAV'] === 'Windows Ding.wav')?.timeoutMs).toBe(15_000)
    const toast = powershell(w).find(c => c.env?.['MERCY_BODY'] !== undefined)
    expect(toast?.env).toMatchObject({ MERCY_TITLE: 'Claude Code finished in 1m10s', MERCY_BODY: 'All tests pass.', MERCY_URGENT: '0', MERCY_LONG: '0' })
    expect(w.runs.some(r => /^(canberra|pw-play|paplay|afplay|notify-send)/.test(r))).toBe(false)
  })
  test('a permission wait: the input sound and a reminder toast; an error turn: the error sound and a long toast', async ($, on) => {
    const w = world(on, { windows: true })
    await boot($, w)
    await $.classic.Notification(WAIT as never)
    await w.clock.advance(10)
    expect(powershell(w).some(c => c.env?.['MERCY_WAV'] === 'Windows Notify System Generic.wav')).toBe(true)
    expect(powershell(w).find(c => c.env?.['MERCY_BODY'] !== undefined)?.env).toMatchObject({ MERCY_TITLE: 'Permission needed', MERCY_URGENT: '1' })
    w.calls.length = 0
    await w.clock.advance(5000)
    await $.turn.complete({ reason: 'error', answer: 'API Error: 529 overloaded', durationMs: 5000, isAborted: false, turnId: 't1' })
    await w.clock.advance(10)
    expect(powershell(w).some(c => c.env?.['MERCY_WAV'] === 'Windows Error.wav')).toBe(true)
    expect(powershell(w).find(c => c.env?.['MERCY_BODY'] !== undefined)?.env).toMatchObject({ MERCY_BODY: 'API Error: 529 overloaded', MERCY_URGENT: '0', MERCY_LONG: '1' })
  })
  test('PowerShell runs by its absolute path when SystemRoot is known, by name otherwise', async ($, on) => {
    const w = world(on, { windows: true, systemRoot: 'X:\\Win' })
    await boot($, w)
    await $.turn.complete({ ...LONG, turnId: 't1' })
    await w.clock.advance(10)
    expect(powershell(w).length).toBeGreaterThanOrEqual(2)
    expect(powershell(w).every(c => c.argv[0] === 'X:\\Win\\System32\\WindowsPowerShell\\v1.0\\powershell.exe')).toBe(true)
  })
  test('/sound test names the player of this OS', async ($, on) => {
    const w = world(on, { windows: true })
    await boot($, w)
    expect(await cmd($, 'sound', 'test')).toBe('mercy sound test: done, input, error via powershell.exe; alerts are on')
  })
  test('a failing player and toast are recorded once each, not per alert', async ($, on) => {
    const w = world(on, { windows: true, exit: { 'powershell.exe': 1 } })
    await boot($, w)
    const before = await errors($)
    for (const turnId of ['t1', 't2']) {
      await $.turn.complete({ ...LONG, turnId })
      await w.clock.advance(10_000)
      expect(await errors($)).toBe(before + 2)
    }
    expect(await cmd($, 'mercy', 'status')).toMatch(/\(last: (sound|notify): exit 1: boom/)
  })

  const players = (w: World) => w.calls.filter(c => c.env?.['MERCY_WAV'] || c.env?.['MERCY_SYS']).map(c => (c.env?.['MERCY_WAV'] ? 'WAV' : 'SYS'))
  test('one failure of the wav player does not demote it; three in a row do', async ($, on) => {
    let failures = 1
    const w = world(on, { windows: true, spawn: (_a, env) => (env?.['MERCY_WAV'] && failures-- > 0 ? 1 : undefined) })
    await boot($, w)
    const turns = async (n: number): Promise<string[]> => {
      w.calls.length = 0
      for (let i = 0; i < n; i++) {
        await $.turn.complete({ ...LONG, turnId: `t${i}` })
        await w.clock.advance(10_000)
      }
      return players(w)
    }
    expect(await turns(3)).toEqual(['WAV', 'SYS', 'WAV', 'WAV'])
    failures = 99
    expect(await turns(4)).toEqual(['WAV', 'SYS', 'WAV', 'SYS', 'WAV', 'SYS', 'SYS'])
  })
})
