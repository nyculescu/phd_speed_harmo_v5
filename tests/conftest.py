"""Shared test set-up.

- The repository root is put on the import path, so the tests run from any working directory.
- A test that needs a simulation carries `pytest.mark.skipif(os.environ.get("V5B2_SIM_TESTS") != "1", reason="needs a simulation")`.
- Five tests in tests/test_readers_stored_outputs.py read closed studies' stored rows in full and are skipped unless V5B2_STORED_FULL=1;
  together they took about half an hour on the laptop (2026-11-27), and test_cf_screen starts four worker processes.
- With V5B2_STRICT_SKIPS=1 a skipped test or module fails, so a machine that lacks data cannot pass by running fewer tests.
- A session that must show that every guarded test ran sets V5B2_STRICT_SKIPS=1 V5B2_STORED_FULL=1. Where no simulation may run, the tests
  that need one then fail under their own names; V5B2_SIM_TESTS=1 is set only where simulations are allowed.
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def strict_skips() -> bool:
    return os.environ.get("V5B2_STRICT_SKIPS") == "1"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    rep = (yield).get_result()
    if strict_skips() and rep.skipped and not hasattr(rep, "wasxfail"):
        rep.outcome, rep.longrepr = "failed", f"skipped under V5B2_STRICT_SKIPS=1: {rep.longrepr}"


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    rep = (yield).get_result()
    if strict_skips() and rep.skipped:
        rep.outcome, rep.longrepr = "failed", f"skipped under V5B2_STRICT_SKIPS=1: {rep.longrepr}"
