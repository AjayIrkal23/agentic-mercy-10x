import { describe, expect, test } from 'claude-code/testing'

import type { Deck } from '../types'
import { contextLabel, limitToasts, recapMarkdown } from '../hooks/lib/deckviews'
import { emptyLedger, recordCommand, recordEdit } from '../hooks/lib/ledger'
import { bandModel, paneRows, statusText, VIEW_KEYS, VIEWS } from '../hooks/lib/views'
import type { Snapshot } from '../hooks/lib/views'

const deck = (patch: Partial<Deck> = {}): Deck => ({ todos: [], turns: [], limits: [], prefs: {}, ...patch })
const snap = (patch: Partial<Snapshot> = {}): Snapshot => ({
  now: 60_000, ledger: emptyLedger('s', 0), brain: null, contextTokens: 312_000, contextPct: 31, costUsd: 1.2, deck: deck(), offset: 0, ...patch,
})

describe('what he sees are facts, not verdicts', () => {
  test('edited files without a check are shown, and nothing calls them unverified', () => {
    const l = emptyLedger('s', 0)
    recordEdit(l, '/r/src/a.ts', 10, '')
    const s = snap({ ledger: l })
    expect(statusText(s)).toBe('✎ 1')
    expect(statusText(snap())).toBeUndefined() // nothing to say, so no row under the prompt
    expect(bandModel(s)).toBeUndefined()
    expect(paneRows('files', s, 80)[0]).toMatch(/^● r\/src\/a\.ts/)
    const all = [statusText(s), ...VIEWS.flatMap(v => paneRows(v, s, 100)), recapMarkdown(s, s.deck)].join('\n')
    expect(all).not.toMatch(/unverified|not verified/i)
  })
  test('a passing check shows in the status, and the mark in the files view goes', () => {
    const l = emptyLedger('s', 0)
    recordEdit(l, '/r/src/a.ts', 10, '')
    recordCommand(l, { key: 'k', command: 'npm test', kinds: ['test'], verify: ['test'], ok: true, at: 30_000, ms: 5, turn: 1, agent: '' })
    expect(statusText(snap({ ledger: l }))).toContain('✓ checks 30s ago')
    expect(paneRows('files', snap({ ledger: l }), 80)[0]).toMatch(/^· /)
  })
  test('context is named in tokens: the engine compacts by tokens, not by share', () => {
    expect(contextLabel({ contextTokens: 312_000, contextPct: 31 })).toBe('312k tokens (31% of the window)')
    expect(contextLabel({ contextTokens: 0, contextPct: 31 })).toBe('31%')
    expect(bandModel(snap({ contextPct: 95 }))).toBeUndefined()
  })
})

describe('the band', () => {
  test('a command that keeps failing offers one prompt', () => {
    const l = emptyLedger('s', 0)
    for (let i = 0; i < 3; i++) recordCommand(l, { key: 'k', command: 'pytest -q', kinds: ['test'], verify: ['test'], ok: false, at: i, ms: 5, turn: 1, agent: '', error: 'E boom' })
    const b = bandModel(snap({ ledger: l }))
    expect(b?.lines[0]).toContain('failed 3×')
    expect(b?.actions[0]?.prompt).toContain('E boom')
  })
  test('a scheduled resume can be cancelled there', () => {
    const b = bandModel(snap({ resumeLabel: 'Fri 15:30' }))
    expect(b?.lines[0]).toContain('Fri 15:30')
    expect(b?.actions[0]?.command).toBe('cancel-resume')
  })
  test('the 5-hour window shows from 85 percent; its marks toast once each', () => {
    const five = (percent: number) => ({ kind: 'five_hour', percent })
    expect(bandModel(snap({ deck: deck({ limits: [five(84)] }) }))).toBeUndefined()
    expect(bandModel(snap({ deck: deck({ limits: [five(90)] }) }))?.lines[0]).toContain('5-hour usage 90%')
    expect(limitToasts([five(70)], [five(82)])).toEqual(['5-hour usage 82%'])
    expect(limitToasts([five(82)], [five(90)])).toEqual([])
  })
})

test('every view has its own key', () => {
  expect(new Set(VIEWS.map(v => VIEW_KEYS[v])).size).toBe(VIEWS.length)
  expect(Object.values(VIEW_KEYS)).not.toContain('r') // refresh
})
