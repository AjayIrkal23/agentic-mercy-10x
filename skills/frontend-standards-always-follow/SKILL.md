---
name: frontend-standards-always-follow
description: "The owner's frontend baseline: page and component split, who owns styling and types, 250-line files, reuse first, no client-side filtering of server data. Use before planning, writing or reviewing any web UI: page, component, hook, state, CSS."
---
# Frontend Standards Always Follow

> **React Native / Expo files** match this skill's globs too; its DOM, CSS and Tailwind
> rules do not apply there. Load `expo-react-native` and the mobile app's own `CLAUDE.md`.

> **Baseline first.** Load this skill at the start of any frontend task. The companion skills do
> not load by themselves: load the ones the change needs, not all of them:
> `frontend-structure-standards` (src layout) · `frontend-response-handling` (API modules) ·
> `frontend-server-data-patterns` (tables/lists/queries) · `react-hooks-patterns` (hooks) ·
> `tailwind-design-system` + `shadcn` (CSS/tokens/components) · `motion-dev` (motion) ·
> `ui-floor-check` (finished screens) · `webapp-testing` (specs/e2e) ·
> `vite-react-best-practices` (Vite config) · `modern-web-guidance` (native HTML/CSS/web-platform
> features + Baseline support — search it before adding JS or a dependency) · `code-review-and-quality` (review).

## Overview

This is the always-on frontend baseline. Apply it to any frontend task; the companion list above is a map, not a bundle to preload.

## Always Apply

- Inspect existing route pages, components, hooks, API modules, and stores before changing behavior.
- Preserve current contracts and business logic unless the task explicitly changes them.
- Preserve the route-page vs feature-component split: default to `src/pages/<domain>/<route>/index.tsx` for route entry parents and `src/components/<domain>/<feature>/*` for route-owned UI unless repo-local docs override it.
- Prefer Tailwind utilities first for layout, spacing, sizing, typography, breakpoints, and common state classes.
- Prefer component-local `*.module.css` files for feature-local visuals, pseudo-elements, keyframes, layered backgrounds, and complex selectors.
- Keep `src/index.css` limited to Tailwind import, domain stylesheet imports, and global base/reset selectors.
- Keep shared non-module domain styling in `src/styles/<domain>/index.css`.
- Keep UI components free of direct API calls.
- Keep app-owned frontend types in central domain files under `src/types/<domain>/...`
- Import custom types into components, hooks, API modules, and stores instead of declaring them inline
- When feature UI grows stateful or JSX-heavy, extract feature-local hooks and keep the component as a thin orchestrator.
- Prefer `src/components/<domain>/<feature>/hooks/*` for feature-owned hooks and `src/hooks/<domain>/*` only when the hook is reused across features.
- Prefer focused UI type files such as `src/types/<domain>/<feature>-ui.ts` for feature props and local UI state.
- Keep manually maintained frontend source files at or below 250 lines. If a touched file is already over 250 lines, split or reduce it before adding more behavior unless the user explicitly scopes that cleanup out.
- Reuse existing primitives, helpers, and patterns before creating new ones.
- Keep files focused and split obvious multi-responsibility files.
- Remove duplication, stale imports, and replaced UI logic while you work.

## Non-Negotiables

- No guessing when the repo already shows a pattern.
- No client-side filtering or pagination for server-backed datasets.
- No response-shape changes without explicit intent.
- No inline ownership of app-owned custom `type` or `interface` declarations inside frontend modules.
- No touched manually maintained frontend source file may remain over 250 lines without an explicit blocker.
- No monolithic frontend files when decomposition is straightforward.
- No feature or page selectors added directly to `src/index.css` once domain and module styling ownership exists.
- No CSS Modules routed through root CSS or domain CSS.
- No mixed old/new implementations left behind without a reason.

## Load Next When Needed

- `frontend-structure-standards` for folder layout, component boundaries, file decomposition, and the detailed `src/types/<domain>/...` ownership model.
- `frontend-response-handling` for API parsing, normalized errors, and backend-driven list behavior.
- `frontend-server-data-patterns` for tables, lists, search, and query-state flows.
- `react-hooks-patterns` for complex local state, effects, refs, reducers, or custom hook extraction.
- `tailwind-design-system`, `shadcn`, `ui-floor-check`, or `motion-dev` only when the task explicitly needs them.

## Completion Checklist

- Existing frontend patterns were inspected first.
- Route entry parents remained separate from feature-owned UI unless the repo explicitly uses a different convention.
- Reuse beat reinvention where possible.
- Data access stayed outside presentational UI.
- Files remained focused and readable.
- Root, domain, and feature styling ownership stayed in the correct layer.
- No stale frontend code was left behind.

ECC graft: `references/ecc-typescript.md` — explicit public types, no `any`, Zod at boundaries, discriminated unions.
