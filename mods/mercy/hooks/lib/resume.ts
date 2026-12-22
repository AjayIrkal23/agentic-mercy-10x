// Pure auto-resume timing. Claude Code itself continues an open terminal session after a usage
// limit that resets within a day (`autoContinueAtUsageLimit`). It does not in a Remote Control
// session, for a reset further away, after three times in a row, in a session that crashed
// in between, or after an API overload. So the mod plans every stop and, where Claude Code might
// act, comes a few minutes later: the first turn that starts cancels the plan, and so does he.

export type RateLimit = { kind: string; percentUsed: number; resetsAt?: string }

const GRACE_MS = 90_000
const HEAD_START_MS = 5 * 60_000
/** "resets 7am" can arrive some seconds after seven: that is now, not tomorrow. */
const JUST_NOW_MS = 10 * 60_000
const TRANSIENT_RETRY_MS = 3 * 60_000
const UNKNOWN_RETRY_MS = 30 * 60_000
const DAY_MS = 86_400_000

export const RESUME_PROMPT =
  'mercy auto-resume: what stopped the last turn (a usage limit or an API error) is over. Continue the interrupted task where it stopped. ' +
  'If you kept a progress file, read it again first. Subagents that were cut off can be continued with SendMessage; finished work stays as it is.'

/** Minutes east of UTC for an IANA zone at a moment; undefined when the zone or Intl is unavailable. */
function tzOffsetMinutes(tz: string, at: number): number | undefined {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: tz, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    }).formatToParts(new Date(at))
    const get = (type: string): number => Number(parts.find(p => p.type === type)?.value)
    const asUtc = Date.UTC(get('year'), get('month') - 1, get('day'), get('hour'), get('minute'))
    const minutes = Math.round((asUtc - Math.floor(at / 60_000) * 60_000) / 60_000)
    return Number.isFinite(minutes) ? minutes : undefined
  } catch {
    return undefined
  }
}

/** The next moment the wall clock at this offset reads h:m; one that has only just passed counts too. */
export function nextWallClock(now: number, hour: number, minute: number, offsetMinutes: number): number {
  const wall = new Date(now + offsetMinutes * 60_000)
  let at = Date.UTC(wall.getUTCFullYear(), wall.getUTCMonth(), wall.getUTCDate(), hour, minute) - offsetMinutes * 60_000
  if (at <= now - JUST_NOW_MS) at += DAY_MS
  return at
}

const DAYS = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat']
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
// resets [Mon | Oct 6,] [at] 5:10am [(Asia/Kolkata) | UTC | GMT+5:30]
const RESET = new RegExp(
  '\\bresets?\\s+(?:on\\s+)?(?:(sun|mon|tue|wed|thu|fri|sat)[a-z]*\\.?,?\\s+|' +
  '(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\\.?\\s+(\\d{1,2})(?:st|nd|rd|th)?,?\\s+)?' +
  '(?:at\\s+)?(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm)?(?:\\s*\\(([^)]+)\\)|\\s+((?:UTC|GMT)(?:[+-]\\d{1,2}(?::?\\d{2})?)?)\\b)?', 'i')

/** Minutes east of UTC for `UTC`, `GMT+5:30`, or an IANA zone. */
function zoneOffset(zone: string, now: number): number | undefined {
  const m = /^(?:UTC|GMT|Z)(?:([+-])(\d{1,2})(?::?(\d{2}))?)?$/i.exec(zone.trim())
  if (!m) return tzOffsetMinutes(zone.trim(), now)
  return (m[1] === '-' ? -1 : 1) * (Number(m[2] ?? 0) * 60 + Number(m[3] ?? 0))
}

/** Parses "resets 5:10am (Asia/Kolkata)", "resets at 17:00", "resets Mon 5am", "resets Oct 6, 5am UTC" into an epoch ms. */
export function parseResetText(text: string, now: number, hostOffsetMinutes: number): number | undefined {
  const m = RESET.exec(text)
  if (!m) return undefined
  let hour = Number(m[4])
  const minute = Number(m[5] ?? 0)
  const ampm = m[6]?.toLowerCase()
  if (ampm === 'pm' && hour < 12) hour += 12
  if (ampm === 'am' && hour === 12) hour = 0
  if (hour > 23 || minute > 59) return undefined
  const zone = m[7] ?? m[8]
  const offset = (zone ? zoneOffset(zone, now) : undefined) ?? hostOffsetMinutes
  const wall = new Date(now + offset * 60_000)
  const today = Date.UTC(wall.getUTCFullYear(), wall.getUTCMonth(), wall.getUTCDate(), hour, minute) - offset * 60_000
  if (m[1]) {
    let at = today + ((DAYS.indexOf(m[1].toLowerCase()) - wall.getUTCDay() + 7) % 7) * DAY_MS
    if (at <= now - JUST_NOW_MS) at += 7 * DAY_MS
    return at
  }
  if (m[2]) {
    const month = MONTHS.indexOf(m[2].toLowerCase())
    let at = Date.UTC(wall.getUTCFullYear(), month, Number(m[3]), hour, minute) - offset * 60_000
    if (at <= now - JUST_NOW_MS) at = Date.UTC(wall.getUTCFullYear() + 1, month, Number(m[3]), hour, minute) - offset * 60_000
    // a reset is days away, never most of a year: a date already past is stale text
    return at - now <= 32 * DAY_MS ? at : undefined
  }
  return nextWallClock(now, hour, minute, offset)
}

/** A limit without a readable reset time is retried this many times in a row, no more. */
const MAX_GUESSES = 2

/** `native`: Claude Code may continue this session by itself at the reset, so `at` leaves it a head start. */
export type Plan = { at: number; native: boolean }

/** What a stop looked like: `error` and `details` from StopFailure, the live windows, his settings. */
export type Stop = { error: string; details?: string; limits: readonly RateLimit[]; offsetMinutes: number; nativeOn: boolean; attempts?: number }

/**
 * What a row of Claude Code says about its own wait for the reset. `waits`: it has one and shows the time. `over`: he ended it, with Esc or in the
 * menu of /rate-limit-options, or took the session elsewhere. `ours`: it gave up by itself, so only the mod is left. That its process ended or
 * started again says nothing about his wish; hooks/session-ledger.py knows whether he closed the session.
 */
export function ownWait(text: string): 'waits' | 'over' | 'ours' | undefined {
  if (/\bset to continue automatically\b/.test(text)) return 'waits'
  if (/\bAutomatic continue (?:cancelled(?!\W+Claude Code)|was turned off)/.test(text)) return 'over'
  return /\bAutomatic continue (?:stopped|did not run)\b/.test(text) ? 'ours' : undefined
}

/**
 * When to go on after a turn stopped on an API error; undefined for errors a retry cannot fix.
 * The reset in the message is the limit that was hit; without one the exhausted windows decide,
 * then a fixed retry while `attempts` in a row is small.
 */
export function resumePlan(now: number, s: Stop): Plan | undefined {
  if (s.error === 'overloaded' || s.error === 'server_error') return { at: now + TRANSIENT_RETRY_MS, native: false }
  if (s.error !== 'rate_limit') return undefined
  const resets = s.limits
    .filter(l => l.percentUsed >= 99 && l.resetsAt)
    .map(l => Date.parse(l.resetsAt as string))
    .filter(t => Number.isFinite(t) && t > now)
  const reset = parseResetText(s.details ?? '', now, s.offsetMinutes) ?? (resets.length ? Math.max(...resets) : undefined)
  if (reset !== undefined) {
    const native = s.nativeOn && reset - now <= DAY_MS
    return { at: Math.max(reset, now) + (native ? HEAD_START_MS : GRACE_MS), native }
  }
  return (s.attempts ?? 0) < MAX_GUESSES ? { at: now + UNKNOWN_RETRY_MS, native: false } : undefined
}

/** `05:10` in local time, with the weekday in front when it is more than a day away. */
export function clockLabel(at: number, now: number, offsetMinutes: number): string {
  const d = new Date(at + offsetMinutes * 60_000)
  const time = `${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')}`
  const day = DAYS[d.getUTCDay()] ?? ''
  return at - now > DAY_MS ? `${day.charAt(0).toUpperCase()}${day.slice(1)} ${time}` : time
}
