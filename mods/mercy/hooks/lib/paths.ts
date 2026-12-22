// Pure path helpers: which files are code, how to join and show a path, where `state/` is.

const CODE_EXT = new Set([
  'ts', 'tsx', 'js', 'jsx', 'mjs', 'cjs', 'mts', 'cts', 'py', 'go', 'rs', 'java', 'kt', 'kts', 'rb', 'php',
  'cs', 'swift', 'vue', 'svelte', 'astro', 'sql', 'c', 'cc', 'cpp', 'h', 'hpp', 'scala', 'dart', 'lua',
  'sh', 'bash', 'zsh', 'ps1', 'ex', 'exs', 'erl', 'clj', 'graphql', 'gql', 'prisma', 'proto',
])
const GENERATED = /(^|[\\/])(node_modules|dist|build|out|coverage|\.next|\.nuxt|\.svelte-kit|vendor|__pycache__|\.venv|venv|target|\.turbo|\.cache)([\\/]|$)/

/** Source code he or an agent wrote; build output and dependencies are not. */
export function isCode(path: string): boolean {
  const name = path.split(/[\\/]/).pop() ?? ''
  const dot = name.lastIndexOf('.')
  return dot > 0 && CODE_EXT.has(name.slice(dot + 1).toLowerCase()) && !GENERATED.test(path)
}

/** `/a/b/c/d.ts` → `c/d.ts`: enough to recognise a file in a narrow pane. */
export function shortPath(path: string, keep = 2): string {
  const parts = path.split(/[\\/]/).filter(Boolean)
  return parts.length <= keep ? parts.join('/') : `…/${parts.slice(-keep).join('/')}`
}

/** Path relative to root when inside it, else the path as given. */
export function relativeTo(root: string, path: string): string {
  const r = root.replace(/[\\/]+$/, '')
  return path.startsWith(`${r}/`) || path.startsWith(`${r}\\`) ? path.slice(r.length + 1) : path
}

/** The file a write tool targets, whatever its input spelling. */
export function targetPath(input: Record<string, unknown>): string | undefined {
  const v = input['file_path'] ?? input['notebook_path'] ?? input['path']
  return typeof v === 'string' && v ? v : undefined
}

export const WRITE_TOOLS: ReadonlySet<string> = new Set(['Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'mcp__lean-ctx__ctx_patch'])

/** Joins with the separator the directory already uses (Windows paths keep backslashes). */
export function join(dir: string, name: string): string {
  const sep = dir.includes('\\') && !dir.includes('/') ? '\\' : '/'
  return `${dir.replace(/[\\/]+$/, '')}${sep}${name}`
}

/** `<claude_dir>/state/<name>` from `<claude_dir>/hooks`: the OOM guard's and the model policy's shared state files. */
export function statePathFrom(hooksDir: string, name: string): string {
  return join(join(hooksDir.replace(/[\\/][^\\/]*$/, ''), 'state'), name)
}
