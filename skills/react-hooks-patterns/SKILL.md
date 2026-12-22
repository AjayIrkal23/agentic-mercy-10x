---
name: react-hooks-patterns
description: "React state, effects, refs, reducers, memoization and custom hooks, with what differs between React 18 and 19 and the React Compiler. Use when writing or reviewing a hook or component state, or when a screen re-renders, loops, shows stale data or leaks a listener."
---
# React Hooks Patterns

Read the React major in `package.json` first. About half of the owner's apps run React 18, the newer ones 19.

## Choosing
1. Prefer the simplest state model that matches the behavior.
2. Avoid effects when render or event logic is enough.
3. Do not store derived state that can be computed from current inputs.
4. Treat `useMemo` and `useCallback` as conditional tools, not defaults.
5. Extract a custom hook when logic becomes reusable or hard to read inline. Where it goes: `frontend-structure-standards`.

Server data belongs in the query layer (`frontend-server-data-patterns`), not in a local effect.

## Traps
- **When an effect is wrong:** derived values are computed during render, event-driven work belongs in the event handler. An
  effect syncs with something outside React.
- **Cleanup:** every subscription, timer, listener or abortable request in an effect returns a cleanup that undoes it.
- **Stale closures:** list every value the effect or callback reads in its deps; use the functional updater
  (`setX(x => x + 1)`) when the next state depends on the previous one.
- **External stores:** subscribe with `useSyncExternalStore`, not an effect plus `setState`.
- Two pieces of state that must agree are one piece of state.
- No `setState` during render, apart from the documented "adjust state on prop change" pattern.
- No `dangerouslySetInnerHTML` with unsanitised input; no secrets in client bundles.

## React 19 only
On React 18 keep `useContext`, `forwardRef` and `<Ctx.Provider>`; nothing in this list exists there.

- **`use(promise | context)`** reads a promise or context during render and may be called conditionally; pair promises with
  `<Suspense>`.
- **Actions.** Pass an async function to `<form action>` or `startTransition`. `useActionState(action, initial)` returns
  `[state, formAction, isPending]` and owns submit state and errors; `useFormStatus()` reads the parent form's pending state from a
  child; `useOptimistic(value, reducer)` shows the expected result until the action settles and rolls back on error. No
  hand-rolled `isSubmitting` state.
- **Refs.** `ref` is a plain prop, no `forwardRef`; ref callbacks may return a cleanup function.
- **Context.** Render `<Ctx value={…}>` directly.
- **Document metadata.** `<title>`, `<meta>`, `<link>` render anywhere and hoist to `<head>`; `preload` / `preinit` from
  `react-dom` for fonts and scripts.
- **19.2:** `useEffectEvent` for the non-reactive part of an effect, `<Activity>` to hide without unmounting. **19.3:**
  `<ViewTransition>`.

## Memoization and the React Compiler
With the compiler on, do not hand-write `useMemo` / `useCallback` / `memo`, except where a value must stay identical as an effect
dependency. With it off (every app of his today), memoize what a profiler shows or what a memoized child needs.

How it is switched on depends on the Vite plugin: `@vitejs/plugin-react` 6 and newer (Vite 8) use
`babel({ presets: [reactCompilerPreset()] })` from `@rolldown/plugin-babel`; 5 and older take `babel-plugin-react-compiler` in the
`react()` plugin's `babel` option.
