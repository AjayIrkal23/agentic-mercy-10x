"""The page of the whiteboard: no other page can frame it, and opening it asks no other computer for anything."""
import http.client
import json
import os
import struct
import subprocess
from pathlib import Path

import pytest
from excalidrawfakes import OTHER, aside, node, serving  # noqa: F401 (aside is a fixture)

# Behind a proxy that notes every host the browser asks for; 127.0.0.1 goes past it.
VISIT = """
const [lib, url] = process.argv.slice(2);
const { chromium } = require(lib + '/playwright');
const { execFile } = require('child_process');
const { promisify } = require('util');
const http = require('http');
(async () => {
  const left = [];
  const proxy = http.createServer((q, r) => { left.push(q.url); r.writeHead(502).end(); });
  proxy.on('connect', (q, s) => { left.push(q.url); s.end('HTTP/1.1 502 x\\r\\n\\r\\n'); });
  await new Promise((ok) => proxy.listen(0, '127.0.0.1', ok));
  const browser = await chromium.launch({ proxy: { server: 'http://127.0.0.1:' + proxy.address().port, bypass: '127.0.0.1' } });
  const page = await browser.newPage();
  await page.goto(url);
  await page.getByText('Connected', { exact: true }).waitFor();
  await page.waitForFunction(() => [...document.fonts].some((f) => f.family === 'Excalifont' && f.status === 'loaded'));
  await page.waitForLoadState('networkidle');
  const [program, ...args] = JSON.parse(process.argv[4]);
  await promisify(execFile)(program, args, { env: JSON.parse(process.env.BOARD) });
  console.log(JSON.stringify(left));
  await browser.close();
  proxy.close();
})().catch((e) => { console.error(e); process.exit(1); });
"""


def get(port: int, path: str, **headers):
    con = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        con.request("GET", path, headers=headers)
        answer = con.getresponse()
        return answer, answer.read()
    finally:
        con.close()


@pytest.mark.parametrize("path, headers, status", [("/", {}, 200), ("/api/elements", {}, 200), ("/broken", {}, 404), ("/", {"Origin": OTHER}, 403)])
def test_no_page_can_frame_the_board_whatever_it_answers(aside, path, headers, status):
    with serving(aside[0]) as (port, _server):
        answer, _body = get(port, path, **headers)
        assert answer.status == status and answer.headers["X-Frame-Options"] == "DENY"
        rules = answer.headers.get_all("Content-Security-Policy")
        assert "frame-ancestors 'none'" in rules[-1] and (len(rules) == 2) is (path == "/broken")  # the program's own stays beside ours


def test_the_page_takes_its_fonts_from_the_package(aside):
    with serving(aside[0]) as (port, _server):
        _answer, page = get(port, "/")
        assert page.index(b"EXCALIDRAW_ASSET_PATH") < page.index(b'type="module"')
        answer, font = get(port, "/fonts/Excalifont/Excalifont-Regular-a88b72a2.woff2")
        assert answer.status == 200 and answer.headers["Content-Type"] == "font/woff2"
        kind, flavor, size, tables, _zero, whole = struct.unpack(">4s4sLHHL", font[:20])
        assert (kind, flavor, size, tables, whole) == (b"wOF2", b"\0\1\0\0", len(font), 2, 12 + 2 * 16 + 4 + 200)
        assert font[48:59] == b"\xffglyf\x03" + b"\x3fhead"  # glyf as it is; then the lengths, seven bits to a byte
        assert get(port, "/fonts/Virgil/Virgil-Regular.woff2")[1] == b"[]"  # a file that is not there is the program's to answer
        assert get(port, "/fonts/Excalifont/../../dist/server.mjs")[1] == font  # the name of the family alone chooses the file


def test_opening_the_real_board_in_a_browser_asks_no_other_computer(aside, tmp_path):
    """And a drawing saved as SVG by the page carries its font: the page's export reads WOFF2 alone, and left an empty one without a word."""
    import excalidraw_run as board
    program = aside[1]
    home = os.path.expanduser("~" + os.environ.get("USER", ""))  # the real one: HOME lies under tmp_path by now
    browsers = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or Path(home, ".cache", "ms-playwright"))
    if not program or not list(browsers.glob("chromium_headless_shell-*")):
        pytest.skip("the locked npm folder or its browser is not installed on this machine")
    (tmp_path / "visit.cjs").write_text(VISIT, encoding="utf-8")
    with serving(program) as (port, _server):
        command, text = [node(), str(program.with_name("bin.js"))], '[{"type": "text", "x": 1, "y": 1, "text": "abc"}]'
        subprocess.run([*command, "add", "-"], input=text, env=board.env(port, tmp_path / "data"), capture_output=True, text=True, timeout=30, check=True)
        export = [*command, "screenshot", "--renderer", "browser", "--format", "svg", "--out", str(tmp_path / "x.svg")]
        done = subprocess.run([node(), str(tmp_path / "visit.cjs"), str(program.parents[2]), f"http://127.0.0.1:{port}/", json.dumps(export)],
                              capture_output=True, text=True, timeout=80, env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(browsers),
                                                                              "BOARD": json.dumps(board.env(port, tmp_path / "data"))})
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == []
    assert "url(data:font/woff2;base64,d09GMg" in (tmp_path / "x.svg").read_text(encoding="utf-8")  # wOF2
