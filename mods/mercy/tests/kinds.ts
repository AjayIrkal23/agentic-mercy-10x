// `analyze` with its kinds as flags, so that the command tables in the tests stay readable.

import type { CommandInfo } from '../hooks/lib/commands'
import { analyze as real } from '../hooks/lib/commands'
import type { Shell } from '../hooks/lib/tools'

type Flags = { isServer: boolean; isWatch: boolean; isCommit: boolean; isPush: boolean }

export function analyze(command: string, background = false, shell: Shell = 'bash'): CommandInfo & Flags {
  const info = real(command, background, 0, shell)
  const has = (k: CommandInfo['kinds'][number]): boolean => info.kinds.includes(k)
  return { ...info, isServer: has('server'), isWatch: has('watch'), isCommit: has('git-commit'), isPush: has('git-push') }
}
