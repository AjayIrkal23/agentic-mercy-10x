# `docs/`

Repository documentation. `INDEX.md` lists it all.

- `CHANGELOG.md`: one dated section per release, in words a user understands.
- `DIRECTIVES.md`: what the owner asked for, why, and what holds it. `tests/test_directives.py` checks that the named files exist.
- `adr/NNNN-<slug>.md`: only decisions that are hard to reverse, surprising, and a real trade-off.
- `archive/<period>/`: superseded files, kept as they were. They name things that no longer exist; leave them, and leave the folder
  out of searches for stale names.
- `project-templates/`: rule files meant to be copied into other repositories.
