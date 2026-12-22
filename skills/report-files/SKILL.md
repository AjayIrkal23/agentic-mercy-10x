---
name: report-files
description: "The owner's rules for files that leave an app or go to a client (Excel, CSV, PDF, daily reports by mail) and a script that finds what he sends back and shows the pages. Use for an export or download button, a styled sheet, a report for management, an import template, or an Excel file that looks bad."
---
# Files that people outside the app read

He corrected the same things in five projects. An app that already exports has its own code and look: use that, and change all its
exports together, because he asks for "all the Excel files, not just one".

## Excel

- **Nothing is frozen**, neither rows nor columns: the logo and title get cut while scrolling. This is the one he repeats most, and the
  one that comes back by habit.
- On top: the client's logo and company lines if the app has them, the title as wide as the table, one line with period, filters, who made
  it and when. Quiet and exact, no gradients, no coloured bands, one accent colour from the brand.
- A link reads "Click here", never the address.
- A long text never stretches its row or column: it is cut at the edge of its own cell (horizontal alignment `fill`) or, where the text is
  what the sheet is about (remarks, feedback), wrapped in two lines of a fixed height. Names, headings, dates and amounts fit completely.
- Amounts are numbers with ₹ and Indian grouping (12,34,567.50), dates are real dates (6 Nov 2026). Phone, Aadhaar, GST and invoice
  numbers are text, or Excel drops zeros and shows 1.2E+11.
- Filter buttons in the heading from about 15 rows. Totals are formulas with their result stored, so that a phone preview shows them.
- It prints on A4: landscape when wide, one page across, the heading repeated, page numbers.
- Several parts: a summary sheet first, then one sheet per zone, period or kind, as he names them.
- The file holds what the screen shows: the same filters, the chosen columns, words instead of codes, no ids, `null` or time stamps.

## CSV, PDF, mail

- Large data gets a choice, with a word on speed: "Styled Excel" (slower), "CSV" with the words of the screen, "CSV raw" (fastest; often
  for admins only).
- CSV starts with `\ufeff`, or ₹ and Indian letters break in Excel. A text a user typed that begins with `=`, `+`, `-` or `@` gets a `'`
  in front, or Excel runs it.
- A PDF is real text and lines, sharp when zoomed, never a screenshot of the page. A4, heading repeated, page x of y.
- A report by mail has its main numbers in the mail itself; the file is for those who want more.

## Import

The template comes from the app: headings, one example row, a list where only some values are allowed. Match by heading, not by position.
Report every bad row with its number and reason, and import nothing or only the good rows, as the screen says.

## Traps

- ExcelJS writes a `Date` as UTC: midnight in India becomes the day before. Add 330 minutes, or build the date from its parts.
- While ExcelJS builds a book in memory, the server answers nobody: measured 0.7 s for 25,000 styled cells, 2 s for 100,000, 6 s and
  500 MB for 400,000. Above 25,000 use a worker or a job. `ExcelJS.stream.xlsx.WorkbookWriter` needs 40 MB for the largest of these,
  but cannot place pictures, so no logo.
- A character that XML forbids (`\uFFFE`, `\uFFFF`) in one name makes the whole file unreadable. Take them out of every text.
- `xlsx` on npm ends at 0.18.5 and has two known holes when it reads a file from a user. Read uploads with ExcelJS, with a size limit.

## Look at the result

Write a sample with awkward rows (40-character names, an empty cell beside a long text, a crore, no rows at all) and run

```bash
python3 ~/.claude/skills/report-files/scripts/check_file.py <file> --pictures <scratch folder>
```

It names what is wrong with an `.xlsx` or `.csv` and draws the pages of Excel, Word, PowerPoint and PDF files when LibreOffice is installed.
Open the pictures: a script does not see whether a page looks good. Tell him what was not looked at.
