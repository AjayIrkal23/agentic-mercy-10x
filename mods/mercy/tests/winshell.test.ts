import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { describe, expect, mock, test } from 'claude-code/testing'

import { splitSegments } from '../hooks/lib/shell'
import { isShellTool, SHELL_TOOLS } from '../hooks/lib/tools'
import { isExitForwarder } from '../hooks/lib/winshell'
import { analyze } from './kinds'

// The engine lays its tool-name union per OS and only Windows has the PowerShell tool, so a bare
// 'PowerShell' literal fails tsc on Linux. Cast once here; the engine test runs it the same everywhere.
const POWERSHELL = 'PowerShell' as 'Bash'

// Windows spellings: parsed on every OS, harmless on Linux.
const servers = [
  'npm.cmd run dev', 'pnpm.cmd dev', 'npx.cmd vite', 'D:\\x\\npm.cmd run dev', 'cmd /c npm run dev', 'cmd.exe /c "npm run dev"',
  'powershell -c "npm run dev"', 'pwsh -NoProfile -Command npm run dev', 'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "npm run dev"',
  'Start-Process npm -ArgumentList "run","dev"', "Start-Process -FilePath npm.cmd -ArgumentList 'run','dev' -NoNewWindow",
  "iex 'npm run dev'", "Invoke-Expression 'npm run dev'", 'start /b npm run dev', 'wsl npm run dev', 'D:\\Py\\python.exe -m http.server',
]

describe('Windows launchers and suffixes keep their class (A1-06)', () => {
  test('every launcher spelling of a dev server is seen as one', () => {
    for (const cmd of servers) expect(analyze(cmd).isServer, cmd).toBe(true)
  })
  test('a wrapped quiet command is no server', () => {
    for (const cmd of ['cmd /c dir', 'powershell -c "Get-Date"', 'Start-Process notepad', 'npm.cmd run build']) {
      expect(analyze(cmd).isServer, cmd).toBe(false)
    }
  })
  test('git.exe commit is a commit, quoted path too', () => {
    for (const cmd of ['git.exe commit -m x', '"D:\\Program Files\\Git\\cmd\\git.exe" commit -m x']) expect(analyze(cmd).isCommit, cmd).toBe(true)
  })
  test('suffixed test, typecheck and build commands are verify evidence', () => {
    expect(analyze('npm.cmd test').verify).toEqual(['test'])
    expect(analyze('tsc.exe --noEmit').verify).toEqual(['typecheck'])
    expect(analyze('npx.cmd vitest run').verify).toEqual(['test'])
    expect(analyze('powershell -c "npm test"').verify).toEqual(['test'])
  })
})

describe('a closing backslash inside double quotes (A1-07)', () => {
  test('PowerShell "D:\\p\\" closes the quote: two segments, the server is seen', () => {
    for (const cmd of ['Set-Location "D:\\p\\"; npm run dev', 'cd "D:\\p\\" && npm run dev']) {
      expect(splitSegments(cmd), cmd).toHaveLength(2)
      expect(analyze(cmd).isServer, cmd).toBe(true)
    }
  })
  test('a bash escaped quote before a space still escapes (no swallowed tail)', () => {
    const cmd = 'echo "a \\" b"; npm run dev'
    expect(splitSegments(cmd)).toHaveLength(2)
    expect(analyze(cmd).isServer).toBe(true)
  })
})

describe('PowerShell idioms (A1-08, A1-11)', () => {
  test('$env:CI earlier in the chain makes vitest one-shot', () => {
    expect(analyze("$env:CI='1'; vitest").isWatch).toBe(false)
    expect(analyze("$env:CI='1'\nnpx vitest").kinds).toContain('test')
    expect(analyze('vitest').isWatch).toBe(true)
  })
  test('an exit-code forwarder keeps the evidence of the segment before it', () => {
    expect(analyze('npm test; if ($LASTEXITCODE -ne 0) { exit 1 }').verify).toEqual(['test'])
    expect(analyze('npm test\nif ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }').verify).toEqual(['test'])
    expect(analyze('npm test; exit $LASTEXITCODE').verify).toEqual(['test'])
    expect(analyze('npm test | Out-Null; if ($?) { exit 1 }').verify).toEqual([])
    expect(analyze('npm test; Write-Host done').verify).toEqual([])
  })
  test('a forwarder that swallows or inverts the failure gives no evidence (SANTA1-02)', () => {
    for (const cmd of [
      'npm test; if ($LASTEXITCODE -ne 0) { exit 0 }',
      'npm test; if ($LASTEXITCODE -eq 0) { exit 1 }',
      'npm test; if ($LASTEXITCODE -ne 0) { exit 0 } else { exit 1 }',
      'npm test; if ($?) { exit 1 }',
      'npm test; if (-not $?) { exit 0 }',
    ]) expect(analyze(cmd).verify, cmd).toEqual([])
  })
  test('status-preserving forwarders keep the evidence (SANTA1-02)', () => {
    for (const cmd of [
      'npm test; if ($LASTEXITCODE -ne 0) { exit 1 }',
      'npm test; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }',
      'npm test; if (-not $?) { exit 3 }',
      'npm test; if (!$?) { exit 1 }',
      'npm test; exit $LASTEXITCODE',
    ]) expect(analyze(cmd).verify, cmd).toEqual(['test'])
  })
  // SEC1-07 / A6v2-01: no absolute clock bound (it failed under load). The regex never sees a long text:
  // a candidate over the cap is refused by length, even one that would match (structural), and the work
  // grows with the input (best of 5 runs each side, so a load burst on one run cannot decide).
  const best = (f: () => void): number => {
    let m = Infinity
    for (let i = 0; i < 5; i++) {
      const t0 = performance.now()
      f()
      m = Math.min(m, performance.now() - t0)
    }
    return m
  }
  const FORWARD = (pad: number) => `if ($LASTEXITCODE -ne 0) {${' '.repeat(pad)}exit 1 }`
  test('a forwarder candidate over the length cap is refused before the regex runs (SEC1-07)', () => {
    expect(isExitForwarder(FORWARD(100))).toBe(true)
    expect(isExitForwarder(FORWARD(500))).toBe(false)
    for (const text of [`if(${'$? '.repeat(17_000)}`, `if (${'$LASTEXITCODE '.repeat(4_000)}) { exit 1 }`]) expect(isExitForwarder(text)).toBe(false)
  })
  test('classifying a long hostile command scales with its size (SEC1-07)', () => {
    const run = (unit: string, n: number) => () => void analyze(`npm test; ${unit.repeat(n)}`)
    for (const unit of ['if($? ', '$? ', '{ ', 'a{', '@\'\n', '"\\"', '(']) {
      const small = best(run(unit, 1_000))
      const big = best(run(unit, 10_000))
      expect(big, unit).toBeLessThan(40 * small + 400)
    }
  })
  test('vitest --version / --help is no watcher and no test evidence', () => {
    for (const cmd of ['vitest --version', 'vitest -v', 'vitest --help', 'vitest -h', 'npx vitest --version']) {
      expect(analyze(cmd).isWatch, cmd).toBe(false)
      expect(analyze(cmd).verify, cmd).toEqual([])
    }
  })
})

describe('the shell tool set', () => {
  test('PowerShell is a shell tool next to Bash and the lean-ctx shells', () => {
    expect([...SHELL_TOOLS].sort()).toEqual(['Bash', 'PowerShell', 'mcp__lean-ctx__ctx_shell', 'mcp__lean-ctx__shell'])
    expect(isShellTool('PowerShell')).toBe(true)
    expect(isShellTool('Edit')).toBe(false)
  })
})

describe('the PowerShell tool through the engine', () => {
  /** What the ledger counts as a passing check after one run of `command`. */
  async function proven(tool: 'Bash', command: string, $: Engine, on: On): Promise<string[]> {
    mock.clock(on, { now: 1_000_000 })
    mock.store(on)
    mock.env(on, {})
    on('tool.call', () => ({ result: 'ok' }) as never)
    await $.tool.call({ tool, command })
    const state = JSON.parse(String((await $.tool.call({ tool: 'mcp__mercy__session_state' })).result)) as { lastPassingCheck: { kinds: string[] } | null }
    return state.lastPassingCheck?.kinds ?? []
  }
  const TAIL = 'npm test 2>&1 | Select-Object -Last 20'
  test('it reports the last native command: the usual tail idiom proves the test', async ($, on) => {
    expect(await proven(POWERSHELL, TAIL, $, on)).toEqual(['test'])
  })
  test('the same text through Bash does not (a pipe masks the status there)', async ($, on) => {
    expect(await proven('Bash', TAIL, $, on)).toEqual([])
  })
  test('a Start-Process run proves nothing', async ($, on) => {
    expect(await proven(POWERSHELL, 'Start-Process npm -ArgumentList test -Wait -NoNewWindow', $, on)).toEqual([])
  })
})
