"""Scripts that skills bring along: the deployment watcher and the page measurement. Both run for real, against a mock
server or a page made here, and are skipped where Node or Chrome is missing."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parents[1] / "skills"
WATCH = SKILLS / "deployment-watch" / "scripts"
NODE = shutil.which("node")
CHROME = next((c for c in map(shutil.which, ("google-chrome", "google-chrome-stable", "chromium", "chrome")) if c), None)
node = pytest.mark.skipif(not NODE, reason="node is not installed")

SKIPPED = """
const http = require('http');
const fs = require('fs');
const path = require('path');
const core = require(process.argv[2] + '/core');
const { main } = require(process.argv[2] + '/watch');
const id = 'dep0000000a';
const api = http.createServer((q, r) => {
  r.writeHead(200, { 'Content-Type': 'application/json' });
  r.end(JSON.stringify({ deployments: [{ id: 1, deployment_uuid: id, status: 'skipped', commit: 'a'.repeat(40) }] }));
}).listen(0, '127.0.0.1', async () => {
  const host = '127.0.0.1:' + api.address().port;
  const cfg = path.join(process.env.DW_STATE_DIR, 'config');
  fs.writeFileSync(cfg, JSON.stringify({ checks: [],
    provider: { type: 'coolify', baseUrl: 'http://' + host, appUuid: 'appuuid0001', allowInsecureHttp: host } }));
  const code = await main(['attach', '--deployment', id, '--config', cfg], { env: { COOLIFY_TOKEN: 'fixture-token' } });
  const st = core.load('coolify-' + id);
  console.log('RESULT ' + JSON.stringify({ code, verdict: st.verdict, summary: st.summary }));
  api.close();
});
"""


@node
def test_a_skipped_deployment_ends_the_watch_and_says_that_nothing_was_built(tmp_path):
    script = tmp_path / "skipped.cjs"
    script.write_text(SKIPPED, encoding="utf-8")
    cp = subprocess.run([NODE, str(script), str(WATCH)], capture_output=True, text=True, timeout=30, encoding="utf-8",
                        env={**os.environ, "DW_STATE_DIR": str(tmp_path)})
    out = json.loads(re.search(r"RESULT (.*)", cp.stdout).group(1))
    assert out["verdict"] == "skipped" and out["code"] == 2 and "previous release is still live" in out["summary"]


@node
def test_the_watcher_still_passes_its_own_tests_with_our_changes(tmp_path):
    cp = subprocess.run([NODE, "--test", "test.js"], cwd=WATCH, capture_output=True, text=True, timeout=120, encoding="utf-8",
                        env={**os.environ, "TMPDIR": str(tmp_path)})
    assert cp.returncode == 0, cp.stdout[-1500:]


@node
def test_the_watcher_keeps_its_state_in_the_ignored_state_folder(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "DW_STATE_DIR"} | {"CLAUDE_CONFIG_DIR": str(tmp_path)}
    cp = subprocess.run([NODE, "-e", f"console.log(require({json.dumps(str(WATCH / 'core.js'))}).stateDir())"],
                        capture_output=True, text=True, timeout=30, env=env)
    assert Path(cp.stdout.strip()) == tmp_path / "state" / "deployment-watch"


PAGE = """<!doctype html><html lang="en"><head><title>x</title><style>
body{margin:0;font:16px/1.5 sans-serif;background:#fff;color:#111}
%s
:focus-visible{outline:3px solid #06c}
</style></head><body>%s<pre id="out"></pre><script>
addEventListener('load', () => { document.getElementById('out').textContent = 'JSON' + JSON.stringify((%s)()) + 'END'; });
</script></body></html>"""


def _measure(tmp_path: Path, css: str, html: str) -> dict:
    code = (SKILLS / "ui-floor-check" / "scripts" / "measure.js").read_text(encoding="utf-8")
    page = tmp_path / "page.html"
    page.write_text(PAGE % (css, html, code.replace("</script", "<\\/script")), encoding="utf-8")
    cp = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={tmp_path / 'profile'}",
                         "--window-size=800,800", "--dump-dom", page.as_uri()],
                        capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
    import html as h
    return json.loads(h.unescape(re.search(r"JSON(\{.*?\})END", cp.stdout, re.S).group(1)))


@pytest.mark.skipif(not CHROME, reason="Chrome is not installed")
def test_the_page_measurement_finds_planted_faults_and_leaves_a_sound_page_alone(tmp_path):
    bad = _measure(tmp_path, ".pale{color:oklch(0.8 0 0)}.wide{width:1900px}.cut{height:20px;overflow:hidden;width:200px}"
                             "button{border:0}.tiny{width:14px;height:14px;padding:0}.narrow{width:80px}"
                             ".pic{background:linear-gradient(#000,#fff)}header{position:sticky;top:0;height:300px}",
                   '<header>Bar</header><p class="pale">Too pale</p><div class="wide">wide</div>'
                   '<div class="cut">This text is much longer than the box that holds it.</div><div class="pic">On a gradient</div>'
                   '<button class="tiny" aria-label="close"></button><button class="narrow">View all selected work</button>'
                   '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACwAAAAAAQABAAA=">')
    assert {"overflow", "contrast", "overImage", "targets", "wrapped", "clipped", "images", "header"} <= set(bad), bad
    assert "Too pale" in bad["contrast"][0] and len(bad["contrast"]) == 1
    good = _measure(tmp_path, "button{padding:12px 18px;background:#ffd34d;color:#111;border:0}.s{overflow-x:auto}.s div{width:1900px}",
                    '<h1>Page</h1><p>Read <a href="#b">more</a> here.</p><button>Book a visit</button>'
                    '<div class="s"><div>wide on purpose</div></div>')
    assert set(good) <= {"width", "note"}, good
