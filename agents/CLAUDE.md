# `agents/`: the thirteen agents

| File | Takes |
|---|---|
| `backend-implementor-specialist.md` | server code, migrations, data repair |
| `frontend-implementor-specialist.md` | client code: behaviour and data |
| `implementation-engineer.md` | tooling, refactoring, tests, joining both sides |
| `frontend-uiux-designer.md` | how something looks; critique of a design |
| `debug-detective.md` | unknown causes, and what is slow |
| `planning-director.md` | specification and plan |
| `researcher.md` | sources outside the code |
| `audit-specialist.md` | the state of a module or repository |
| `santa-reviewer.md` | one review of a finished change |
| `security-sentinel.md` | access, input, private data |
| `qa-verifier.md` | proof that finished work works |
| `release-engineer.md` | deploys and servers |
| `media-producer.md` | video, images, voice |

What the files do not show:

- Claude starts an agent because of its `description`. It holds the situation in the owner's words; what the agent is like belongs in the body.
- Docs, clean-up and tests of a change belong to the agent that makes it. A new agent needs a kind of work that none of these covers.
- `model` and `effort` repeat the ultra column of `hooks/model-policy.json`. Change them there first. On a smaller plan `hooks/opus-guard.py` puts the
  level of its own column on every call.
- In `tools`, only a full tool name, `mcp__server` or `mcp__server__*` works. `mcp__serv*` and `mcp__server__get_*` match nothing, a missing
  tool is skipped, and an unknown field is ignored, each without a message (tried on Claude Code 2.1.354).
- With `ToolSearch` in the list, the tools of deferred servers cost only their names. Without it they are loaded in full.
- `release-engineer` has a deny list, because hosting servers have a different name in every project.
- Tool names are case sensitive and the claude.ai connector is seen as `claude_ai_Higgsfield` and as `claude_ai_higgsfield`: every list and denial
  names both.
- `omitClaudeMd` also drops the project's `CLAUDE.md`; these agents are told to read the part they need.
- A skill with `paths:` is not preloaded. The structure skills of the implementors must therefore stay without it.
- Lines that every agent needs are in `hooks/subagent-context.py`, not in thirteen files.
