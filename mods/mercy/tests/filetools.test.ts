import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { describe, expect, test } from 'claude-code/testing'

import { withFileTools, withoutShellAdvice } from '../hooks/lib/filetools'

// As Claude Code 2.1.355 sends them.
const ADVICE =
  'You can do much of your work through the Bash tool when it is the simpler route: read files with cat, head, or sed -n, search with grep and find, and ' +
  'make small, mechanical file changes with sed, heredocs, or short scripts instead of the dedicated Read, Edit, or Write tools. The choice is yours: ' +
  'prefer Edit or Write when a shell edit would be fragile.'
const STOP = 'Stop only the programs that you started, by their task or process id, unless the user asks you to stop another.'
const BYPASS = 'While bypass permissions mode is active:'
const AUTO = 'While auto mode is active:'
const SHELL = 'Executes a bash command and returns its output.\n\n- `cd` carries to the next call.\n- `timeout` is in milliseconds.\n\n# Git\n- Use `gh`.'

/** What the model gets when the engine has this mode notice, or this text of a tool. */
const notice = async ($: Engine, on: On, text: string, type = 'auto_mode', agentId?: string): Promise<string | null> => {
  on('prompt.attachment', (_$, e) => ({ text: e.text }))
  return (await $.prompt.attachment({ type, text, origin: { kind: 'engine' }, ...(agentId ? { agentId } : {}) } as never)).text
}
const tool = async ($: Engine, on: On, name: string, description: string): Promise<string> => {
  on('tool.describe', (_$, e) => ({ description: e.description }))
  return (await $.tool.describe({ tool: name, description } as never)).description
}

describe('files are opened and changed with their own tools', () => {
  test('the advice to use the shell for it does not reach the model', async ($, on) => {
    expect(await notice($, on, `${BYPASS}\n\n${ADVICE}`)).toBeNull()
  })
  test('nor an agent', async ($, on) => {
    expect(await notice($, on, `${BYPASS}\n\n${ADVICE}`, 'auto_mode', 'agent-1')).toBeNull()
  })
  test('what else the notice says stays', async ($, on) => {
    expect(await notice($, on, `${AUTO}\n\n${STOP}\n\n${ADVICE}`)).toBe(`${AUTO}\n\n${STOP}`)
  })
  test('a notice without it, and any other message, stays as it is', async ($, on) => {
    expect(await notice($, on, `${AUTO}\n\n${STOP}`)).toBe(`${AUTO}\n\n${STOP}`)
  })
  test('the same words in a message of another kind are his or a file, and stay', async ($, on) => {
    expect(await notice($, on, ADVICE, 'file')).toBe(ADVICE)
  })
  test('the shell tool says which tools files have, once, and the rest of its text stays', async ($, on) => {
    const text = await tool($, on, 'Bash', SHELL)
    const [line = '', ...others] = text.split('\n').filter(l => !SHELL.split('\n').includes(l))
    expect(line).toContain('Read')
    expect(line).toContain('Edit or Write')
    expect(others).toEqual([])
    expect(text.replace(`${line}\n`, '')).toBe(SHELL)
  })
  test('where Claude Code says it itself, and on other tools, nothing is added', async ($, on) => {
    const own = SHELL.replace('- `timeout`', '- Avoid `cat` and `sed`: use the appropriate dedicated tool.\n- `timeout`')
    expect(await tool($, on, 'Bash', own)).toBe(own)
  })
  test('the text of another tool stays', async ($, on) => {
    expect(await tool($, on, 'Read', SHELL)).toBe(SHELL)
  })
})

describe('texts of another version', () => {
  test('unknown forms change nothing and break nothing', () => {
    for (const text of [null, '', 'Bash tool', `${BYPASS}\n\nUse the Bash tool for tests.`]) expect(withoutShellAdvice(text)).toBe(text)
    expect(withFileTools('One line.')).toBe('One line.')
  })
  test('the stricter form goes too', () => {
    expect(withoutShellAdvice(`${AUTO}\n\nDo your work through the PowerShell tool. Fall back to a dedicated tool only when a command fails.`)).toBeNull()
  })
})
