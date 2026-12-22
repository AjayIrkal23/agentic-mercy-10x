# Review instructions

## Important

A finding is important when a user or the data suffers: a value that is lost, doubled or overwritten by an older one; access across
company, project or role; money or a date that comes out wrong; a request that fails under normal load; a migration that cannot be taken
back; a client that expects another shape than the server sends. Everything else is a nit, and five nits are enough.

Every finding names the line, and the input and state that make it fail. A guess from a name is not a finding.

## Do not report

- What the linter, the type check or the tests of this repository already say
- Style, naming, missing comments and "could be split", unless they hide a bug
- Generated files, lock files and copied third-party code: `<paths>`
- A check that already happens one level up, or for a state the types rule out
- A `shortcut:` comment whose stated limit is not reached
- Older problems in lines this change did not touch

## Always check

- `<a rule of this repository, for example: every query is limited to the caller's company>`
