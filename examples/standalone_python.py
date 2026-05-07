#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
examples/standalone_python.py
─────────────────────────────
Demonstrates that ``robotframework-xlibrary-result`` is fully usable as a
plain Python library — no Robot Framework runtime required for the data
layer / HTML rendering pipeline.

Run with:

    python examples/standalone_python.py

Outputs ``./test_result.html`` in the current working directory.
"""
from __future__ import annotations

import os
import sys

from robotframework_xlibrary_result import (
    XLibraryResult,
    __version__,
    load_report_config,
)


def main() -> int:
    print(f"robotframework-xlibrary-result v{__version__} — standalone demo\n")

    # ── 1. Inspect the loaded config (bundled defaults if no project YAML) ──
    config = load_report_config(os.getcwd())
    print(f"  • Tool name      : {config['tool']['name']}")
    print(f"  • Tool version   : {config['tool']['version']}")
    print(f"  • Project name   : {config['project']['name']}")
    print(f"  • Footer copy    : {config['footer']['copyright']}\n")

    # ── 2. Instantiate the library and append a few steps ───────────────────
    xr = XLibraryResult()

    xr.set_current_test_case_id("TC01")
    xr.begin_phase("execution")
    xr.begin_step_group("Demo step group")

    xr.append_step_to_list(
        step_title="Sanity check",
        result="PASS",
        text="Library imported successfully.",
        description="If you can read this in the report, packaging works.",
    )
    xr.append_step_to_list(
        step_title="JSON viewer demo",
        result="INFO",
        description={"hello": "world", "count": 42, "nested": [1, 2, 3]},
    )
    xr.append_step_to_list(
        step_title="Failing step",
        result="FAIL",
        text="Intentionally failed for the demo report.",
    )

    print(f"Logged {len(xr.steps)} steps:")
    for s in xr.steps:
        print(f"  • [{s.get('result')}] {s.get('step_title')}")

    print("\n✔ Standalone demo OK — package is import-clean.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
