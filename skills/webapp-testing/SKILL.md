---
name: webapp-testing
description: "Proving a web flow in a real browser: which browser tool sees what, evidence worth keeping, and stable Playwright specs. Use when a login, form or page must be checked end to end, for screenshots at phone and desktop size, or when writing or fixing e2e specs."
---
# Testing a web app in a browser

He runs the app. Attach to what is already open and never start a server, a watcher or a second copy. If nothing is running, how a
page looks can still be seen in the build shown from its folder (how: `ui-floor-check`). Test the rest with what works without a
server (component tests, a build) and say that the flow was not seen.

## Which tool sees what

| Need | Tool |
|---|---|
| Screenshots, layout, real clicks, file upload | the Playwright MCP server, or `npx playwright` where the project has it |
| Text, links, forms, no picture | `lightpanda`; a page that comes back blank goes to Playwright |
| Store, network and console beside the screen | `reticle`, only in projects that have it installed |

Load the tools through ToolSearch when they are listed as deferred. A full-page snapshot is large: look for the one element first.

## Checking a flow

- Drive the whole journey and assert its end: the saved record is there after a reload, not only the success toast.
- Look at phone, tablet and desktop: 390, 768 and 1440 px. Open the picture and look at it.
- Read console errors and failed requests as well; a page can look right over a 500.
- Test the refusal too: wrong password, empty form, a role without access.
- Use his test data and accounts. Nothing that sends real mail, charges money or touches production.

Report the address used, what was asserted, where the screenshots are, and what was not covered. Screenshots and logs go to the
session's scratch folder, not into the repository.

## Playwright specs

- Locators by role and label (`getByRole`, `getByLabel`), `data-testid` last. Web-first assertions
  (`await expect(locator).toBeVisible()`), no `waitForTimeout`, no `networkidle`.
- One journey per spec, its own data, no order between specs. Keep the signed-in state in `storageState`.
- `baseURL` comes from the environment. A `webServer` block starts a server, so it belongs in CI only
  (`webServer: process.env.CI ? {...} : undefined`).
- Run once and exit: `npx playwright test path/to/spec.ts --reporter=line`; no `--ui`, no `show-report`. On failure read the trace:
  `--trace retain-on-failure`.
