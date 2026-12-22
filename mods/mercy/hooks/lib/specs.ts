// Pure declarations of what the plugin registers: model-callable tools and slash commands.

export const TOOL_SPECS = [
  {
    name: 'session_state',
    description:
      'mercy: what happened in this session so far, as JSON: files edited and which changed after the last passing check, shell commands ' +
      'with their result, repeated failures, running subagents. Useful after a compaction or a resume, when the conversation no longer holds it.',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'remember',
    description:
      'mercy: keep one durable fact about how this repository is built, tested or run (a command, a flag, a trap); later sessions here see it ' +
      'in their repo brain section. Decisions and preferences of the user belong in auto memory instead.',
    inputSchema: {
      type: 'object',
      properties: { fact: { type: 'string', description: 'One sentence. No secrets, tokens or credentials.' } },
      required: ['fact'],
      additionalProperties: false,
    },
    isDeferred: false,
  },
] as const

export const COMMAND_SPECS = [
  {
    name: 'pulse',
    description: 'mercy: open the live pane (usage, git, CI, tasks, standup, files, commands, agents, repo brain, memory)',
    argumentHint: '[overview|usage|git|ci|todo|today|files|commands|agents|brain|memory]',
  },
  { name: 'mercy', description: 'mercy: status of the mod, the repo brain, forget it, or cancel a scheduled resume', argumentHint: '[status|brain|forget|resume-cancel]' },
  { name: 'ui', description: 'mercy: UI mode and toggles (full shows everything, focus failures only, quiet the status line only)', argumentHint: '[full|focus|quiet|off|sound on|off|notify on|off|pane on|off|reset]', immediate: true },
  { name: 'wrapup', description: 'mercy: session recap card (time, cost, files, checks, agents, tasks)', immediate: true },
  { name: 'standup', description: 'mercy: standup card (made by itself each morning; pane tab s), with a Copy button' },
  { name: 'ci', description: "mercy: refresh this branch's PR checks or workflow runs and show them in the pane" },
  { name: 'sound', description: 'mercy: test the alert sounds, or turn them on or off', argumentHint: '[test|on|off]', immediate: true },
] as const

export const PANE_ID = 'mercy'

/** `$.store` key of the `/ui` and `/sound` overrides, shared by every session. */
export const PREFS_KEY = 'ui:prefs'

/** The line of the Agent tool's own text that works against his standing request to delegate. */
const NO_SPAWN = "When in doubt, don't spawn."
const HIS_RULE = 'When in doubt, follow the Delegation section of the user\'s CLAUDE.md, which is a standing request to use agents.'

/** The Agent tool's text with that one line pointing to his rule; any other text comes back as it is. */
export function pointToHisRule(description: string): string {
  return description.replace(NO_SPAWN, HIS_RULE)
}
