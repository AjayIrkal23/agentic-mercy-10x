"""The effort level: `max` stays reachable, and a level somebody saved survives the change to a newer model."""
import json

import pytest


def levels(box):
    return {name: row.get("effortLevel") for name, row in box.read()["modelSettings"].items()}


def saved(levels_by_model):
    return {name: {"effortLevel": level} for name, level in levels_by_model.items()}


def test_max_is_open_on_a_new_machine(box):
    """`/effort max` and `effort: max` of an agent are held down by a cap in any setting and by a level the environment names."""
    box.install()
    s = box.read()
    assert "maxEffortLevel" not in s and not [m for m, row in s["modelSettings"].items() if "maxEffortLevel" in row]
    assert not {"CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_SUBAGENT_EFFORT"} & set(s["env"])


@pytest.mark.parametrize("live, overlay, left", [("xhigh", None, None), ("xhigh", "high", "high"), ("max", "max", "max"), ("medium", None, "medium")])
def test_the_cap_of_version_5_goes_and_a_cap_of_the_users_stays(box, live, overlay, left):
    box.v5(maxEffortLevel=live)
    if overlay:
        box.put("settings.user.json", {"maxEffortLevel": overlay})
    for _ in (1, 2):
        box.install()
        assert box.read().get("maxEffortLevel") == left


def test_a_saved_level_moves_on_to_the_newer_model(box):
    """Claude Code saves the level under the model's id. With 5.6 the level saved for 5.5 stopped counting, and nobody was told."""
    box.v5(modelSettings={"claude-opus-5-4": {"effortLevel": "low"}, "claude-opus-5-5": {"effortLevel": "xhigh", "autoCompactWindow": 500000},
                          "claude-sonnet-5-5": {"effortLevel": "high"}, "claude-fable-5-2": {"effortLevel": "high"}})
    for _ in (1, 2):
        box.install()
        assert levels(box) == {"claude-opus-5-4": "low", "claude-opus-5-5": "xhigh", "claude-opus-5-6": "xhigh", "claude-sonnet-5-5": "high",
                               "claude-sonnet-5-6": "high", "claude-fable-5-2": "high", "claude-haiku-5-5": "medium"}
    assert box.read()["modelSettings"]["claude-opus-5-6"] == {"effortLevel": "xhigh"}  # a window is tuned per model and does not move


@pytest.mark.parametrize("live, overlay, opus", [
    ({"claude-opus-5-5": "xhigh", "claude-opus-5-6": "low"}, {}, "low"),  # saved for the new id: never touched
    ({"claude-opus-5-5": "xhigh"}, {"claude-opus-5-6": "high"}, "high"),  # the overlay names the new id
    ({"claude-opus-5-5": "xhigh"}, {"claude-opus-5-5": "xhigh"}, "xhigh"),  # the overlay names the old one
    ({"claude-opus-5-5[1m]": "high", "claude-opus-4-20250514": "low"}, {}, "high"),
    ({"claude-sonnet-5-5": "xhigh"}, {}, "medium"),  # another family
    ({"claude-opus-9-9": "xhigh", "my-gateway-opus-5-5": "xhigh"}, {}, "medium"),  # not an older id of this family
    ({}, {}, "medium")])
def test_which_level_a_new_model_id_starts_with(box, live, overlay, opus):
    box.v5(modelSettings=saved(live))
    box.put("settings.user.json", {"modelSettings": saved(overlay)})
    for _ in (1, 2):
        box.install()
        assert levels(box)["claude-opus-5-6"] == opus


@pytest.mark.parametrize("chosen, starts", [("xhigh", "xhigh"), (None, "medium"), ("cleared", "medium")])
def test_the_next_model_takes_over_only_a_level_somebody_chose(box, chosen, starts):
    """From one version of the package to the next: the level we rendered is nobody's wish, and `/effort auto` is one."""
    box.put("settings.json", {"modelSettings": saved({"claude-opus-5-5": "low", "claude-opus-5-6": "medium"})})
    box.install()
    s = box.read()
    if chosen == "cleared":
        del s["modelSettings"]["claude-opus-5-6"]
    elif chosen:
        s["modelSettings"]["claude-opus-5-6"]["effortLevel"] = chosen
    box.put("settings.json", s)
    template = box.read("settings.template.json")
    template["modelSettings"]["claude-opus-5-7"] = template["modelSettings"].pop("claude-opus-5-6")
    box.put("settings.template.json", template)
    for _ in (1, 2):
        box.install()
        assert levels(box)["claude-opus-5-7"] == starts


@pytest.mark.parametrize("broken", ["high", ["claude-opus-5-5"], {"claude-opus-5-5": "xhigh", "claude-opus-5-6": None}])
def test_a_block_edited_into_nonsense_does_not_stop_the_install(box, broken):
    box.v5(modelSettings=broken)
    box.install()
    assert not [row for row in box.log if row[2].startswith("WARN")] and box.read()["hooks"]["Stop"]


def test_the_package_names_one_present_model_of_each_family(box):
    """A family whose present id is missing here loses the user's level again when its next model comes."""
    import settings_merge
    policy = json.loads((box.root / "hooks" / "model-policy.json").read_text(encoding="utf-8"))
    names = [settings_merge.model_id(name) for name in box.read("settings.template.json")["modelSettings"]]
    assert all(names) and sorted(family for family, _version in names) == sorted({"opus", "sonnet", "haiku", policy["owner_only"]})
