import { describe, expect, test } from 'claude-code/testing'

import { loopNote } from '../hooks/lib/commands'
import { compact, duration, meter } from '../hooks/lib/format'
import { hooksDirFrom, pythonFrom } from '../hooks/lib/hostconfig'
import { beginTurn, emptyLedger, lastEvidenceAt, loops, mcpServer, recordCommand, recordEdit } from '../hooks/lib/ledger'
import { defaultPython, isWindowsEnv } from '../hooks/lib/os'
import { isCode, shortPath, statePathFrom } from '../hooks/lib/paths'
import { holdsSecret } from '../hooks/lib/secrets'
import { pointToHisRule } from '../hooks/lib/specs'

describe('host OS (the mod has no `process`: the engine env says it)', () => {
  test('only OS=Windows_NT is Windows; unset (Linux, macOS, WSL) is not', () => {
    expect(isWindowsEnv('Windows_NT')).toBe(true)
    expect(isWindowsEnv(undefined)).toBe(false)
    expect(isWindowsEnv('Linux')).toBe(false)
    expect(isWindowsEnv('')).toBe(false)
  })
  test('the fallback interpreter is the py launcher on Windows, python3 elsewhere', () => {
    expect(defaultPython(true)).toEqual(['py', '-3'])
    expect(defaultPython(false)).toEqual(['python3'])
  })
})

describe('interpreter read from the rendered hook command', () => {
  const py = (command: string) => pythonFrom({ hooks: { PreToolUse: [{ hooks: [{ command }] }] } })
  test('an unquoted spaced profile path does not leak into the interpreter', () => {
    expect(py('py -3 C:/Users/John Smith/.claude/hooks/dispatch.py pre-tool-use')).toEqual(['py', '-3'])
    expect(py('python3 /opt/john smith/.claude/hooks/dispatch.py pre-tool-use')).toEqual(['python3'])
    expect(py('py -3 ~/my dir/.claude/hooks/dispatch.py x')).toEqual(['py', '-3'])
  })
  test('quoted and plain forms are unchanged', () => {
    expect(py('py -3 E:/work/.claude/hooks/dispatch.py pre-tool-use')).toEqual(['py', '-3'])
    expect(py('py -3 "C:/Users/John Smith/.claude/hooks/dispatch.py" pre-tool-use')).toEqual(['py', '-3'])
    expect(py('"C:/Program Files/Python314/python.exe" "C:/Users/John Smith/.claude/hooks/dispatch.py" x')).toEqual(['C:/Program Files/Python314/python.exe'])
    expect(py('py -3 D:\\Dev\\.claude\\hooks\\dispatch.py pre-tool-use')).toEqual(['py', '-3'])
  })
})

describe('ledger', () => {
  const run = { key: 'pytest', command: 'pytest', kinds: ['test' as const], verify: ['test' as const], ok: false, at: 1, ms: 5, turn: 1, agent: '', error: 'E boom' }
  test('edits remember who made them; a passing check remembers when', () => {
    const l = emptyLedger('s', 0)
    recordEdit(l, '/r/src/a.ts', 10, '')
    recordEdit(l, '/r/src/a.ts', 30, 'agent-1')
    expect(l.files['/r/src/a.ts']).toEqual({ path: '/r/src/a.ts', edits: 2, lastAt: 30, agents: ['', 'agent-1'], code: true })
    expect(lastEvidenceAt(l)).toBe(0)
    recordCommand(l, { ...run, ok: true, at: 20 })
    expect(lastEvidenceAt(l)).toBe(20)
    beginTurn(l)
    expect([l.turn, Object.keys(l.turnEdits)]).toEqual([1, []])
  })
  test('identical failures count up; another error starts over; a pass clears them', () => {
    const l = emptyLedger('s', 0)
    recordCommand(l, run)
    recordCommand(l, { ...run, at: 2 })
    expect(recordCommand(l, { ...run, at: 3 })?.n).toBe(3)
    expect(loops(l)).toHaveLength(1)
    expect(recordCommand(l, { ...run, error: 'E other' })?.n).toBe(1)
    recordCommand(l, { ...run, ok: true, at: 4 })
    expect(Object.keys(l.failures)).toEqual([])
  })
  test('two agents that each fail once are no loop', () => {
    const l = emptyLedger('s', 0)
    recordCommand(l, run)
    recordCommand(l, { ...run, agent: 'agent-1' })
    expect(recordCommand(l, { ...run, agent: 'agent-2' })?.n).toBe(1)
  })
  test('the note comes on the third and the sixth failure and states the facts only', () => {
    const at = (n: number) => loopNote({ n, sig: 'E boom', lastAt: 0, command: 'pytest -q' })
    expect([1, 2, 4, 5, 7].map(at).every(x => x === undefined)).toBe(true)
    expect(at(3)).toBe('mercy: `pytest -q` has now failed 3 times in a row with the same error: E boom')
    expect(at(6)).toContain('6 times')
  })
  test('mcp server names', () => {
    expect(mcpServer('mcp__claude_ai_Gmail__create_draft')).toBe('claude_ai_Gmail')
    expect(mcpServer('Read')).toBeUndefined()
  })
})

describe('paths, secrets, format', () => {
  test('source code is code, build output and dependencies are not', () => {
    expect(isCode('/r/src/a.tsx')).toBe(true)
    expect(isCode('/r/README.md')).toBe(false)
    expect(isCode('/r/node_modules/x/a.js')).toBe(false)
    expect(shortPath('/a/b/c/d.ts')).toBe('…/c/d.ts')
  })
  test('hooks and state folders keep the separator of the platform', () => {
    expect(hooksDirFrom('/u/.claude/mods/mercy')).toBe('/u/.claude/hooks')
    expect(statePathFrom('/u/.claude/hooks', 'x.json')).toBe('/u/.claude/state/x.json')
    expect(statePathFrom(hooksDirFrom('D:\\u\\.claude\\mods\\mercy'), 'x.json')).toBe('D:\\u\\.claude\\state\\x.json')
  })
  test('live-looking secrets are seen, documented placeholders are not', () => {
    // split so that this tracked file holds no literal key
    expect(holdsSecret(`const k = "${'AKIA' + 'ABCDEFGHIJKLMNOP'}"`)).toBe(true)
    expect(holdsSecret('-----BEGIN OPENSSH ' + 'PRIVATE KEY-----')).toBe(true)
    expect(holdsSecret('const k = "AKIAIOSFODNN7EXAMPLE"')).toBe(false)
    expect(holdsSecret('const ok = "sk-short"')).toBe(false)
  })
  test('a command with a password in it is seen, one that only names it is not', () => {
    const pw = 'hunter2' + 'x9Kq'
    for (const c of [`DB_PASS=${pw} npm test`, `PGPASSWORD='${pw}' pytest -q`, `SSHPASS=${pw} sshpass -e ssh h 'npm test'`, `$env:DB_PASSWORD = "${pw}"; npm test`, `npm test -- --password ${pw}`,
      `npm test -- --api-key=${pw}`, `DATABASE_URL=postgres://app:${pw}@db.example.com/x npm test`, `curl -H "Authorization: Bearer ${pw}" http://h/x`, `curl -H 'X-Api-Key: ${pw}' http://h/x`])
      expect(holdsSecret(c), c).toBe(true)
    for (const c of ['DB_PASSWORD=$DB_PASSWORD npm test', 'TOKEN=${TOKEN} npm test', 'set PW=%DB_PASS% && npm test', 'AUTH=true npm test', 'npx eslint src/auth src/components', 'npm run test:auth src/login.test.ts',
      'pytest -k token tests/test_tokens.py', 'vitest run --passWithNoTests src/auth', 'npm test -- --token-file ./token.txt', 'BYPASS=cache npm test', 'API base URL comes from VITE_API_URL', 'auth: see src/auth/login2.ts',
      'the auth token = a JWT in a cookie'])
      expect(holdsSecret(c), c).toBe(false)
  })
  test('format', () => {
    expect(duration(950)).toBe('950ms')
    expect(duration(3400)).toBe('3.4s')
    expect(duration(125_000)).toBe('2m05s')
    expect(compact(12_345)).toBe('12k')
    expect(meter(50, 4)).toBe('▰▰▱▱')
  })
})

describe('the Agent tool text', () => {
  test('the one line points to his rule; everything around it stays', () => {
    const text = "Delegate review only when you want a second read. When in doubt, don't spawn.\n\nWhen you do spawn one, brief it."
    const out = pointToHisRule(text)
    expect(out).not.toContain("don't spawn")
    expect(out).toContain("the user's CLAUDE.md")
    expect(out.startsWith('Delegate review only')).toBe(true)
    expect(out.endsWith('When you do spawn one, brief it.')).toBe(true)
  })
  test('a text without the line comes back unchanged', () => {
    expect(pointToHisRule('Launch a new agent.')).toBe('Launch a new agent.')
  })
})
