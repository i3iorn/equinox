"""Tests for scripts/check_code_component_size.py (ROADMAP P3-8).

The analyzer read node.parent_class without ever calling annotate_parents,
so class-method violations were reported as "None.method" and methods were
never attached to their classes.

Note: the script skips any path containing "test", and pytest's tmp_path
always does - the file under test is therefore exercised through a relative
path after chdir.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "check_code_component_size.py"


@pytest.fixture(scope="module")
def size_script() -> object:
    spec = importlib.util.spec_from_file_location("check_code_component_size", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def oversized_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An oversized class+method, reachable by a 'test'-free relative path."""
    limit = 800  # DEFAULT_LIMITS["class"]; keep in sync via the asserts below
    lines = ["class Big:", "    def method(self):"]
    lines += [f"        x = {i}" for i in range(limit + 10)]
    (tmp_path / "oversized.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return Path("oversized.py")


def test_class_method_violation_names_the_class(size_script: object, oversized_file: Path) -> None:
    report = size_script.analyze_file(oversized_file)  # type: ignore[attr-defined]

    assert report.classes, "class must be detected"
    big = report.classes[0]
    assert big.name == "Big"
    # P3-8: methods must be attached to their class, not orphaned.
    assert [m.name for m in big.methods] == ["method"]


def test_reported_labels_use_class_qualified_names(
    size_script: object,
    oversized_file: Path,
    capsys: pytest.CaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Violations print 'Class:method' - never the pre-fix 'None:method'."""
    limits = size_script.DEFAULT_LIMITS  # type: ignore[attr-defined]
    assert limits["class"] == 800 and limits["function"] == 120

    monkeypatch.setattr(sys, "argv", ["check_code_component_size.py", "oversized.py", "--limit=10"])
    exit_code = size_script.main()  # type: ignore[attr-defined]
    out = capsys.readouterr().out

    assert exit_code == 1
    assert "Method too large: Big:method" in out
    assert "Class too large: Big" in out
    assert "None" not in out
