// mercy: what a hook script cannot do for agentic-mercy-10x, as one Claude Code mod: the pane
// and band, alerts, the repo brain, the model of every subagent, and going on after a stop.
// Every rule that matters works without it (the Python hooks in ../../../hooks).
//
// Every feature registers here in a fixed order (registration order is nesting order:
// earlier hooks run outside later ones). A feature whose setup throws is skipped and
// recorded; the others still load. Each registerX(on) is called by name: the validator
// follows `on` only through direct calls to functions it can see.

import type { Register } from 'claude-code'

import { registerAlerts } from './features/alerts'
import { registerCmds } from './features/cmds'
import { registerDeck } from './features/deck'
import { registerLifecycle } from './features/lifecycle'
import { registerMemwatch } from './features/memwatch'
import { registerModelCaps } from './features/model-caps'
import { registerTools } from './features/mtools'
import { registerPrompts } from './features/prompts'
import { registerPulse } from './features/pulse'
import { registerRestyle } from './features/restyle'
import { registerResume } from './features/resume'
import { registerStandup } from './features/standup'
import { registerToolflow } from './features/toolflow'
import { noteError, parseOptions, rt } from './lib/runtime'

function failed(name: string, err: unknown): void {
  rt.health.features[name] = 'error'
  noteError(`register ${name}`, err)
}

export const register: Register = (on, options) => {
  rt.options = parseOptions(options)
  try {
    registerLifecycle(on)
  } catch (err) {
    failed('lifecycle', err)
  }
  try {
    registerModelCaps(on)
  } catch (err) {
    failed('modelCaps', err)
  }
  try {
    registerToolflow(on)
  } catch (err) {
    failed('toolflow', err)
  }
  try {
    registerTools(on)
  } catch (err) {
    failed('tools', err)
  }
  try {
    registerPrompts(on)
  } catch (err) {
    failed('prompts', err)
  }
  try {
    registerResume(on)
  } catch (err) {
    failed('resume', err)
  }
  try {
    registerPulse(on)
  } catch (err) {
    failed('pulse', err)
  }
  try {
    registerDeck(on)
  } catch (err) {
    failed('deck', err)
  }
  try {
    registerStandup(on)
  } catch (err) {
    failed('standup', err)
  }
  try {
    registerMemwatch(on)
  } catch (err) {
    failed('memwatch', err)
  }
  try {
    registerAlerts(on)
  } catch (err) {
    failed('alerts', err)
  }
  try {
    registerCmds(on)
  } catch (err) {
    failed('cmds', err)
  }
  try {
    registerRestyle(on)
  } catch (err) {
    failed('restyle', err)
  }
}
