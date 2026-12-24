---
name: graphify
description: "Questions about how modules hang together, answered from graphify's graph, and one-off graphs over folders of documents, papers, pictures or recordings. Use for \"how is X connected to Y\", what sits at the centre of a codebase, or making a mixed folder searchable."
---
# graphify

## Ask an existing graph

The graph of a code repository is built and refreshed in the background (`graphify-out/`, never committed). Pass `project_path` with the
repository root in every MCP call: without it the server answers from the graph it started with, which may be an empty one.

| Question | MCP tool | Command line |
|---|---|---|
| How does X work, what belongs to it | `query_graph` | `graphify query "<question>" --budget 1500` |
| How are A and B connected | `shortest_path` | `graphify path "A" "B"` |
| What hangs on X | `get_neighbors` | `graphify affected "X"` |
| What is at the centre | `god_nodes` | `graphify god-nodes` |

- Use words from the code (names of modules, files, types). A question in other words finds nothing even when the answer is there: look
  up the names first, then ask again.
- Edges are marked `EXTRACTED` (read from code), `INFERRED` or `AMBIGUOUS`. Only the first kind is a fact; check the others in the source.
- The graph follows the last build, and very large repositories have none. If it is missing or older than the change you ask about, use text
  search and say so.

## Build a graph over something that is not code

For a folder of PDFs, notes, pictures or recordings, when he asks for it. The installed package carries its own guide, always for the version
that is installed. This prints its path, from the program that `command -v graphify` finds:

```bash
python3 -I -c "import os,subprocess,sys; sys.path.insert(0, os.path.expanduser('~/.claude/hooks')); from lib.tool_env import python_of; subprocess.run([python_of('graphify','graphifyy','graphify'), '-I', '-c', 'import graphify,pathlib; print(pathlib.Path(graphify.__file__).with_name(\'skill.md\'))'])"
```

Details are in `skills/<platform>/references/` beside that `skill.md`. Read it and follow it, with these differences:

- No `install`, `hook install`, `claude install`, `--watch` or `--mcp`: they write settings of their own or keep running.
- No API key is needed. Do not ask for one.
- Count the files and words first. Semantic extraction spends tokens per file: above some 200 files tell him the size before you start.
- Write the output beside the source folder, not into a repository that is not ignoring it.
