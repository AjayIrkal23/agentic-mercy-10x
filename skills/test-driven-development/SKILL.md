---
name: test-driven-development
description: "When a test comes first and what a useful one looks like: failing test, smallest code, one-shot runs, bug reproduced before the fix. Use when implementing logic, an endpoint or a hook, or fixing a bug. Not for copy, styling or config. Go: golang-testing. React: vitest-rtl."
---
# Test first

New logic and bug fixes start with a test that fails without the change. Run it once and read the failure: it should fail because the
behaviour is missing, not because of a typo or an import. Then write the smallest code that passes, then tidy up while it stays green.

One behaviour at a time. A batch of tests written ahead checks what you imagined, not what the code turned out to need.

## Which tests are worth writing

- Behaviour through the public surface: the route with `inject()`, the service with its real inputs, the component by role. If a
  refactor breaks the test but not the behaviour, the test was wrong.
- The refusals: wrong role, another company's id, empty and oversized input, the same request twice.
- Money, permissions, dates and time zones (his servers run on India time), rounding, and anything he reported twice.
- For a bug: the exact input he saw. Keep the test.
- No test for copy, styling, config, generated files or a getter.

## Traps

- **A test that cannot fail.** Break the code on purpose once. A mock that returns what the assertion expects proves nothing: mock the
  network, the clock or the payment provider, never the thing under test.
- **Watch mode never ends.** `npx vitest run <file>`, `go test ./pkg -run X -race`, `python3 -m pytest path -q`.
- In a bug fix, do not weaken an existing assertion to get to green. If an old test is wrong, say why.
- No sleeps, no real network, no order between tests, a fixed clock and a fixed random seed.
- Run the narrow test while working and the package's full command once at the end. Report the last line as it is, and name failures
  that were there before.

Where the test goes: beside the code or in `__tests__/`, as the repository does.
