// Pure parser of the memory guard's state file (hooks/tools/memwatch.py writes it every 5 s).

import type { MemLevel, MemState } from '../../types'

/** A mem-pressure.json older than this reads as `ok`. */
export const MEM_STALE_MS = 30_000

function finite(v: unknown): number | undefined {
  return typeof v === 'number' && Number.isFinite(v) ? v : undefined
}

function memLevel(v: unknown): MemLevel {
  return v === 'warn' || v === 'crit' ? v : 'ok'
}

/** state/mem-pressure.json → MemState; undefined for garbage (a torn write keeps the last good state). */
export function parseMemPressure(text: string, nowMs: number): MemState | undefined {
  let d: unknown
  try {
    d = JSON.parse(text)
  } catch {
    return undefined
  }
  if (typeof d !== 'object' || d === null || Array.isArray(d)) return undefined
  const o = d as Record<string, unknown>
  const ts = (finite(o['ts']) ?? 0) * 1000
  const raw = memLevel(o['level'])
  const stale = ts <= 0 || nowMs - ts > MEM_STALE_MS
  const top: MemState['top'] = []
  for (const t of Array.isArray(o['top']) ? o['top'] : []) {
    if (typeof t !== 'object' || t === null) continue
    const r = t as Record<string, unknown>
    if (typeof r['name'] !== 'string') continue
    top.push({ name: r['name'], rssMb: finite(r['rss_mb']) ?? 0, ...(typeof r['unit'] === 'string' ? { unit: r['unit'] } : {}) })
    if (top.length >= 8) break
  }
  return {
    level: stale ? 'ok' : raw,
    rawLevel: raw,
    ts,
    stale,
    unsupported: o['unsupported'] === true,
    memAvailableMb: finite(o['mem_available_mb']),
    swapFreePct: finite(o['swap_free_pct']),
    psi: finite(o['psi_some_avg10']),
    top,
    stuck: Array.isArray(o['stuck']) ? o['stuck'].length : 0,
    shed: Array.isArray(o['shed']) ? o['shed'].length : 0,
    restorePending: o['restore_pending'] === true,
  }
}
