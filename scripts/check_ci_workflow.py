#!/usr/bin/env python3
"""Structural checks on the GitHub Actions workflow set (ROADMAP P1-2).

Guards the invariants that keep the "CI Pass" gate honest:

1. ci-pass's `needs` lists exactly the other ci.yml jobs - nothing that can
   silently disappear from the gate, nothing missing.
2. None of the gated jobs carries a job-level `if:` that could skip it (a
   skipped need counts as success for `needs` consumers). Documented policy
   exceptions must appear as `continue-on-error` with an issue reference
   (issue #112 for the Python 3.13 GC segfault).
3. The security job really runs bandit + the dependency-vulnerability gate.
4. security.yml (the former 90%-duplicate scanning workflow) stays deleted.
5. changelog-check.yml only gates PRs into master (release PRs), not every
   dev-bound feature PR.
6. release.yml is dispatchable (GITHUB_TOKEN pushes cannot trigger its tag
   event, so the promotion workflow must be able to dispatch it), and the
   promotion workflow wires that dispatch and uses compare_versions.py.

Exit 0 when all invariants hold, 1 otherwise.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

WORKFLOWS = Path(".github/workflows")
ERRORS: list[str] = []


def fail(message: str) -> None:
    ERRORS.append(message)


def load(name: str) -> dict:
    path = WORKFLOWS / name
    if not path.exists():
        fail(f"{name}: missing")
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    # YAML 1.1 parses a bare `on:` key as boolean True; GitHub accepts both.
    if True in data:
        data["on"] = data.pop(True)
    return data


def triggers(data: dict) -> dict:
    on = data.get("on")
    return on if isinstance(on, dict) else {}


def main() -> int:
    ci = load("ci.yml")
    jobs = ci.get("jobs", {})
    gate = jobs.get("ci-pass")

    # 1. ci-pass needs exactly the other jobs.
    if not gate:
        fail("ci.yml: missing ci-pass gate job")
    else:
        needs = set(gate.get("needs", []))
        others = set(jobs) - {"ci-pass"}
        if needs != others:
            fail(
                "ci.yml: ci-pass.needs must be exactly the other jobs "
                f"(needs={sorted(needs)} vs jobs={sorted(others)})"
            )
        # 2. No job-level `if:` on a gated job (skip => counted success), and
        #    `continue-on-error` must carry an issue reference.
        for name in sorted(others):
            job = jobs[name]
            if "if" in job:
                fail(
                    f"ci.yml: job '{name}' has a job-level if: (can be skipped, yet gates ci-pass)"
                )
            if "continue-on-error" in job and "#112" not in (WORKFLOWS / "ci.yml").read_text(
                encoding="utf-8"
            ):
                fail(f"ci.yml: job '{name}' uses continue-on-error without documented issue #112")
        test_job = jobs.get("test", {})
        matrix = (test_job.get("strategy") or {}).get("matrix", {})
        include = matrix.get("include") or []
        versions = [
            str(entry.get("python-version")) for entry in include if isinstance(entry, dict)
        ]
        if not versions:
            versions = [str(v) for v in (matrix.get("python-version") or [])]
        if "3.13" not in versions:
            fail(
                "ci.yml: test matrix must include 3.13 (policy exception is continue-on-error, not removal)"
            )

    # 3. Security job content.
    security = jobs.get("security", {})
    steps_text = ""
    for step in security.get("steps", []):
        if isinstance(step, dict) and isinstance(step.get("run"), str):
            steps_text += step["run"] + "\n"
    if "check_dependency_vulnerabilities" not in steps_text:
        fail("ci.yml: security job must run the dependency-vulnerability gate")
    if "bandit" not in steps_text:
        fail("ci.yml: security job must run bandit")

    # 4. The duplicate scanning workflow stays deleted.
    if (WORKFLOWS / "security.yml").exists():
        fail(
            "security.yml exists again - it duplicated ci.yml's security job ~1:1 (bandit + dep-vuln on every push/PR)"
        )

    # 5. Changelog gate only for release PRs (base master).
    cc = load("changelog-check.yml")
    cc_pr = triggers(cc).get("pull_request", {})
    if isinstance(cc_pr, dict) and cc_pr.get("branches") != ["master"]:
        fail("changelog-check.yml: pull_request must target only master (release PRs)")

    # 6. Release chain wiring.
    rel = load("release.yml")
    dispatch = triggers(rel).get("workflow_dispatch")
    if not isinstance(dispatch, dict) or "tag" not in (dispatch.get("inputs") or {}):
        fail(
            "release.yml: must define workflow_dispatch with a 'tag' input (GITHUB_TOKEN pushes cannot trigger the tag event)"
        )
    promo_path = WORKFLOWS / "release-promotion.yml"
    promo_text = promo_path.read_text(encoding="utf-8") if promo_path.exists() else ""
    if "compare_versions.py" not in promo_text:
        fail("release-promotion.yml: must decide versions via scripts/compare_versions.py")
    if "gh workflow run" not in promo_text:
        fail(
            "release-promotion.yml: must dispatch release.yml after tagging (workflow_dispatch survives GITHUB_TOKEN)"
        )
    if not promo_text.strip():
        fail("release-promotion.yml: missing")

    if ERRORS:
        print("check_ci_workflow: FAILED")
        for message in ERRORS:
            print(f"  - {message}")
        return 1
    print("check_ci_workflow: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
