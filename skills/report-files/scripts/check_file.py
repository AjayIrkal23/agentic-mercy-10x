#!/usr/bin/env python3
"""Look at a finished file the way its reader will: python3 check_file.py <file> [--pictures <folder>] [--pages 4]

Excel: names what the owner sends back (frozen panes, no A4, cut or stretched cells, addresses instead of links, numbers as text ...).
CSV: what Excel shows wrongly. Excel, Word, PowerPoint and PDF: pictures of the pages, when LibreOffice and poppler are there.
Exit code: 0 nothing found, 1 something to repair, 2 not readable.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xlsx_facts as xf  # noqa: E402

RAW = re.compile(r"^(undefined|null|NaN|\[object Object\]|Invalid Date|\d{4}-\d\d-\d\dT\d\d:\d\d.*|[0-9a-f]{24}|[0-9a-f]{8}-[0-9a-f-]{27})$", re.I)
ADDRESS = re.compile(r"(https?://|www\.)\S+$")
NUMBER = re.compile(r"^[₹$€£]?\s?-?\d[\d,]*(\.\d+)?\s?%?$")
DATE = re.compile(r"^(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d\d-\d\d|\d{1,2} [A-Z][a-z]{2,8},? \d{4})$")
CODE = re.compile(r"\b(no|id|code|phone|mobile|contact|aadhaar|pan|gst\w*|pin|ref\w*|number|serial|vehicle|utr|account)\b\.?", re.I)


def shown(cell: xf.Cell) -> int:
    """About how many characters a value takes on the sheet."""
    if cell.kind == "date":
        return max(8, min(len(re.sub(r'\[[^\]]*\]|"', "", cell.format)), 20)) if not cell.format.isdigit() else 10
    if cell.kind == "number" and cell.text:
        try:
            value = float(cell.text)
        except ValueError:
            return len(cell.text)
        decimals = len(re.search(r"\.(0+)", cell.format).group(1)) if re.search(r"\.0", cell.format) else 0
        extra = len(re.findall(r"[₹$€£%]", cell.format.split(";")[0])) * 2
        return len(f"{value:,.{decimals}f}") + extra if "#" in cell.format or "0" in cell.format else len(f"{value:g}")
    return max((len(line) for line in cell.text.split("\n")), default=0)


def table_of(sheet: xf.Sheet) -> tuple[int, int, int] | None:
    """Header row, first and last column: the first fully lettered row above rows of the same shape. Not a band of figures, whose labels are
    each merged over several columns."""
    rows = sorted(sheet.rows)
    for at, row in enumerate(rows[:40]):
        cells = {c: v for c, v in sheet.rows[row].items() if v.text}
        below = [r for r in rows[at + 1:at + 4] if r - row <= 4]
        if len(cells) < 3 or any(v.kind != "text" or len(v.text) > 60 for v in cells.values()) or not below:
            continue
        if len(cells) < 0.6 * (max(cells) - min(cells) + 1):  # labels with gaps between them stand above figures, not above columns
            continue
        if sum(1 for r, c, _, c2 in sheet.merges if r == row and c2 > c and c in cells) > len(cells) / 2:
            continue
        if max(len([1 for c, v in sheet.rows[r].items() if v.text and c in cells]) for r in below) >= len(cells) * 0.5:
            return row, min(cells), max(cells)
    return None


def check_sheet(sheet: xf.Sheet) -> list[str]:
    said: list[str] = []
    if sheet.frozen:
        said.append(f"rows or columns are frozen (at {sheet.frozen}); nothing is to be frozen, the logo and title get cut")
    if re.fullmatch(r"(Sheet|Tabelle|Worksheet)\s?\d*", sheet.name):
        said.append("the sheet still has its default name")
    raw = [(r, c, v.text) for r, cells in sheet.rows.items() for c, v in cells.items() if v.kind == "text" and RAW.match(v.text.strip())]
    if raw:
        said.append(f"{len(raw)} cells show a raw value, first {xf.column_letter(raw[0][1])}{raw[0][0]}: {raw[0][2][:40]}")
    wrong = [(r, c, v) for r, cells in sheet.rows.items() for c, v in cells.items() if v.kind == "error" or (v.formula and not v.text)]
    for r, c, v in wrong[:1]:
        said.append(f"{len(wrong)} formulas show an error or have no stored result (empty in a phone or mail preview), first {xf.column_letter(c)}{r} {v.text}")
    addresses = [(r, c) for r, cells in sheet.rows.items() for c, v in cells.items() if v.kind == "text" and ADDRESS.match(v.text)]
    if addresses:
        said.append(f"{len(addresses)} cells show a web address, first {xf.column_letter(addresses[0][1])}{addresses[0][0]}; write \"Click here\" with the link behind it")
    table = table_of(sheet)
    if not table:
        return said
    head, first, last = table
    body = []
    for row in (r for r in sorted(sheet.rows) if r > head):  # up to the first gap: what follows is a note or another table
        if row - (body[-1] if body else head) > 1:
            break
        body.append(row)
    wide = sum(sheet.widths.get(c, sheet.default_width) for c in range(first, last + 1))
    one_page = last - first < 20  # nobody prints 80 columns on one page
    if sheet.page.get("paperSize") != "9":
        said.append("no A4 page set (paperSize 9)")
    if one_page and (not sheet.fits_width or sheet.page.get("fitToWidth", "1") != "1" or sheet.page.get("fitToHeight", "1") != "0" and len(body) > 40):
        said.append("the print is not fitted to one page in width with free height (fitToPage, fitToWidth 1, fitToHeight 0)")
    if wide > 125 and sheet.page.get("orientation") != "landscape":  # an upright A4 page holds about 90, and shrinks up to here without harm
        said.append(f"{last - first + 1} columns, about {wide:.0f} characters wide, printed upright; use landscape")
    if len(body) > 40 and not sheet.repeats_header:
        said.append("the header row does not repeat on printed pages (print titles)")
    if len(body) > 15 and not sheet.filtered:
        said.append("no filter buttons in the header row")
    for row, column, _, column2 in sheet.merges if sheet.filtered or len(body) > 15 else []:
        if row in body and len([c for c, v in sheet.rows[row].items() if v.text and not column <= c <= column2]) > 1:
            said.append(f"merged cells inside the table ({xf.column_letter(column)}{row}); sorting and filters break")
            break
    bands = [m for m in sheet.merges if m[2] < head and m[1] <= first and m[3] - m[1] >= 2]
    if one_page and bands and max(b[3] for b in bands) < last:
        said.append(f"the title ends at column {xf.column_letter(max(b[3] for b in bands))}, the table at {xf.column_letter(last)}; make them equally wide")
    return said + check_columns(sheet, head, first, last, body)


def check_columns(sheet: xf.Sheet, head: int, first: int, last: int, body: list[int]) -> list[str]:
    said, grown, cut = [], defaultdict(float), []
    for column in range(first, last + 1):
        letter, title = xf.column_letter(column), sheet.rows[head].get(column, xf.Cell())
        width = sheet.widths.get(column, sheet.default_width)
        cells = [(r, sheet.rows[r][column]) for r in body if column in sheet.rows[r] and sheet.rows[r][column].text]
        if width <= 0 or not cells and not title.text:
            continue
        name = f"column {letter} \"{title.text[:30]}\""
        if not title.wrap and len(title.text) + (2 if sheet.filtered else 0) > width * 1.12:
            said.append(f"{name}: the heading is cut ({width:.0f} wide)")
        numbers = [shown(v) for _, v in cells if v.kind in ("number", "date")]
        if numbers and max(numbers) > width * 1.05:
            said.append(f"{name}: numbers or dates need about {max(numbers)} characters, the column has {width:.0f} (#### appears)")
        plain = [(r, v, bool(sheet.rows[r].get(column + 1, xf.Cell()).text)) for r, v in cells  # a text, and if the cell beside it is taken
                 if v.kind == "text" and not v.wrap and not ADDRESS.match(v.text)]
        short = [len(v.text) for r, v, taken in plain if taken and len(v.text) <= 32 and (r, column) not in sheet.links]
        if short and max(short) > width * 1.25:
            cut.append(f"{letter} ({max(short)} characters in {width:.0f})")
        over = [r for r, v, taken in plain if not taken and not v.cut and len(v.text) > width * 1.3
                and sum(bool(c.text) for c in sheet.rows[r].values()) > 1]  # alone in its row it is the title of a group
        if over:
            said.append(f"{name}: long text in {len(over)} rows runs over the empty cell beside it (first row {over[0]}); "
                        "cut it at its own cell with horizontal alignment \"fill\", or wrap it in a fixed row height")
        for r, v in cells:
            if v.wrap and r not in sheet.heights:
                grown[r] = max(grown[r], 15.0 * -(-shown(v) // max(int(width), 1)))
        texts = [v.text.strip() for _, v in cells if v.kind == "text"]
        if len(texts) >= 3 and len(texts) >= 0.4 * len(cells):
            if sum(bool(DATE.match(t)) for t in texts) >= 0.8 * len(texts):
                said.append(f"{name}: dates are stored as text and cannot be sorted; store real dates with a format such as d mmm yyyy")
        if sum(bool(NUMBER.match(t)) for t in texts) >= max(3 if len(texts) == len(cells) else 1, 0.8 * len(texts)) and not CODE.search(title.text):
            said.append(f"{name}: {len(texts)} numbers are stored as text and cannot be added up")
        spellings = defaultdict(set)
        for t in texts:
            spellings[re.sub(r"[\s_-]+", " ", t).lower()].add(t)
        doubled = [sorted(s) for s in spellings.values() if len(s) > 1]
        if doubled and len(spellings) <= 12:
            said.append(f"{name}: the same word in different spellings: " + "; ".join(" / ".join(s) for s in doubled[:3]))
    if cut:
        said.append("short values are cut, make the column wider: " + ", ".join(cut[:8]) + (f" and {len(cut) - 8} more" if len(cut) > 8 else ""))
    tall = [r for r in body if max(sheet.heights.get(r, 0), grown.get(r, 0)) > 48]
    if len(tall) > max(1, 0.03 * len(body)):
        said.append(f"{len(tall)} of {len(body)} rows are stretched by long text, first row {tall[0]}; keep one or two lines and let the rest be hidden")
    return said


def check_csv(path: Path) -> list[str]:
    data = path.read_bytes()
    said = []
    if not data.startswith(b"\xef\xbb\xbf") and any(b > 127 for b in data[:2_000_000]):
        said.append("no UTF-8 mark at the start: Excel shows ₹ and Indian letters as broken signs (write \\ufeff first)")
    rows = csv.reader(data[:5_000_000].decode("utf-8-sig", errors="replace").splitlines())
    risky = [v for row in rows for v in row if re.match(r"[=@\t\r]|[+-](?![\d.,\s()-]+$)", v)]
    if risky:
        said.append(f"{len(risky)} values begin with = + - or @: Excel runs them as a formula when a user typed them; put ' in front. First: {risky[0][:40]}")
    return said


def program(*names: str) -> str | None:
    places = [Path("/Applications/LibreOffice.app/Contents/MacOS"), *(Path(os.environ[v]) / "LibreOffice/program" for v in ("ProgramFiles", "ProgramFiles(x86)")
                                                                      if v in os.environ)]
    return next((found for name in names for found in (shutil.which(name), *(shutil.which(name, path=str(p)) for p in places)) if found), None)


def pictures(path: Path, folder: Path, pages: int) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="pages-", dir=folder))  # a new one each time, so no page of an earlier try is taken for this one
    pdf = path
    if path.suffix.lower() != ".pdf":
        office = program("soffice", "libreoffice")
        if not office:
            return "NOT SEEN: LibreOffice is not on this machine, so there is no picture of the pages. Say so in the report."
        with tempfile.TemporaryDirectory() as profile:  # a profile of its own, so an open LibreOffice does not get in the way
            subprocess.run([office, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(folder), str(path)],
                           capture_output=True, timeout=180, check=False)
        pdf = folder / f"{path.stem}.pdf"
        if not pdf.exists():
            return "NOT SEEN: LibreOffice could not turn the file into pages."
    draw = program("pdftoppm")
    if not draw:
        return f"PAGES: open {pdf} with the Read tool and look at it."
    subprocess.run([draw, "-png", "-r", "80", "-l", str(pages), str(pdf), str(folder / path.stem)], capture_output=True, timeout=120, check=False)
    made = sorted(str(p) for p in folder.glob(f"{path.stem}-*.png"))[:pages]
    return "PICTURES (as printed; open each one and look at it):\n  " + "\n  ".join(made) if made else f"PAGES: open {pdf} with the Read tool."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--pictures", type=Path)
    parser.add_argument("--pages", type=int, default=4)
    given = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    kind, found = given.file.suffix.lower(), 0
    try:
        if kind in (".xlsx", ".xlsm"):
            for sheet in xf.read(str(given.file)):
                said = [] if sheet.hidden else check_sheet(sheet)
                size = Counter(len(c) for c in sheet.rows.values())
                print(f"SHEET {sheet.name}: {sheet.last_row} rows, {max(size, default=0)} columns" + (" (hidden)" if sheet.hidden else "") + ("" if said else ": nothing found"))
                print("".join(f"  REPAIR {line}\n" for line in said), end="")
                found += len(said)
        elif kind == ".csv":
            said = check_csv(given.file)
            print("\n".join(f"REPAIR {line}" for line in said) or "CSV: nothing found")
            found = len(said)
    except (OSError, KeyError, ValueError, xf.zipfile.BadZipFile, xf.ET.ParseError) as error:
        print(f"NOT READABLE: {type(error).__name__}: {error}")
        return 2
    if kind != ".csv":
        try:
            print(pictures(given.file, given.pictures or Path(tempfile.gettempdir()), given.pages))
        except subprocess.TimeoutExpired:
            print("NOT SEEN: drawing the pages took too long. Try a sample with fewer rows.")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
