---
name: ui-floor-check
description: "Measure a finished screen against the things that are wrong in any style: unreadable contrast, content cut off or overlapping on a phone, wrapped button labels, tiny targets, a header that eats the page, missing states, invented content. Use once a page or component exists and before it is shown to the user."
---

# Floor check for a finished screen

These are defects in every style, so none of them limits the design. Run the check once, after the design exists: while
something is being made it only pulls the work towards the safe and plain.

## 1. Look first

Open the page at 390, 768 and 1440 px, whole page and first screen, and look at each picture as the owner would. Write down the
weakest thing on each and repair it. The complaints that came back most often were all visible in one look: a phone menu that
overlaps, a header that takes half the page, table rows that are far too high, sections with so much text that nothing stands
out. A linter found none of them.

Use the app the user already runs. If none is open, build it and show the build from its folder. That is no server: the browser
gets the files straight from the disk. (`file://` is refused, and a Vite build opened as a file stays empty.)

```js
// for browser_run_code_unsafe; afterwards resize, click and take screenshots as usual
async (page) => {
  const dist = '/absolute/path/to/dist'
  await page.route('**/*', r => r.abort())   // a build can point at the production API: nothing leaves the machine
  await page.route('https://static.local/**', r => {
    const p = decodeURIComponent(new URL(r.request().url()).pathname)
    const file = /\.\w+$/.test(p) ? p : r.request().isNavigationRequest() && '/index.html'
    return file ? r.fulfill({ path: dist + file }).catch(() => r.abort()) : r.abort()
  })
  await page.goto('https://static.local/')
}
```

HTML drafts in one folder work the same way (`https://static.local/draft-b.html`). The API and fonts from other hosts do not answer:
for a screen with data, add a `page.route` with sample rows per call after these two, because the last route wins, and say in the
report that the data was invented. If nothing can be rendered, say that it was not seen.

## 2. Measure

`scripts/measure.js` is one function for the browser. Run it at each of the three widths, through Playwright's
`browser_evaluate` (pass the text of the file) or `page.evaluate`. It returns only what is wrong:

| Key | What it found | Usual repair |
|---|---|---|
| `overflow` | elements wider than the screen | `min-width: 0` on grid and flex children, `overflow-wrap: anywhere` on long words, a scroll area for tables |
| `contrast` | text under 4.5:1 (3:1 for large text), on a plain background | change the token, not the one element |
| `overImage` | text on a picture or gradient, which it cannot measure | look at it on the lightest and the darkest place |
| `targets` | controls under 24 by 24 px | padding; 44 by 44 px for the main actions on a phone |
| `wrapped` | buttons whose label runs over two lines | a shorter label, `white-space: nowrap`, or more room |
| `clipped` | text cut off by its box | let the box grow; a fixed height is the usual cause |
| `header` | share of the first screen a fixed header takes, when above 20 % | a lower bar, or let it scroll away on a phone |
| `images` | pictures that did not load, or have neither alt text nor `alt=""` | |
| `focus` | controls that show no change when focused | `:focus-visible` with an outline in the accent colour |

Check both themes if there are two. A page with a cookie bar or an open dialog is measured with it and without it.

## 3. What no tool measures

- The first screen says what this is, and its main action is visible without scrolling, on the phone too.
- Every block with several columns has a planned phone layout, including the menu, tables and filters.
- Loading, empty, error, disabled and very long content were each seen once. A name with 40 characters and a list with one entry
  are the quickest tests.
- Text, numbers, names, quotes and logos are real or come from the user. Missing pictures are reported as pending, not filled with a
  grey box.
- With reduced motion switched on, nothing is hidden and nothing moves over a distance.
- Two buttons on one screen do not lead to the same thing under different names.

## 4. One linter run

```
~/.claude/skills/impeccable/scripts/impeccable detect --json <changed markup files>
```

Exit code 2 means findings. They are hints: repair what is a real fault, and leave what the chosen direction wants. It never
overrules the brief. Deeper accessibility work is in `fixing-accessibility`.

## Report

The widths you looked at, what you repaired, what is left and why, and the paths of the pictures.
