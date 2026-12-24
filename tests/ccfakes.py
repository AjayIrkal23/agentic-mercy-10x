"""A stand-in for `claude mcp` and `claude plugin`, with the refusals the real one was seen to give (2.1.355; standard input in a session: 2.1.358)."""
import json
import os
import subprocess

import pytest


@pytest.fixture
def cc(machine, monkeypatch):
    """A ``claude`` that keeps servers and plugins in memory and refuses what the test names in ``cc.refuse``."""
    import claude_code
    import deps
    import mcps
    import places
    import plugins
    import receipt
    cfg = mcps.config_file()
    settings = machine.claude / "settings.json"
    machine.refuse, machine.calls = set(), []
    machine.plugins, machine.markets = {}, {}
    machine.manifest = deps.load_manifest()
    monkeypatch.setattr(claude_code, "real", lambda *_a: "claude")
    monkeypatch.setattr(places, "which", lambda name: f"/opt/{name}")
    for name in ("CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION"):  # a normal terminal, also when a session runs the tests
        monkeypatch.delenv(name, raising=False)

    def servers():
        return json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"] if cfg.is_file() else {}

    def put(**now):
        cfg.write_text(json.dumps({"mcpServers": {**servers(), **now}}), encoding="utf-8")

    def mcp(*args, stdin=""):
        machine.calls.append(("mcp", *args))
        if args[0] in machine.refuse or (args[0], args[3]) in machine.refuse:
            return 1
        rows = servers()
        if args[0] == "remove":
            del rows[args[3]]
        else:
            assert args[3] not in rows
            if args[-1] == "-" and os.environ.get("CLAUDE_CODE_CHILD_SESSION"):
                return 1
            rows[args[3]] = json.loads(stdin if args[-1] == "-" else args[-1])
            if args[-1] != "-":  # everybody on the machine reads a command line: only where standard input is closed to us, never a header
                assert os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_CHILD_SESSION")
                assert "headers" not in rows[args[3]]
        cfg.write_text(json.dumps({"mcpServers": rows}), encoding="utf-8")
        return 0

    def declared():
        return json.loads(settings.read_text(encoding="utf-8")).get("extraKnownMarketplaces") or {} if settings.is_file() else {}

    def render(**own):
        """The settings step of the installer, which runs before the plugins; ``own``: marketplaces the user declared from elsewhere."""
        keys = plugins.settings_keys(machine.manifest)
        keys["extraKnownMarketplaces"].update(own)
        settings.write_text(json.dumps(keys), encoding="utf-8")

    def save():
        folder = machine.claude / "plugins"
        folder.mkdir(exist_ok=True)
        (folder / "known_marketplaces.json").write_text(json.dumps(machine.markets), encoding="utf-8")
        (folder / "installed_plugins.json").write_text(json.dumps(
            {"plugins": {k: [{"gitCommitSha": v["sha"]}] for k, v in machine.plugins.items()}}), encoding="utf-8")

    def ignored(market):
        said = declared().get(market)
        return bool(said) and said["source"] != machine.markets.get(market, {}).get("source")

    def plugin(*args, timeout=0):
        machine.calls.append(("plugin", *args))
        out, rc = "", 0
        if args[0] == "list":
            out = json.dumps([{"id": k, "enabled": v.get("enabled", True),
                               **({"errors": ["Marketplace is added but ignored."]} if ignored(k.split("@")[1]) else {})} for k, v in machine.plugins.items()])
        elif args[:2] == ("marketplace", "add"):
            repo, _, sha = args[2].partition("#")
            mid = next(m["id"] for m in machine.manifest["plugins"]["marketplaces"] if m["repo"] == repo)
            source = {"source": "github", "repo": repo, **({"ref": sha} if sha else {})}
            if declared().get(mid, {"source": source})["source"] != source:
                rc, out = 1, "its source doesn't match its extraKnownMarketplaces entry"
            else:
                machine.markets[mid] = {"source": source}
        elif args[:2] == ("marketplace", "remove"):
            del machine.markets[args[2]]
        elif args[0] == "install":
            machine.plugins[args[1]] = {"sha": machine.markets[args[1].split("@")[1]]["source"].get("ref", "")}
        elif args[0] == "disable":
            machine.plugins[args[1]]["enabled"] = False
        elif args[0] == "uninstall":
            del machine.plugins[args[1]]
        save()
        return subprocess.CompletedProcess(args, rc, out, "")

    def plug(own=None, **kw):
        render(**(own or {}))
        return dict(plugins.ensure(machine.manifest, **kw))
    monkeypatch.setattr(mcps, "_claude", mcp)
    monkeypatch.setattr(plugins, "_claude", plugin)
    machine.receipt, machine.servers, machine.put, machine.save = receipt, servers, put, save
    machine.mcps, machine.places, machine.plug = mcps, places, plug
    machine.mcp = lambda **kw: dict(mcps.ensure(**kw))
    return machine
