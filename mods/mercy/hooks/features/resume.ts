// Continues the task after a turn was cut off by a usage limit or an API overload, wherever
// Claude Code does not do it itself (lib/resume.ts says where). A usage limit is saved, so a
// session that crashed goes on too, when he opens it again or scripts/restore_sessions.py does.
// His Esc at the limit and closing the session end the wait for all of them.

import type { EngineInterface, On } from 'claude-code'

import { duration } from '../lib/format'
import { clockLabel, ownWait, RESUME_PROMPT, resumePlan } from '../lib/resume'
import { dropResume, hostOffsetMinutes, noteError, resumeKey, rt, stopFile } from '../lib/runtime'
import { sweepable, sweepStore } from '../lib/storekeys'

const MAX_IN_A_ROW = 12

function schedule($: EngineInterface, at: number, now: number): void {
  rt.resumeTimer?.cancel()
  rt.resumeAt = at
  rt.resumeTimer = $.clock.after(Math.max(1000, at - now), () => void fire($).catch(err => noteError('auto-resume', err)))
}

async function fire($: EngineInterface): Promise<void> {
  rt.resumeTimer = undefined
  rt.resumeAt = undefined
  rt.resumeAttempts += 1
  await $.prompt.submit({ text: RESUME_PROMPT })
}

/** Drops what is stale in $.store and arms this session's saved resume again. */
async function sweep($: EngineInterface): Promise<void> {
  const now = await $.clock.now()
  const entries: Array<[string, unknown]> = []
  for (const key of await $.store.keys()) if (sweepable(key)) entries.push([key, await $.store.get(key)])
  const rearm = rt.options.autoResume === 'on' && rt.stays && (await $.fs.exists(stopFile()))
  const s = sweepStore(entries, { now, resumeKey: resumeKey(rt.sessionId), rearm })
  for (const key of s.drop) await $.store.delete(key)
  if (s.rearmAt === undefined) return
  rt.resumeSaved = true
  schedule($, s.rearmAt, now)
}

export function registerResume(on: On): void {
  on('session.start', { isInteractive: [true, false] }, async ($, e, next) => {
    try {
      await sweep($)
    } catch (err) {
      noteError('store sweep', err)
    }
    return next(e)
  })

  // what Claude Code tells him about its own wait, and the answer of its menu
  on('session.append', { door: ['notice', 'command'] }, async ($, e, next) => {
    try {
      const wait = ownWait(e.message.content.map(b => (b.type === 'text' ? b.text : '')).join(' '))
      if (wait === 'over') {
        dropResume()
        await $.store.delete(resumeKey(rt.sessionId))
        await $.fs.remove(stopFile()).catch(() => undefined)
      } else if (wait) rt.resumeNative = wait === 'waits'
    } catch (err) {
      noteError('own wait', err)
    }
    return next(e)
  })

  on('classic.StopFailure', async ($, e, next) => {
    const r = await next(e)
    try {
      if (rt.options.autoResume !== 'on' || !rt.stays || e.agent_id || rt.resumeAttempts >= MAX_IN_A_ROW) return r
      const now = await $.clock.now()
      const nativeOn = rt.interactive && (await $.settings.read({ key: 'autoContinueAtUsageLimit' }).catch(() => undefined)) !== false
      const { rateLimits } = await $.session.usage()
      const details = `${e.error_details ?? ''} ${e.last_assistant_message ?? ''}`
      const plan = resumePlan(now, { error: e.error, details, limits: rateLimits, offsetMinutes: hostOffsetMinutes(), nativeOn, attempts: rt.resumeAttempts })
      if (!plan) return r
      await $.store.set(resumeKey(rt.sessionId), { at: plan.at, reason: e.error })
      rt.resumeSaved = true
      schedule($, plan.at, now)
      if (plan.native) return r // Claude Code shows its own waiting line
      const what = e.error === 'rate_limit' ? 'usage limit' : 'the API is overloaded'
      $.ui.toast(`mercy: ${what}; this session continues by itself at ${clockLabel(plan.at, now, hostOffsetMinutes())} (in ${duration(plan.at - now)})`, { timeoutMs: 12000 })
    } catch (err) {
      noteError('auto-resume', err)
    }
    return r
  })
}
