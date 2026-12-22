---
name: codebase-intel-first
description: "Which code search answers which question in a large repository, and when an index cannot be trusted. Use before changing something shared, when tracing who calls or uses a thing across a big codebase, or when search results look incomplete."
---
# Finding things in a large codebase

| Question | Best first | Why |
|---|---|---|
| Text, definition, users of a name, or a map in a very large repository | `python3 ~/.claude/scripts/codefind.py text\|def\|uses\|map <name>` | says at the end how much of the repository it covered |
| Where does this text, route, key or message occur | text search (`rg`) | complete and always current, also in config and templates |
| Where is this function or type defined, what does it look like | jcodemunch `search_symbols`, `get_symbol_source` | exact lines instead of whole files |
| Who uses it, what breaks if it changes | jcodemunch `check_references`, `get_blast_radius`, then text search for the name | the index knows imports and uses; text search catches strings, dynamic imports and other packages |
| Which files import this file | `codefind.py uses path/to/file` | follows the aliases of each app as the compiler does; checked against 18,403 real imports, none missed |
| How do I start on this task | jcodemunch `get_ranked_context` | a ranked set within a token budget |
| How do modules hang together | graphify `query_graph`, `shortest_path` | see the skill `graphify` |
| What do the documents say | jdocmunch `search_sections` | one section instead of the file |
| Types, errors after an edit | the language server | knows the compiler's view |

One small known file: just read it.

## Can the answer be trusted?

- Coverage is stated with the index: "29,009 of 29,009 files". Anything less means that "not found" proves nothing outside it.
- jcodemunch looks at the files before each answer, and an answer without `index_refresh` is current. With it, `changed` names files that
  the answer does not know as they are now; a text search of these closes the gap. Above 5,000 code files each edit stays there until a
  later turn, because reading it into the index takes too long.
- `check_references` names up to 50 importing files and 20 text hits. `import_references_truncated` or `content_truncated` means there are
  more; `codefind.py uses <name>` counts all.
- jdocmunch does not look at the files. `get_section` shows the old text and marks it with `_freshness` `edited_uncommitted` or
  `stale_index`; search rows have no mark, and a document written in this session is missing until a later turn.
- Above 40,000 code files a repository is indexed package by package: the packages worked on last have an index, the others get one when
  work begins there. Ask with the id of the package the task touches, and start questions about the whole repository with text search.
- "Nobody uses this" needs both the index and a text search before anything is deleted or renamed.
- A name that an index file or a shared package passes on (`export … from`): ask `get_blast_radius` with `depth: 2`. By default it names only
  the index file, 1 instead of 72 users in one app, and `get_call_hierarchy` finds no callers behind such a file. `check_references` and
  `codefind.py uses <name>` find them in one step.
- `find_importers`, `get_blast_radius` and `get_call_hierarchy` do not see a web worker (`new Worker(new URL("./x.ts", import.meta.url))`), and
  the first one leaves out a file that only passes a name on. `codefind.py uses <file>` has both.
- `codefind.py uses <file>` cannot see a path that is put together at run time, or a file that a framework loads by its folder (a page, a
  route, a migration). It says so in its last line.
- Summaries in the index are written by a small model. For anything about permissions, tenants or money read the source.
- Indexes are built and refreshed in the background. If one is missing or stale, work with text search and say so; do not stop to build it.

`~/.claude` itself is not indexed: use text search and the language server there.

## Before changing something shared

List the callers, also in tests, other packages, the mobile app and generated clients. Change them together or keep the old form working.
A public endpoint, a stored field and an event have users you cannot see.
