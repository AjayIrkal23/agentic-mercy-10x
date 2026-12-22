---
name: vitest-rtl
description: "Vitest with React Testing Library: running once instead of watch mode, role queries, userEvent, hook and Redux tests, mocks at the boundary, what changed in Vitest 4 and 5. Use when writing or fixing a component, hook or unit test, or when a test run never ends."
---
# Vitest and React Testing Library

The repository's config and helpers come first (`vitest.config.*` or the `test` block in `vite.config.*`, the setup file, a
`renderWithProviders` helper). His apps run Vitest 1 to 5: look at the major.

## Run it once

Bare `vitest` starts watch mode and never exits.

```bash
npx vitest run path/to/file.test.tsx
npx vitest run -t "rejects empty email"
```

`npm test` is fine when the script already says `vitest run`; otherwise `npm test -- --run`.

## Traps

- **A mock that proves itself.** Mock the network or the API module (`vi.mock("@/api/projects")`), not the component or hook under
  test. Break the code once and see the test go red.
- `vi.mock` is hoisted: keep it at the top level (nested calls throw in 5) and reach outer variables through `vi.hoisted`.
- Resetting: from Vitest 4 `vi.restoreAllMocks()` restores `vi.spyOn` spies only, use `mockReset` for `vi.fn`. Vitest 5 clears call
  history between tests by itself. On older majors do both in `afterEach`.
- `toBeInTheDocument` needs `@testing-library/jest-dom/vitest` imported in the setup file.
- Restore real timers after `vi.useFakeTimers()`.

## Components

- Query the way a user sees it: `getByRole("button", { name: /save/i })`, then `getByLabelText`, then `getByText`; `getByTestId` last.
- `const user = userEvent.setup(); await user.click(...)` rather than `fireEvent`.
- Async UI: `await screen.findByText(...)` or `waitFor`; no fixed sleeps. Absence: `queryBy...` with `not.toBeInTheDocument()`.

## Hooks and Redux

- `renderHook(() => useThing(args), { wrapper })`.
- Build a fresh store per test with the real reducers and preloaded state. Assert on what is rendered or on store state, not on
  dispatched actions.

One behaviour per test, named after it ("shows an error when the save fails"). Files sit beside the code or in `__tests__/`, as the
repository does. Browser flows: `webapp-testing`.
