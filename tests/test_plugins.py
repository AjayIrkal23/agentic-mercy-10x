"""Plugins: ours come from commits somebody read, and they load; what the user added, removed or took from elsewhere stays."""
from ccfakes import cc  # noqa: F401 (a fixture)


def test_plugins_come_from_reviewed_commits(cc):
    first = cc.plug()
    assert set(first.values()) <= {"ADDED", "INSTALLED"}
    pins = {m["id"]: m.get("commit", "") for m in cc.manifest["plugins"]["marketplaces"]}
    assert {k: v["source"].get("ref", "") for k, v in cc.markets.items()} == pins and all(len(c) == 40 for c in pins.values() if c)
    assert list(cc.plug()) == ["plugins"]


def test_a_new_pin_reinstalls_the_plugin_and_keeps_its_data(cc):
    cc.plug()
    cc.plugins["ponytail@ponytail"]["sha"] = "0" * 40
    cc.save()
    assert cc.plug()["ponytail@ponytail"] == "UPDATED"
    assert ("plugin", "uninstall", "ponytail@ponytail", "--scope", "user", "--keep-data") in cc.calls


def test_a_marketplace_from_version_5_is_registered_again_at_our_commit(cc):
    """Version 5 registered it without one. Claude Code then ignores the marketplace, and a plugin that is at the right commit
    already stops loading; adding it at the commit is what puts it right. A second run has nothing left to do."""
    import doctor_machine
    pin = next(m for m in cc.manifest["plugins"]["marketplaces"] if m["id"] == "ponytail")
    cc.plug()
    cc.markets["ponytail"] = {"source": {"source": "github", "repo": pin["repo"]}}
    cc.save()
    status, said = doctor_machine.plugin_rows(cc.manifest)
    assert status == "FAIL" and "ponytail@ponytail does not load" in said
    assert cc.plug() == {"ponytail": "ADDED"} and cc.markets["ponytail"]["source"]["ref"] == pin["commit"]
    assert doctor_machine.plugin_rows(cc.manifest)[0] == "PASS" and list(cc.plug()) == ["plugins"]


def test_a_marketplace_the_user_took_from_elsewhere_stays_theirs(cc):
    mine = {"source": {"source": "github", "repo": "me/ponytail-fork"}}
    cc.markets["ponytail"] = mine
    cc.plugins["ponytail@ponytail"] = {"sha": "1" * 40}
    cc.save()
    for _ in range(2):
        assert "ponytail@ponytail" not in cc.plug(own={"ponytail": mine})
        assert cc.markets["ponytail"] == mine and cc.plugins["ponytail@ponytail"]["sha"] == "1" * 40


def test_a_plugin_the_user_removed_or_switched_off_is_left_alone(cc):
    cc.plug()
    del cc.plugins["egm@egm"], cc.markets["egm"]
    cc.plugins["ponytail@ponytail"]["enabled"] = False
    cc.save()
    assert cc.plug() == {"egm@egm": "SKIP(you removed it)"} and "egm" not in cc.markets
    assert cc.plugins["ponytail@ponytail"]["enabled"] is False
    import doctor_machine
    status, said = doctor_machine.plugin_rows(cc.manifest)
    assert status == "PASS" and "you switched off or removed ponytail@ponytail, egm@egm" in said
    del cc.plugins["frontend-design@claude-plugins-official"]
    cc.receipt.drop("plugin", "frontend-design@claude-plugins-official")
    cc.save()
    assert doctor_machine.plugin_rows(cc.manifest) == ("FAIL", "frontend-design@claude-plugins-official not installed")


def test_retired_plugins_go_only_from_a_machine_where_we_installed_them(cc):
    old = {"source": {"source": "github", "repo": "obra/superpowers-marketplace"}}
    cc.markets["superpowers-marketplace"] = old
    cc.plugins["superpowers-lab@superpowers-marketplace"] = {"sha": ""}
    cc.save()
    cc.plug()
    assert "superpowers-lab@superpowers-marketplace" in cc.plugins  # a stranger's own
    cc.receipt.add("came-from", "v5")
    said = cc.plug()
    assert said["superpowers-lab@superpowers-marketplace"].startswith("REMOVED") and said["superpowers-marketplace"] == "REMOVED"
    cc.markets["superpowers-marketplace"] = old
    cc.plugins["superpowers-lab@superpowers-marketplace"] = {"sha": ""}
    cc.save()
    cc.plug()
    assert "superpowers-lab@superpowers-marketplace" in cc.plugins  # installed again by hand: it stays


def test_the_scanner_is_there_and_off_until_the_user_switches_it_on(cc):
    """Switched on, it would cost every session its 17 agents and 6 skills. `claude plugin install` always switches on."""
    import doctor_machine
    scanner = "claude-security@claude-plugins-official"
    assert cc.plug()[scanner] == "INSTALLED" and [p for p, row in cc.plugins.items() if not row.get("enabled", True)] == [scanner]
    status, said = doctor_machine.plugin_rows(cc.manifest)
    assert status == "PASS" and "you switched off" not in said  # that was us
    cc.plugins[scanner]["enabled"] = True  # the user, with /plugin
    cc.save()
    assert list(cc.plug()) == ["plugins"] and cc.plugins[scanner]["enabled"] is True


def test_what_the_user_switched_off_stays_off_when_a_new_pin_installs_it_again(cc):
    cc.plug()
    cc.plugins["ponytail@ponytail"].update(enabled=False, sha="0" * 40)
    cc.save()
    assert cc.plug()["ponytail@ponytail"] == "UPDATED" and cc.plugins["ponytail@ponytail"]["enabled"] is False


def test_a_plan_only_reads(cc):
    assert set(cc.mcp(dry_run=True).values()) == {"WOULD-ADD"} and not cc.servers()
    cc.plug(dry_run=True)
    assert not cc.plugins and not cc.markets and not cc.receipt.items()
