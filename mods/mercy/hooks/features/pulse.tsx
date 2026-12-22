// The visible side: a band above the prompt only when there is something to act on,
// the /pulse pane (letter hotkeys, r refreshes), and the /mercy command.

import type { EngineInterface, On } from 'claude-code'
import { atom, read, update } from 'claude-code'

import type { PulseView } from '../../types'
import { brainSection, forgotten, storeKey } from '../lib/brain'
import { sparkCells } from '../lib/deck'
import type { Row } from '../lib/deckviews'
import { ciRows, contextLabel, gitRows, memRows, todoRows, usageRows } from '../lib/deckviews'
import { dropResume, noteError, resumeKey, rt, stopFile, ui } from '../lib/runtime'
import { snapshot } from '../lib/snap'
import { PANE_ID } from '../lib/specs'
import type { BandAction, Snapshot } from '../lib/views'
import { bandModel, paneRows, VIEW_KEYS, VIEWS } from '../lib/views'

const VIEW = atom({ plugin: 'mercy', key: 'view' } as const, 'overview' as PulseView)
const HIDDEN = atom({ plugin: 'mercy', key: 'bandHidden' } as const, false)
const LEDGER = { plugin: 'mercy', key: 'ledger' } as const
const BRAIN = { plugin: 'mercy', key: 'brain' } as const
const DECK = { plugin: 'mercy', key: 'deck' } as const

async function cancelResume($: EngineInterface): Promise<boolean> {
  if (!dropResume()) return false
  await $.store.delete(resumeKey(rt.sessionId))
  await $.fs.remove(stopFile()).catch(() => undefined) // there is none after an overload
  return true
}

async function press($: EngineInterface, a: BandAction): Promise<void> {
  try {
    if (a.prompt) await $.prompt.submit({ text: `He pressed a button of mercy: ${a.prompt}` }) // hooks/lib/prompt_text.py knows this start
    else if (a.command === 'hide') await update($, HIDDEN, () => true)
    else if (a.command === 'open-pane') await $.ui.open({ id: PANE_ID, title: 'mercy pulse' })
    else if (a.command === 'cancel-resume') await cancelResume($)
    else if (a.command === 'open-ci' || a.command === 'open-mem') {
      await update($, VIEW, () => (a.command === 'open-ci' ? 'ci' : 'memory'))
      await $.ui.open({ id: PANE_ID, title: 'mercy pulse' })
    }
  } catch (err) {
    noteError(`band ${a.key}`, err)
    $.ui.toast(`mercy: ${a.label} failed: ${err instanceof Error ? err.message : String(err)}`)
  }
}

async function forget($: EngineInterface): Promise<string> {
  if (!rt.repoRoot) return 'Not in a git repo: nothing to forget.'
  const now = await $.clock.now()
  await $.store.set(storeKey(rt.repoRoot), forgotten(rt.repoRoot, now))
  if (rt.brain) {
    rt.brain = forgotten(rt.repoRoot, now)
    rt.brainBase = forgotten(rt.repoRoot, now)
    await $.state.set(BRAIN, rt.brain)
  }
  return `Forgot everything mercy learned about ${rt.repoRoot}.`
}

function statusReport(now: number): string {
  const s = snapshot(now)
  const f = rt.health.features
  return [
    `mercy features: ${Object.entries(f).map(([k, v]) => `${k} ${v}`).join(' · ') || 'not initialised'}`,
    `session: turn ${rt.ledger.turn}, ${Object.keys(rt.ledger.files).length} files edited, ${rt.ledger.commands.length} commands, ${rt.ledger.agents.length} subagents, context ${contextLabel(s)}`,
    `repo: ${rt.repoRoot ?? '(none)'}${rt.branch ? ` @ ${rt.branch}` : ''} · brain: ${rt.brain ? `${Object.keys(rt.brain.commands).length} commands, ${rt.brain.notes.length} notes` : 'off'}`,
    s.resumeLabel ? `auto-resume scheduled for ${s.resumeLabel}` : rt.resumeAt ? 'auto-resume: Claude Code itself waits for the reset; Esc ends that' : 'auto-resume: idle',
    `model caps: ${rt.modelCaps.applied} applied${rt.modelCaps.last ? ` (last: ${rt.modelCaps.last})` : ''}`,
    `health: ${rt.health.errors} hook errors${rt.health.lastError ? ` (last: ${rt.health.lastError})` : ''}`,
  ].join('\n')
}

function viewRows(view: PulseView, s: Snapshot, width: number): Row[] {
  if (view === 'usage') return usageRows(s, width)
  if (view === 'git') return gitRows(s.deck?.git, s.now, width)
  if (view === 'ci') return ciRows(s.deck?.ci, s.now, width)
  if (view === 'todo') return todoRows(s.deck?.todos ?? [], width)
  if (view === 'today') return []
  if (view === 'memory') return memRows(s.deck?.mem, s.now, width)
  return paneRows(view, s, width).map(text => ({ text }))
}

export function registerPulse(on: On): void {
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (!ui().band || e.props.hasSurvey) return next(e)
    await $.state.get(LEDGER)
    await $.state.get(DECK)
    if (await read($, HIDDEN)) return next(e)
    const model = bandModel(snapshot(await $.clock.now()))
    if (!model) return next(e)
    // Other mods (ponytail's band) share this slot: draw theirs below ours, never replace it.
    const below = await next(e).catch(() => undefined)
    const { Box, Text, Button } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        {model.lines.map(line => (
          <Text color={line.startsWith('✗') ? 'red' : 'yellow'} wrap="truncate-end">{line}</Text>
        ))}
        <Box flexDirection="row" gap={1}>
          {model.actions.map(a => (
            <Button key={`mercy-${a.key}`} label={a.label} dimColor={a.command === 'hide'} variant={a.key === 'ci' ? 'primary' : undefined} onPress={() => void press($, a)} />
          ))}
        </Box>
        {below}
      </Box>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE_ID }, async ($, e) => {
    const view = await read($, VIEW)
    await $.state.get(LEDGER)
    await $.state.get(DECK)
    const s = snapshot(await $.clock.now())
    const width = e.props.bodyColumns
    const rows = viewRows(view, s, width)
    const els = $.ui.resolve(e)
    const { Box, Text, Button, Link, Markdown } = els
    const Raster = 'Raster' in els ? els.Raster : undefined
    const sparkWidth = Math.max(10, Math.min(60, width - 2))
    const pr = view === 'ci' ? s.deck?.ci?.pr : undefined
    const standup = view === 'today' ? s.deck?.standup : undefined
    return (
      <Box flexDirection="column">
        <Box flexDirection="row" flexWrap="wrap" gap={1}>
          {VIEWS.map(v => (
            <Button key={`tab-${v}`} label={v} hotkey={VIEW_KEYS[v]} variant={v === view ? 'primary' : 'secondary'} onPress={() => void update($, VIEW, () => v)} />
          ))}
          <Button key="refresh" label="refresh" hotkey="r" dimColor onPress={() => $.ui.invalidate('ui.render')} />
          {pr ? <Link href={pr.url} label={`PR #${pr.number}`} /> : null}
          {standup ? <Button key="copy-standup" label="copy" hotkey="y" onPress={p => void $.ui.copy({ text: standup.markdown, surface: p.surface })} /> : null}
        </Box>
        {view === 'today' ? <Markdown key="standup" text={standup?.markdown ?? "Making today's standup (first session of the day, from your commits, this session and open tasks)…"} /> : null}
        {rows.map(row =>
          row.spark && Raster ? (
            <Raster key="spark" columns={sparkWidth} rows={1} cells={sparkCells((s.deck?.turns ?? []).map(t => t.output), sparkWidth)} />
          ) : row.spark ? null : (
            <Text color={row.color} dimColor={row.dim} bold={row.bold} wrap="truncate-end">{row.text || ' '}</Text>
          ),
        )}
        {e.props.isFocused ? <Text dimColor>keys: {VIEWS.map(v => VIEW_KEYS[v]).join(' ')} switch views · r refresh · Esc back to the prompt</Text> : null}
      </Box>
    )
  })

  on('command.run', { command: 'pulse' }, async ($, e) => {
    await update($, HIDDEN, () => false)
    const want = e.args.trim().toLowerCase()
    if ((VIEWS as readonly string[]).includes(want)) await update($, VIEW, () => want as PulseView)
    const opened = await $.ui.open({ id: PANE_ID, title: 'mercy pulse' })
    return { text: opened.isPlaced ? 'mercy pulse opened.' : `mercy pulse is waiting for room: ${opened.reason}` }
  })

  on('command.run', { command: 'mercy' }, async ($, e) => {
    const arg = e.args.trim().split(/\s+/)[0] ?? ''
    const now = await $.clock.now()
    if (arg === 'brain') return { text: brainSection(rt.brain) ?? 'Nothing learned about this repo yet.' }
    if (arg === 'forget') return { text: await forget($) }
    if (arg === 'resume-cancel') return { text: (await cancelResume($)) ? 'Auto-resume cancelled.' : 'No auto-resume was scheduled.' }
    return { text: statusReport(now) }
  })
}
