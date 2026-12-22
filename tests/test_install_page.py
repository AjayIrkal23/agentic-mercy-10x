"""The installer's page and entry: it shows what happens, ends by itself and returns the installer's own result."""
import json
import urllib.error
import urllib.request

import pytest


@pytest.mark.parametrize("success", [True, False])
def test_the_page_shows_the_run_and_main_returns_its_result(machine, monkeypatch, success):
    import ui
    seen = {}

    def install(target, emit):
        emit("program", "uv", "INSTALLED 1")
        emit("server", "x", "WARN(no)")
        return {"success": success, "todo": ["", "Run `claude` once"]}
    monkeypatch.setattr(ui.Job.run, "__defaults__", (install,))

    def browser(url):
        seen["page"] = urllib.request.urlopen(url).read().decode("utf-8")
        for _ in range(100):
            seen["state"] = json.load(urllib.request.urlopen(url + "api/progress"))
            if seen["state"]["done"]:
                break
        bad = urllib.request.Request(url + "api/progress", headers={"Host": "evil.example"})
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(bad)
    assert ui.main(linger=0, open_page=browser) == (0 if success else 1)
    assert "/api/progress" in seen["page"] and seen["state"]["success"] is success
    assert [s["status"] for s in seen["state"]["steps"]] == ["ok", "warn"] and seen["state"]["todo"] == ["Run `claude` once"]


def test_a_crash_in_the_installer_reaches_the_page(machine, monkeypatch):
    import ui
    monkeypatch.setattr(ui.Job.run, "__defaults__", (lambda *_a: 1 / 0,))
    assert ui.main(linger=0, open_page=lambda _u: None) == 1


def test_an_unknown_option_changes_nothing(machine, capsys):
    import bootstrap
    assert bootstrap.main(["--update"]) == 2
    assert "Usage" in capsys.readouterr().err and not (machine.claude / "installer").exists()
