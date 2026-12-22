---
name: golang-testing
description: "Go test commands and shapes that are easy to get wrong: race detector, table tests, httptest, golden files, fuzzing one package, coverage, CI setup. Use when writing or fixing Go tests, a benchmark or a Go CI job, or when a Go test is flaky."
paths:
- '**/*_test.go'
---
# Go testing

Tests sit beside the code in the same package (`_test.go`), never in a parallel `tests/` tree.

```bash
go test ./... -race                                   # always with -race
go test ./internal/foo -run 'TestX/case_name' -v
go test ./... -count=20 -run TestFlaky -race          # hunting a flaky test
go test -fuzz='^FuzzParseJSON$' -fuzztime=30s ./internal/parser   # exactly one package and one fuzz test
go test ./... -coverprofile=cover.out && go tool cover -func=cover.out
```

## Shapes

- Table-driven with named cases: `t.Run(tc.name, func(t *testing.T) { ... })`. Since Go 1.22 `tc := tc` is not needed.
- `t.Parallel()` in the parent and in the subtest, only when the cases share no state.
- Handlers: `httptest.NewRequest` and `httptest.NewRecorder` through the real router, so middleware and path params are covered.
  Assert the status, the envelope and one error case.
- Helpers call `t.Helper()`; cleanup goes to `t.Cleanup`; files go to `t.TempDir()`.
- Time and goroutines: `testing/synctest` (1.25) instead of `time.Sleep`.
- Golden files in `testdata/*.golden`, rewritten only by an explicit `-update` flag.
- Every function that parses outside input (UDP packets, files, JSON from devices) gets a fuzz test, with real bad packets as seeds.
- A fake is a small struct that implements the consumer's interface; no mocking framework needed.
- Benchmarks: `for b.Loop()` (1.24), compared with `benchstat` over at least ten runs.

## Traps

- `-tags` only adds build tags. It does not take generated code out of the coverage; filter the profile file for that.
- `t.Fatal` from another goroutine does not stop the test: use `t.Error` and return.
- The test cache answers "ok (cached)". `-count=1` runs it for real.

## CI

`actions/setup-go` with `go-version-file: go.mod`, then `go vet`, the linter and `go test ./... -race`. Actions pinned by SHA, as in
`shipping-and-launch`.
