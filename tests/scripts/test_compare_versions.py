"""Tests for scripts/compare_versions.py (ROADMAP P1-3).

The promotion workflow's decision logic lives in a script so it can be unit
tested; the old inline `bc -l` comparison was untestable and silently
produced empty versions when the dev ref was unreadable.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "compare_versions.py"


@pytest.fixture(scope="module")
def compare_script() -> object:
    spec = importlib.util.spec_from_file_location("compare_versions", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run(
    compare_script: object, master: str, dev: str, capsys: pytest.CaptureFixture
) -> tuple[int, dict[str, str], str]:
    exit_code = compare_script.main(["compare_versions.py", master, dev])  # type: ignore[attr-defined]
    captured = capsys.readouterr()
    fields = dict(line.split("=", 1) for line in captured.out.splitlines() if "=" in line)
    return exit_code, fields, captured.err


def test_dev_greater_promotes(compare_script: object, capsys: pytest.CaptureFixture) -> None:
    # 0.10.0 > 0.9.0 must be true (the old bc string compare got this wrong too).
    code, out, _ = _run(compare_script, "0.9.0", "0.10.0", capsys)
    assert code == 0
    assert out["DECISION"] == "promote"
    assert out["NEW_VERSION"] == "0.10.0"


def test_equal_bumps_patch(compare_script: object, capsys: pytest.CaptureFixture) -> None:
    code, out, _ = _run(compare_script, "0.9.0", "0.9.0", capsys)
    assert code == 0
    assert out["DECISION"] == "bump"
    assert out["NEW_VERSION"] == "0.9.1"


def test_dev_behind_fails(compare_script: object, capsys: pytest.CaptureFixture) -> None:
    code, out, err = _run(compare_script, "0.10.0", "0.9.0", capsys)
    assert code == 3
    assert out["DECISION"] == "fail"
    assert "::error::" in err


def test_patch_level_compare(compare_script: object, capsys: pytest.CaptureFixture) -> None:
    code, out, _ = _run(compare_script, "0.9.1", "0.9.2", capsys)
    assert code == 0
    assert out["DECISION"] == "promote"
    assert out["NEW_VERSION"] == "0.9.2"


def test_v_prefix_and_rc_suffix_tolerated(
    compare_script: object, capsys: pytest.CaptureFixture
) -> None:
    code, out, _ = _run(compare_script, "v0.9.0", "0.9.1-rc1", capsys)
    assert code == 0
    assert out["DECISION"] == "promote"
    assert out["NEW_VERSION"] == "0.9.1"


def test_unparseable_input_fails(compare_script: object, capsys: pytest.CaptureFixture) -> None:
    code, _, _ = _run(compare_script, "not-a-version", "0.9.0", capsys)
    assert code == 4
