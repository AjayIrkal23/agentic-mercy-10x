---
name: golang-patterns
description: "Go rules of the owner plus what changed in Go 1.22 to 1.26: errors, context, goroutines that end, shutdown, timeouts, lint config for golangci-lint 1 and 2. Use when writing or reviewing Go code or a .golangci.yml. File layout is in scaffold-standards, tests in golang-testing."
paths:
- '**/*.go'
- '**/go.mod'
- '**/.golangci.y*ml'
---
# Go patterns

Where files go is decided by `scaffold-standards` (`internal/routes`, `controllers`, `services`, `schemas`, `types`, `models`), not by the
usual `handler/service/repository` layout.

## Rules

- **Errors:** wrap with context and `%w` (`fmt.Errorf("load user %d: %w", id, err)`); compare with `errors.Is` / `errors.As`
  (`errors.AsType` from 1.26), never by string. Handle or return an error once, not both. No `panic` for control flow.
- **Context:** `ctx context.Context` is the first parameter of anything that does I/O or can block. Never store it in a struct.
- **Interfaces** are small and declared where they are used. Accept interfaces, return structs.
- **No package-level mutable state** and no `init()` with side effects; pass dependencies to constructors.
- **Every goroutine has an end:** it selects on `ctx.Done()` or its channel closes. Use `errgroup` for work that can fail together.
- **Timeouts** on every `http.Client` and `http.Server`; the zero value waits for ever.
- Shutdown: `signal.NotifyContext`, then `srv.Shutdown(ctx)` with a deadline.
- Security: parameterised SQL only, `crypto/rand` for secrets, input checked at the handler.

## What the version decides (`go` line in `go.mod`)

- 1.22: loop variables are per iteration. Remove `i := i` and `tt := tt`.
- 1.24: `for b.Loop()` in benchmarks. 1.25: `wg.Go(func() { ... })` and `testing/synctest`.
- `go fix ./...` rewrites older code to the newer forms; read the diff.

## Traps

- A nil pointer inside a non-nil interface is not `nil`: return a plain `nil` error.
- `defer` in a loop runs at the end of the function, not of the iteration.
- Appending to a slice that shares its array changes the other slice; `slices.Clone` first.
- Reading and writing a map from two goroutines crashes the process.
- `defer resp.Body.Close()` only after the error check, and read the body to the end or the connection is not reused.

## Checks

`go vet ./...`, `golangci-lint run`, `go test ./... -race`, `govulncheck ./...` where installed; `make lint` when the Makefile has it.

`golangci-lint version` decides the config format, and each major rejects the other's file. Version 1 has `linters-settings:` and lists
`gofmt` and `gosimple` as linters. Version 2:

```yaml
version: "2"
linters:
  default: standard
  enable: [misspell, unconvert, unparam]
  settings:
    errcheck:
      check-type-assertions: true
    govet:
      enable: [shadow]
formatters:
  enable: [gofmt, goimports]
```

`golangci-lint migrate` converts a version 1 file; it is its own change, together with CI.
