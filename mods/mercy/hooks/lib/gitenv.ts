// How the mod starts git in a folder that somebody else may have made. The settings inside a repository can name programs
// that git starts by itself; Claude Code starts none of them, so the mod must not either. The same rule for Python, with the
// reasons: `hooks/lib/safe_git.py`. Change both.

const FIXED: ReadonlyArray<readonly [string, string]> = [
  ['core.fsmonitor', 'false'],
  ['core.hooksPath', '/dev/null'],
  ['safe.bareRepository', 'explicit'],
  ['log.showSignature', 'false'],
]
const FILTER_OFF: ReadonlyArray<readonly [string, string]> = [
  ['clean', ''],
  ['smudge', ''],
  ['process', ''],
  ['required', 'false'],
]
const LFS = /^git-lfs (?:clean|smudge|filter-process)(?: --skip)?(?: -- %f)?$/

/** Asks git which filters are defined, and where. Reading settings starts no program. */
export const ASK_FILTERS = ['git', 'config', '--show-scope', '--includes', '-z', '--get-regexp', '^filter\\.']

/** The filters that only this repository defines, from the answer to `ASK_FILTERS`. The user's own and git-lfs stay. */
export function ownFilters(said: string): string[] {
  const parts = said.split('\0')
  const names = new Set<string>()
  for (let i = 0; i + 1 < parts.length; i += 2) {
    const [key = '', ...value] = (parts[i + 1] ?? '').split('\n')
    const name = /^filter\.(.+)\.(?:clean|smudge|process)$/.exec(key)?.[1]
    if (name && (parts[i] === 'local' || parts[i] === 'worktree') && !LFS.test(value.join('\n'))) names.add(name)
  }
  return [...names]
}

/** The variables for every start of git. `had`: the user's own GIT_CONFIG_COUNT; those settings stay in front of ours. */
export function gitEnv(filters: readonly string[] = [], had?: string): Record<string, string> {
  const first = /^\d+$/.test(had ?? '') ? Number(had) : 0
  const pairs = [...FIXED, ...filters.flatMap(name => FILTER_OFF.map(([key, value]) => [`filter.${name}.${key}`, value] as const))]
  const env: Record<string, string> = { GIT_CONFIG_COUNT: String(first + pairs.length), GIT_ALLOW_PROTOCOL: 'none', GIT_NO_LAZY_FETCH: '1', GIT_OPTIONAL_LOCKS: '0' }
  pairs.forEach(([key, value], i) => {
    env[`GIT_CONFIG_KEY_${first + i}`] = key
    env[`GIT_CONFIG_VALUE_${first + i}`] = value
  })
  return env
}
