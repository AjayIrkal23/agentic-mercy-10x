// Files are opened with Read and changed with Edit or Write, also where Claude Code advises the shell for it.
//
// In the modes `bypassPermissions` and `auto` a paragraph of its mode notice offers cat, sed and heredocs "instead of the dedicated
// Read, Edit, or Write tools", and the shell tool's text loses the line that says the opposite in every other mode. The structure
// rules (`rules/*.md` with `paths:`), the notes of a folder and every check on Edit and Write then stay out: in the first six real
// sessions of version 6, 54 files were changed by shell commands and none with Edit or Write. No setting turns the advice off (2.1.355).
// The same rule stands in CLAUDE.md and holds without the mod; here only what speaks against it goes.

const ADVICE = /\b(?:Bash|PowerShell) tool\b[^]*\bdedicated\b/
const HEAD = /^While [\w ]+ mode is active:$/
const FILES =
  "- Files are opened with Read and changed with Edit or Write, not with `cat`, `sed -i`, heredocs or scripts: the user's structure rules, " +
  'the notes of a folder and the checks after an edit come only with these tools, and the user reviews their diffs. Reading several files ' +
  'at once to find something is fine in the shell, and so is one script for the same mechanical change in many files.'

/** The mode notice without that paragraph, null when nothing else stands in it. Any other text comes back as it is. */
export function withoutShellAdvice(text: string | null): string | null {
  const parts = text?.split(/\n{2,}/) ?? []
  const kept = parts.filter(part => !ADVICE.test(part))
  if (kept.length === parts.length) return text
  return kept.every(part => !part.trim() || HEAD.test(part.trim())) ? null : kept.join('\n\n')
}

/** The shell tool's text with the line about files, unless Claude Code names the tools for files itself. */
export function withFileTools(description: string): string {
  return description.includes('dedicated tool') ? description : description.replace('\n\n', () => `\n\n${FILES}\n`)
}
