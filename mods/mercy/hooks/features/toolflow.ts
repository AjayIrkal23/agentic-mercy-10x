// Every tool call, main loop and subagents alike, goes into the session ledger. The one
// thing the model hears from here: a command that failed three times with the same error,
// told to the agent that ran it.

import type { EngineInterface, On } from 'claude-code'

import { analyze, commandKey, errorSignature, loopNote } from '../lib/commands'
import { answered } from '../lib/evidence'
import { recordAgentEnd, recordAgentStart, recordCommand, recordEdit, recordSkill, recordTool } from '../lib/ledger'
import { targetPath, WRITE_TOOLS } from '../lib/paths'
import { noteError, rt, ui } from '../lib/runtime'
import { snapshot } from '../lib/snap'
import { isShellTool, shellOf } from '../lib/tools'
import { statusText } from '../lib/views'

const LEDGER = { plugin: 'mercy', key: 'ledger' } as const
const SKILL_MD = /[\\/]skills[\\/]([^\\/]+)[\\/]SKILL\.md$/

function argsOf(e: Record<string, unknown>): Record<string, unknown> {
  const { tool: _tool, tool_use_id: _id, agentId: _agent, ...input } = e
  return input
}

async function flush($: EngineInterface, now: number): Promise<void> {
  if (now - rt.lastFlush < 700) return
  rt.lastFlush = now
  await $.state.set(LEDGER, rt.ledger)
  if (ui().status) $.ui.status(statusText(snapshot(now)))
}

type AgentResult = { agentId?: string; totalTokens?: number; totalToolUseCount?: number; totalDurationMs?: number; resolvedModel?: string }

export function registerToolflow(on: On): void {
  on('tool.call', async ($, e, next) => {
    const started = await $.clock.now()
    const input = argsOf(e as unknown as Record<string, unknown>)
    const agent = e.agentId ?? ''
    if (e.tool === 'Agent') {
      recordAgentStart(rt.ledger, {
        toolUseId: e.tool_use_id,
        type: typeof input['subagent_type'] === 'string' ? input['subagent_type'] : 'general-purpose',
        description: typeof input['description'] === 'string' ? input['description'] : '',
        model: typeof input['model'] === 'string' ? input['model'] : undefined,
        background: input['run_in_background'] !== false,
        startedAt: started,
      })
    }
    const r = await next(e)
    let note: string | undefined
    try {
      const now = await $.clock.now()
      const answer = isShellTool(e.tool) && r.isError === true && answered(String(input['command'] ?? ''), r.text)
      const failed = r.deny !== undefined || (r.isError === true && !answer)
      recordTool(rt.ledger, e.tool, failed)
      if (r.deny === undefined) {
        const staged = (r.result as { staged?: boolean } | undefined)?.staged === true
        const path = targetPath(input)
        if (WRITE_TOOLS.has(e.tool) && !failed && !staged && path) recordEdit(rt.ledger, path, now, agent)
        if (isShellTool(e.tool) && typeof input['command'] === 'string') {
          const info = analyze(input['command'], input['run_in_background'] === true, 0, shellOf(e.tool))
          const open = answer && info.verify.length > 0 // the check before the search passed or failed: nobody can say
          const fail = open ? undefined : recordCommand(rt.ledger, {
            key: commandKey(input['command']), command: input['command'].slice(0, 200), kinds: info.kinds, verify: info.verify,
            ok: !failed, at: now, ms: now - started, turn: rt.ledger.turn, agent, error: failed ? errorSignature(r.text ?? '') : undefined,
          })
          note = fail ? loopNote(fail) : undefined
        }
        if (e.tool === 'Skill' && typeof input['skill'] === 'string') recordSkill(rt.ledger, input['skill'])
        const skill = e.tool === 'Read' && path ? SKILL_MD.exec(path)?.[1] : undefined
        if (skill) recordSkill(rt.ledger, skill)
        if (e.tool === 'Agent') {
          const res = (r.result ?? {}) as AgentResult
          const run = rt.ledger.agents.find(a => a.toolUseId === e.tool_use_id)
          if (run && res.agentId) run.id = res.agentId
          if (run && res.resolvedModel) run.model = res.resolvedModel
          if (res.totalDurationMs !== undefined || failed) {
            recordAgentEnd(rt.ledger, e.tool_use_id, { endedAt: now, ok: !failed, tokens: res.totalTokens, tools: res.totalToolUseCount })
          }
        }
      }
      await flush($, now)
    } catch (err) {
      noteError('toolflow', err)
    }
    return !note || r.deny !== undefined ? r : { ...r, context: [...(r.context ?? []), note] }
  })
}
