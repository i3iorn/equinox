# Changelog — Equinox v0.9.3

**Release Date:** December 16, 2026

## Overview

> **Version note:** the 0.9.2 version number was skipped. It existed as a tag for
> under an hour during a broken release run (promotion bumped past it; the tag was
> withdrawn unreleased) - no 0.9.2 release was ever published. The changes listed
> here shipped as 0.9.3.

Release and CI correctness (ROADMAP section 4.2, findings P1-2, P1-3, P3-8, P3-9, P2-7): the CI gate is made honest, the release-promotion decision is tested and fail-fast, the schema reference is generated and permanently verified, and the docs stop lying about shortcuts, coverage, and commands.

## [0.9.3] — 2026-12-16

### CI / Release Engineering

- **Honest CI gate (P1-2)**: the `build` job now runs on PRs as well as pushes (packaging regressions caught pre-merge); `ci-pass` requires all five jobs with no skip path. The Python 3.13 leg runs with `continue-on-error` as the single documented policy exception (GC segfault, issue #112)
- **Workflow linting (P1-2)**: `actionlint` added to pre-commit and CI; `scripts/check_ci_workflow.py` enforces that `ci-pass` needs exactly the other jobs, that none can be skipped by a job-level `if`, that the #112 exception stays documented, and that the release-chain wiring stays intact
- **Tested version compare (P1-3)**: the promotion workflow's inline `bc -l` string comparison (which silently produced empty versions) is replaced by `scripts/compare_versions.py` with unit tests covering `0.10.0 > 0.9.0` (promote), `0.9.0 == 0.9.0` (bump), and `0.9.0 < 0.10.0` (fail - never silently no-op)
- **Promotion hardening (P1-3)**: the bump commit must actually change the file or the workflow fails; the workflow recognizes its own bump-commit push (promotion tail) and stops instead of cutting releases forever; a `workflow_dispatch` dry-run input prints the decision without committing; the release workflow is dispatched explicitly after tagging (GITHUB_TOKEN pushes do not trigger tag events, which is why no release has been built automatically since v0.8.4)
- **Promotion decision and dispatch fixed during release (P1-3 addendum)**: the promotion now releases the version a release PR carries - tag existence (not commit subjects) decides "already released"; the PR #115 merge exposed that a merge commit carries dev's version in its tree, which the version-only comparison misread as needing a bump (it produced a changelog-less 0.9.3 tag that was deleted unreleased). The release dispatch needs the `actions: write` permission (`contents: write` alone fails with HTTP 403 at `gh workflow run`, after bump and tag already pushed)
- **Release smoke test fixed**: it previously installed the wheel and then the editable package, so the wheel was never actually exercised; it now installs the wheel plus test-only dependencies, removes the source tree (conftest.py force-inserts `src/` into `sys.path`), verifies the import resolves to site-packages, runs the core suite against the wheel, and checks the CLI entry point
- **Release notes gate**: stable tags without their own changelog file now fail the release instead of silently publishing another version's notes (v0.9.0's release carried v0.7-era text)
- **Security scanning de-duplicated**: the former security.yml ran the identical bandit + dependency-vulnerability gate on every push and PR, duplicating ci.yml's security job ~1:1 (~450 duplicate executions over 9 months); the weekly CVE sweep moves to `security-weekly.yml`
- **Codecov upload removed**: it had never succeeded (no token configured; the failure was masked by `fail_ci_if_error: false`); coverage is enforced in-run by `--cov-fail-under=74`
- Changelog check now gates only PRs into master (release PRs), not every dev-bound feature PR
- Dependabot config restored (pip + github-actions, weekly) - Dependabot ran pip updates through August without a config file

### Fixed

- **Component-size checker (P3-8)**: `analyze_file()` never called `annotate_parents()`, so class-size violations were reported as `None.method` and methods were never attached to their classes; fixed with a regression test asserting `Class.method` labels
- **Schema reference (P2-7 part 1)**: `storage/schema.sql` was stale (missing `global_variables` from v23, `oauth_clients.token_auth/verify_ssl` from v24, `history.request_correlation_id` from v25); it is now machine-generated from the cumulative migrations (`scripts/generate_schema_reference.py`, `--check` mode) and permanently verified by `tests/storage/test_schema_reference_sync.py`, which executes the reference in memory and diffs its structure against a freshly migrated database (fails on any table/column/index drift, including a removed-column negative test)
- **Repo hygiene (P3-9)**: `bandit-report.json` removed from version control and ignored (with `bandit-ci.json`); generated reports are CI artifacts only

### Documentation

- **Docs claims sweep (P2-7 part 2)**: README/CONTRIBUTING/WORKFLOW/DEVELOPMENT corrected - keyboard shortcuts are `Alt+1`-`Alt+6` / `Ctrl+Enter` / `Ctrl+K` (not `Ctrl+1`-`8` / `Ctrl+R` / `Ctrl+/`), lint commands are `ruff check src/ tests/` and `mypy src` (not `ruff check .` / `mypy src tests`), coverage floor is 74% (not 87%), the test matrix is Python 3.10-3.14, and the changelog link points at the `changelog/` directory instead of a version-pinned file
- **Drift guard**: `scripts/check_docs_claims.py` (CI + pre-commit) fails when any known-stale claim reappears
- `docs/ROADMAP.md` restored from a stash and now carries the response JSON-tree right-click copy feature (issue #113, scheduled 1.2.0); AGENTS.md documents the schema reference regeneration workflow
