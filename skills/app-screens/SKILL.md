---
name: app-screens
description: "The owner's rules for the screens of an app: list pages, tables, filters, stats cards, dialogs, dashboards and their phone view, taken from what he sent back in nine projects, with the sizes he accepted. Use when such a screen is built, changed or looks bad. Not for marketing sites."
---
# Screens of an app

He sends back screens far more often than anything else, and nearly always for the same few things. In a project that has approved pages, open
one first and make the new page its sibling: same header, filters, table, font sizes and width. "Not consistent with my other pages" is itself
one of the frequent complaints. The rules below are for everything the project has not settled.

## Compact, with little text

- "Why so big" comes most often. Page title and main buttons share one row, with no subtitle. Stats cards hold a label and a number and stay
  under about 80 px. Controls are 36 px high, a table head 40 px, a row 40 to 50 px.
- On a 1440 x 900 screen the list starts in the upper third and shows ten rows or more.
- No sentences that explain the page, no word that repeats what stands beside it, no empty area. A field is as wide as its content needs.
- The page uses the full width beside the sidebar, and so does its table.

## One row

- On a desktop search, filters, date range, "Clear" and export stand in one row, and the stats cards in one row above it. Grouping is a select in
  that row, not a bar of its own.
- Filters people use daily are in the row, the others behind "More filters". They search and select on the server.
- A stats card is also the filter for what it counts. No tabs that repeat the cards or a filter.

## A table on the desktop, cards on the phone

- Desktop: a table, one line per row, long text cut with the full text on hover (never a number, date or amount), status as a small coloured
  badge, "View" and a three-dot menu at the end. No card grid for a list, and no switch between table and cards, unless he asks.
- Phone: never the table. One card per entry with two or three short lines, name and date in one line.
- Phone: stats cards and short inputs two in a row, search with one "Filters" button beside it that opens a sheet, less padding and smaller
  headings than on the desktop, inputs with 16 px text (iPhones zoom in below that) and 44 px to touch.

## Dialogs

- View, create and edit open in a wide dialog: 70 % of the width, up to 80 % of the height, fields in two or three columns, so that hardly
  anything scrolls. No side drawer on a desktop. On the phone it fills the screen.
- What has its own lists and history (a person, a project) is a page with a back button.

## Look at it

Fill the screen with 30 entries, among them a name of 40 characters, an empty value and a large amount. Open it at 1440 x 900 and 390 x 844 (how, without
a server: `ui-floor-check`) and count: rows of controls above the list (one, plus the cards), entries that are visible, words that could go.
