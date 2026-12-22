#!/usr/bin/env python3
"""check.py: is everything installed and working? The doctor's rows, one line each. Exit 0 when nothing is broken."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "installer"))
import doctor  # noqa: E402
import places  # noqa: E402

places.leave_project()
raise SystemExit(doctor.main(sys.argv[1:]))
