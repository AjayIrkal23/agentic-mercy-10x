---
name: fix-lint-format
description: "Fixing lint, format and type errors: which command to run where, and the changed defaults of TypeScript 6 and 7, ESLint 10 and golangci-lint 2. Use when CI is red on style or types, after an upgrade of a linter or compiler, or when editing their config."
paths:
- '**/.golangci.y*ml'
- '**/eslint.config.*'
- '**/.eslintrc*'
- '**/biome.json'
- '**/.prettierrc*'
- '**/tsconfig*.json'
---
# Lint, format and types

Run the commands the repository declares (`package.json` scripts, `Makefile`, CI), from the package that owns the change: a client
lint does not check the server. Format first, then lint, then types, then the tests of what you touched. Fix the cause; a disabled
rule needs a reason in the comment. If an error was there before your change, say so.

## Changed defaults

- **TypeScript 6 and 7:** `types` defaults to `[]` (list `node`, `vite/client` yourself), `strict` to `true`, `rootDir` to `./`;
  `baseUrl`, `moduleResolution: node10` and target `es5` are gone. TypeScript 7 has no `tsserver.js`, and typescript-eslint supports
  up to 6.0.
- **ESLint 10:** only flat config (`eslint.config.*`); `.eslintrc*` is no longer read.
- **golangci-lint:** versions 1 and 2 reject each other's config file. Look at `golangci-lint version` and at what CI installs; both
  forms are in `golang-patterns`.

He uses ESLint and Prettier. Biome or oxlint only where a repository already has them.
