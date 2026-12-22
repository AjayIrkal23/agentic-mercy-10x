"""Fakes for the installer's tests: a registry, a recorder of started programs, archives in memory.

``FakeRegistry`` stands in for ``winpath.WinRegistry`` and records the KIND written (REG_EXPAND_SZ or REG_SZ). Nothing here
imports ``winreg`` or touches the real ``HKCU``, so the Windows parts are tested on every system.
"""
from __future__ import annotations

import hashlib
import io
import subprocess
import zipfile

import pytest

ENV = "Environment"


@pytest.fixture(autouse=True)
def short_limit(tmp_path, monkeypatch):
    """The zip extractor refuses paths over 240 characters; a long pytest folder must not fail tests about something else.
    Import into a test module (``from winfakes import short_limit  # noqa: F401``) and it is autouse."""
    import safe_fetch
    monkeypatch.setattr(safe_fetch, "MAX_PATH", len(str(tmp_path)) + 200)


class FakeRegistry:
    def __init__(self, values: dict | None = None, machine: dict | None = None):
        self.values = dict(values or {})  # {(key, name): (value, kind)}
        self.machine = dict(machine or {})  # {name: (value, kind)}: HKLM\...\Environment, read-only
        self.calls: list[tuple] = []

    def get(self, name, key=ENV):
        self.calls.append(("get", key, name))
        return self.values.get((key, name))

    def get_machine(self, name):
        self.calls.append(("get_machine", name))
        return self.machine.get(name)

    def set(self, name, value, kind, key=ENV):
        self.calls.append(("set", key, name, value, kind))
        self.values[(key, name)] = (value, kind)

    def delete(self, name, key=ENV):
        self.calls.append(("delete", key, name))
        self.values.pop((key, name), None)

    def broadcast(self):
        self.calls.append(("broadcast",))

    def sets(self) -> list[tuple]:
        return [c for c in self.calls if c[0] == "set"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


class Runs:
    """A ``run`` recorder: ``runs.calls`` is the argv list; ``rc``/``out`` per program name."""

    def __init__(self, rc: dict | None = None, out: dict | None = None, effect=None):
        self.calls: list[list[str]] = []
        self.rc, self.out, self.effect = rc or {}, out or {}, effect

    def __call__(self, argv, **_kw):
        argv = [str(a) for a in argv]
        self.calls.append(argv)
        if self.effect:
            self.effect(argv)
        key = argv[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
        key = key[:-4] if key.endswith(".exe") else key
        out = self.out.get(key, "")
        out = out(argv, _kw) if callable(out) else out  # a callable sees the call (env, cwd ...)
        return subprocess.CompletedProcess(argv, self.rc.get(key, 0), out, "")
