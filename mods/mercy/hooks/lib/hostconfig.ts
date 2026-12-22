// Pure: where `hooks/` sits relative to the mod, and which interpreter the rendered
// settings use to run its scripts.

/** `~/.claude/mods/mercy` → `~/.claude/hooks`, keeping the platform's separator. */
export function hooksDirFrom(pluginRoot: string): string {
  const sep = pluginRoot.includes('\\') && !pluginRoot.includes('/') ? '\\' : '/'
  const parts = pluginRoot.replace(/[\\/]+$/, '').split(/[\\/]/)
  return [...parts.slice(0, -2), 'hooks'].join(sep)
}

/** The interpreter argv in front of `dispatch.py` in a rendered settings hook command. */
function interpreterFrom(command: string): string[] | undefined {
  const tokens = command.match(/"[^"]*"|'[^']*'|\S+/g) ?? []
  const at = tokens.findIndex(t => /dispatch\.py["']?$/.test(t))
  if (at <= 0) return undefined
  // an unquoted profile path with a space splits into tokens: the interpreter ends where a path starts
  const path = tokens.findIndex((t, i) => i > 0 && /^(?:[A-Za-z]:[\\/]|\/|~)/.test(t))
  return tokens.slice(0, path < 0 ? at : Math.min(at, path)).map(t => t.replace(/^["']|["']$/g, ''))
}

type HookGroups = Record<string, Array<{ hooks?: Array<{ command?: string }> }>>

/** The interpreter argv in front of `dispatch.py` in the rendered PreToolUse hooks. */
export function pythonFrom(settings: unknown): string[] | undefined {
  const hooks = (settings as { hooks?: HookGroups }).hooks ?? {}
  for (const group of hooks['PreToolUse'] ?? []) {
    for (const h of group.hooks ?? []) {
      const argv = h.command ? interpreterFrom(h.command) : undefined
      if (argv) return argv
    }
  }
  return undefined
}
