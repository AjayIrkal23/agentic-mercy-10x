"""The checker of the skill `report-files`: a sheet he would accept stays without a word, and each fault he sends back is named."""
from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "report-files" / "scripts" / "check_file.py"
sys.path.insert(0, str(SCRIPT.parent))
import check_file  # noqa: E402

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
#: styles by number: 0 plain, 1 date, 2 rupees, 3 wrapped, 4 cut at its own cell
STYLES = (f'<styleSheet {NS}><numFmts count="2"><numFmt numFmtId="164" formatCode="d mmm yyyy"/><numFmt numFmtId="165" formatCode="&quot;₹&quot;#,##0.00"/></numFmts>'
          '<fonts count="1"><font><sz val="11"/></font></fonts><cellXfs count="5"><xf numFmtId="0" fontId="0"/><xf numFmtId="164" fontId="0"/>'
          '<xf numFmtId="165" fontId="0"/><xf numFmtId="0" fontId="0"><alignment wrapText="1"/></xf><xf numFmtId="0" fontId="0"><alignment horizontal="fill"/></xf>'
          "</cellXfs></styleSheet>")
HEAD = ["Pass", "Visitor", "Issued", "Fee", "Note", "Photo"]
LONG = "The visitor asked for a second pass because the first one was printed without the name of the department in charge"


def row(number: int) -> list:
    return [f"P-{number:04d}", ["Anita Desai", "R. Kulkarni"][number % 2], (46300 + number, 1), (1250.5 * number, 2), (LONG, 4), "Click here"]


def workbook(path: Path, rows: list[list] | None = None, *, name="Passes", widths=(10, 22, 14, 16, 40, 12), view="", page=None, filtered=True, repeat=True,
             merges=(), heights=None, title="Passes, December 2026") -> Path:
    """A sheet as an app writes it: the title in row 1, the headings in row 3. A cell is a text, a number or (value, style)."""
    def cell(ref: str, value) -> str:
        value, style = value if isinstance(value, tuple) else (value, 0)
        if value is None:
            return ""
        if isinstance(value, dict):
            return f'<c r="{ref}" s="{style}"><f>{value["f"]}</f>' + (f'<v>{value["v"]}</v>' if "v" in value else "") + "</c>"
        if isinstance(value, str):
            return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'

    rows = [row(n) for n in range(1, 21)] if rows is None else rows
    lines = {1: title if isinstance(title, list) else [title], 3: HEAD, **{4 + at: values for at, values in enumerate(rows)}}
    data = "".join(f'<row r="{r}"' + (f' ht="{heights[r]}" customHeight="1"' if heights and r in heights else "") + ">"
                   + "".join(cell(f"{chr(65 + c)}{r}", v) for c, v in enumerate(values)) + "</row>" for r, values in lines.items())
    page = page if page is not None else 'paperSize="9" orientation="landscape" fitToHeight="0"'
    sheet = (f'<worksheet {NS}><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView workbookViewId="0">{view}</sheetView></sheetViews><cols>'
             + "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1)) + f"</cols><sheetData>{data}</sheetData>"
             + (f'<autoFilter ref="A3:F{3 + len(rows)}"/>' if filtered else "")
             + (f'<mergeCells count="{len(merges)}">' + "".join(f'<mergeCell ref="{m}"/>' for m in merges) + "</mergeCells>" if merges else "")
             + (f"<pageSetup {page}/>" if page else "") + "</worksheet>")
    titles = '<definedNames><definedName name="_xlnm.Print_Titles" localSheetId="0">Passes!$3:$3</definedName></definedNames>' if repeat else ""
    kinds = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
                   'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="' + kinds
                   + 'sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="' + kinds + 'worksheet+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="' + kinds + 'styles+xml"/></Types>')
        z.writestr("_rels/.rels", f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                   'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<workbook {NS}><sheets><sheet name="{name}" sheetId="1" r:id="rId1"/></sheets>{titles}</workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{REL}">' + "".join(
            f'<Relationship Id="rId{n}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}" Target="{target}"/>'
            for n, kind, target in ((1, "worksheet", "worksheets/sheet1.xml"), (2, "styles", "styles.xml"))) + "</Relationships>")
        z.writestr("xl/styles.xml", STYLES)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


def said(path: Path) -> str:
    return "\n".join(line for sheet in check_file.xf.read(str(path)) for line in check_file.check_sheet(sheet))


def test_a_sheet_he_would_accept_gets_no_complaint(tmp_path):
    assert said(workbook(tmp_path / "good.xlsx")) == ""


def changed(column: int, value) -> list[list]:
    """The good rows with other values in one column; `value` is called with the number of the row."""
    return [[value(n) if c == column else v for c, v in enumerate(row(n))] for n in range(1, 21)]


@pytest.mark.parametrize(("fault", "expected"), [
    ({"view": '<pane xSplit="1" ySplit="3" topLeftCell="B4" state="frozen"/>'}, "frozen"),
    ({"page": 'paperSize="1" orientation="landscape" fitToHeight="0"'}, "no A4"),
    ({"page": 'paperSize="9" orientation="portrait" fitToHeight="0"', "widths": (10, 22, 14, 16, 60, 12)}, "landscape"),
    ({"page": 'paperSize="9" orientation="portrait" fitToHeight="0"'}, ""),
    ({"filtered": False}, "no filter buttons"),
    ({"name": "Sheet1"}, "default name"),
    ({"merges": ["A1:C1"]}, "title ends at column C, the table at F"),
    ({"merges": ["B6:C6"]}, "merged cells inside the table"),
    ({"widths": (10, 5, 14, 16, 40, 12), "rows": changed(1, lambda n: "A. D.")}, 'column B "Visitor": the heading is cut'),
    ({"widths": (10, 22, 14, 7, 40, 12)}, "#### appears"),
    ({"widths": (6, 22, 14, 16, 40, 12), "rows": changed(0, lambda n: f"PASS-2026-{n:04d}")}, "short values are cut, make the column wider: A"),
    ({"rows": changed(5, lambda n: f"https://files.example.com/p/{n}?signature=abc")}, "20 cells show a web address"),
    ({"rows": changed(2, lambda n: f"{n:02d}.12.2026")}, "dates are stored as text"),
    ({"rows": changed(3, lambda n: f"{n},250.50")}, "20 numbers are stored as text"),
    ({"rows": changed(1, lambda n: ["Gate 2", "gate 2", "GATE 2"][n % 3])}, "different spellings: GATE 2 / Gate 2 / gate 2"),
    ({"rows": changed(1, lambda n: "undefined" if n == 7 else "Anita Desai")}, "1 cells show a raw value, first B10: undefined"),
    ({"rows": changed(3, lambda n: ({"f": f"D{n}*2"}, 2))}, "no stored result"),
    ({"rows": changed(4, lambda n: (LONG, 3)), "widths": (10, 22, 14, 16, 18, 12)}, "rows are stretched by long text"),
    ({"rows": changed(5, lambda n: None if n % 5 else "Click here"), "widths": (10, 22, 14, 16, 40, 12)}, ""),
])
def test_each_fault_is_named_and_nothing_else(tmp_path, fault, expected):
    lines = [line for line in said(workbook(tmp_path / "x.xlsx", **fault)).split("\n") if line]
    assert [expected in line for line in lines] == ([True] if expected else [])


def test_a_long_text_beside_an_empty_cell_runs_over_it_unless_it_is_cut(tmp_path):
    rows = [[*row(n)[:4], (LONG, 0), None if n == 9 else "Click here"] for n in range(1, 21)]
    assert "long text in 1 rows runs over the empty cell beside it (first row 12)" in said(workbook(tmp_path / "over.xlsx", rows))


def test_figures_above_the_table_and_titles_of_groups_are_no_faults(tmp_path):
    figures = ["Passes given out today", None, None, "Passes still open", None, None, "Visitors inside now"]
    rows = [["Everybody who came through the second gate this week", *[None] * 5], *(row(n) for n in range(1, 21))]
    assert said(workbook(tmp_path / "x.xlsx", rows, title=figures)) == ""


def test_phone_and_other_codes_may_be_text(tmp_path):
    path = workbook(tmp_path / "codes.xlsx", changed(1, lambda n: f"0988001{n:04d}"))
    content = zipfile.ZipFile(path).read("xl/worksheets/sheet1.xml").decode("utf-8").replace(">Visitor<", ">Phone no<")
    with zipfile.ZipFile(tmp_path / "codes2.xlsx", "w") as new, zipfile.ZipFile(path) as old:
        for name in old.namelist():
            new.writestr(name, content if name.endswith("sheet1.xml") else old.read(name))
    assert said(tmp_path / "codes2.xlsx") == ""


def test_csv_that_excel_shows_wrongly(tmp_path):
    good, bad = tmp_path / "good.csv", tmp_path / "bad.csv"
    good.write_text("Name,Fee\nAnita,\"₹1,250\"\nGate,-12.5\n", encoding="utf-8-sig")
    bad.write_text("Name,Fee\nAnita,₹1\n\"=HYPERLINK(\"\"http://x\"\")\",2\n", encoding="utf-8")
    assert check_file.check_csv(good) == []
    first, second = check_file.check_csv(bad)
    assert "UTF-8 mark" in first and "1 values begin with" in second


def run(*args: str, **more) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, encoding="utf-8", timeout=200, check=False, **more)


def test_the_script_says_what_it_could_not_do(tmp_path, monkeypatch):
    broken = tmp_path / "broken.xlsx"
    broken.write_bytes(b"not a workbook")
    assert run(str(broken)).returncode == 2
    monkeypatch.setenv("PATH", str(tmp_path))  # a machine without LibreOffice
    monkeypatch.setattr(check_file, "program", lambda *names: None)
    assert check_file.pictures(workbook(tmp_path / "good.xlsx"), tmp_path / "pages", 2).startswith("NOT SEEN: LibreOffice")


@pytest.mark.skipif(not check_file.program("soffice", "libreoffice") or not check_file.program("pdftoppm"), reason="LibreOffice or poppler is missing")
def test_pages_become_pictures_and_none_is_left_from_an_earlier_try(tmp_path):
    def drawn(rows: int) -> list[Path]:
        file = workbook(tmp_path / "passes of today.xlsx", [row(n) for n in range(1, rows + 1)])
        done = run(str(file), "--pictures", str(tmp_path / "pages"), "--pages", "3")
        assert done.returncode == 0, done.stdout
        return [Path(line.strip()) for line in done.stdout.splitlines() if line.strip().endswith(".png")]

    first, second = drawn(120), drawn(20)
    assert len(first) == 3 and len(second) == 1 and all(p.stat().st_size > 5000 for p in first + second)
