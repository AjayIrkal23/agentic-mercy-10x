"""Reads an .xlsx with the standard library: one `Sheet` per worksheet, with the first rows, the layout and the print set-up."""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
KEPT_ROWS = 3000  # enough to judge a layout; the rest is only counted
DATE_FORMATS = {14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47}


@dataclass
class Cell:
    kind: str = ""  # text, number, date, bool, error or ""
    text: str = ""  # what stands in the file: words, or the number as written
    formula: bool = False
    wrap: bool = False
    cut: bool = False  # alignment "fill": a long text ends at the edge of its own cell
    bold: bool = False
    size: float = 11
    format: str = ""


@dataclass
class Sheet:
    name: str
    hidden: bool = False
    rows: dict[int, dict[int, Cell]] = field(default_factory=dict)
    heights: dict[int, float] = field(default_factory=dict)
    widths: dict[int, float] = field(default_factory=dict)
    default_width: float = 8.43
    merges: list[tuple[int, int, int, int]] = field(default_factory=list)  # row, column, last row, last column
    links: set[tuple[int, int]] = field(default_factory=set)
    frozen: str = ""
    filtered: bool = False
    page: dict[str, str] = field(default_factory=dict)
    fits_width: bool = False
    repeats_header: bool = False
    pictures: bool = False
    last_row: int = 0


def column_number(ref: str) -> tuple[int, int]:
    letters, digits = re.match(r"\$?([A-Z]+)\$?(\d+)", ref).groups()
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return int(digits), number


def column_letter(number: int) -> str:
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _area(ref: str) -> tuple[int, int, int, int]:
    first, _, last = ref.partition(":")
    return *column_number(first), *column_number(last or first)


def _strings(book: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in book.namelist():
        return []
    found = []
    with book.open("xl/sharedStrings.xml") as file:
        for _, item in ET.iterparse(file):
            if item.tag == MAIN + "si":
                found.append("".join(t.text or "" for part in item for t in ([part] if part.tag == MAIN + "t" else part.iter(MAIN + "t"))
                                     if part.tag in (MAIN + "t", MAIN + "r")))
                item.clear()
    return found


def _styles(book: zipfile.ZipFile) -> list[Cell]:
    if "xl/styles.xml" not in book.namelist():
        return []
    root = ET.fromstring(book.read("xl/styles.xml"))
    codes = {int(n.get("numFmtId")): n.get("formatCode", "") for n in root.iter(MAIN + "numFmt")}
    fonts = []
    for font in root.findall(f"{MAIN}fonts/{MAIN}font"):
        size, bold = font.find(MAIN + "sz"), font.find(MAIN + "b")
        fonts.append((float(size.get("val", 11)) if size is not None else 11.0, bold is not None and bold.get("val", "1") not in ("0", "false")))
    styles = []
    for xf in root.findall(f"{MAIN}cellXfs/{MAIN}xf"):
        number, font, align = int(xf.get("numFmtId", 0)), int(xf.get("fontId", 0)), xf.find(MAIN + "alignment")
        code = codes.get(number, "")
        plain = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", code)
        dated = number in DATE_FORMATS or bool(re.search(r"[ymdhs]", plain, re.I) and not re.search(r"[0#?]", plain))
        size, bold = fonts[font] if font < len(fonts) else (11.0, False)
        styles.append(Cell(kind="date" if dated else "number", format=code or str(number), size=size, bold=bold,
                           wrap=align is not None and align.get("wrapText") in ("1", "true"), cut=align is not None and align.get("horizontal") == "fill"))
    return styles


def _cell(item: ET.Element, strings: list[str], styles: list[Cell]) -> Cell:
    index = int(item.get("s", 0))
    style = styles[index] if index < len(styles) else Cell(kind="number")
    kind, value = item.get("t", "n"), item.find(MAIN + "v")
    raw = value.text or "" if value is not None else ""
    formula = item.find(MAIN + "f") is not None
    if kind == "s":
        text, seen = strings[int(raw)] if raw else "", "text"
    elif kind == "inlineStr":
        text, seen = "".join(t.text or "" for t in item.iter(MAIN + "t")), "text"
    else:
        text, seen = raw, {"str": "text", "b": "bool", "e": "error", "d": "date"}.get(kind, style.kind)
    return Cell(kind=seen if text else "", text=text, formula=formula, wrap=style.wrap, cut=style.cut, bold=style.bold, size=style.size, format=style.format)


def _read_sheet(book: zipfile.ZipFile, path: str, sheet: Sheet, strings: list[str], styles: list[Cell]) -> None:
    with book.open(path) as file:
        for event, item in ET.iterparse(file, events=("start", "end")):
            tag = item.tag.removeprefix(MAIN)
            if event == "start":
                continue
            if tag == "row":
                row = int(item.get("r") or sheet.last_row + 1)
                if len(sheet.rows) < KEPT_ROWS:
                    cells = {}
                    for position, c in enumerate(item.findall(MAIN + "c"), 1):
                        cells[column_number(c.get("r"))[1] if c.get("r") else position] = _cell(c, strings, styles)
                    if any(c.text or c.formula for c in cells.values()):
                        sheet.rows[row] = cells
                    if item.get("ht"):
                        sheet.heights[row] = float(item.get("ht"))
                if item.find(MAIN + "c") is not None:
                    sheet.last_row = row
                item.clear()
            elif tag == "pane" and item.get("state", "").startswith("frozen"):
                sheet.frozen = item.get("topLeftCell") or "yes"
            elif tag == "col" and item.get("width"):
                for number in range(int(item.get("min")), min(int(item.get("max")), 400) + 1):
                    sheet.widths[number] = 0.0 if item.get("hidden") in ("1", "true") else float(item.get("width"))
            elif tag == "sheetFormatPr" and item.get("defaultColWidth"):
                sheet.default_width = float(item.get("defaultColWidth"))
            elif tag == "mergeCell":
                sheet.merges.append(_area(item.get("ref")))
            elif tag == "hyperlink":
                row, column, *_ = _area(item.get("ref"))
                sheet.links.add((row, column))
            elif tag == "autoFilter" or tag == "tablePart":
                sheet.filtered = True
            elif tag == "pageSetup":
                sheet.page = dict(item.attrib)
            elif tag == "pageSetUpPr":
                sheet.fits_width = item.get("fitToPage") in ("1", "true")
            elif tag == "drawing":
                sheet.pictures = True


def read(path: str) -> list[Sheet]:
    with zipfile.ZipFile(path) as book:
        root = ET.fromstring(book.read("xl/workbook.xml"))
        targets = {r.get("Id"): r.get("Target", "") for r in ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))}
        strings, styles, sheets = _strings(book), _styles(book), []
        repeated = {int(n.get("localSheetId", -1)) for n in root.iter(MAIN + "definedName") if n.get("name") == "_xlnm.Print_Titles"}
        for index, item in enumerate(root.iter(MAIN + "sheet")):
            target = targets.get(item.get(REL + "id"), "")
            path_inside = target.lstrip("/") if target.startswith("/") else "xl/" + target
            if path_inside not in book.namelist() or "worksheet" not in path_inside:
                continue
            sheet = Sheet(name=item.get("name", ""), hidden=item.get("state", "visible") != "visible", repeats_header=index in repeated)
            _read_sheet(book, path_inside, sheet, strings, styles)
            sheets.append(sheet)
        return sheets
