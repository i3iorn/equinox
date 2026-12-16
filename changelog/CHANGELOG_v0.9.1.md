# Changelog — Equinox v0.9.1

**Release Date:** December 16, 2026

## Overview

Tamper-evident audit logging ships with HMAC-SHA256 chain integrity, a fix that stops audit serialization failures from breaking request execution, and hardening of the CI changelog gate and the release-promotion workflow.

## [0.9.1] — 2026-12-16

### Features

**Tamper-evident audit logging**
- Per-record HMAC-SHA256 signatures chained via `prev_sig` → `sig`, with restart continuity and rotation via a `chain_start` header
- PBKDF2-HMAC-SHA256 key derivation for the audit signing key; separated sign/verify operations
- Fail-closed `AuditVerifier` with `allow_unsigned` mode for legacy logs
- New CLI command: `equinox audit verify [--allow-unsigned] LOG_PATH`
- 49 audit tests covering sign/verify round-trip, tampered records, chain mismatch, rotation continuity, legacy unsigned logs, and fail-closed verification

### Bug Fixes

- Audit logger no longer aborts request execution when event details contain non-JSON-serializable values: all writer-side dumps use `default=str`, records stay signed, and the fail-open path can no longer re-raise (regression test added)
- `changelog-check.yml` version-consistency step compared `v0.9.0` against `0.9.0` and could never pass; it now normalizes the `v` prefix while still requiring the v-prefixed version inside the changelog

### CI / Release Engineering

- Release Promotion workflow hardened after it corrupted master's `__init__.py` (stray trailing quote from a buggy `sed`) and failed on the existing `v0.9.0` tag: explicit dev-ref fetch, fail-fast version parsing (no silent `bc` fallback), whole-line version rewrite that heals prior corruption, no-op gate when master is at or ahead of dev, idempotent tag creation, single-tag push, concurrency guard, and a `workflow_dispatch` trigger
- Fixed ruff lint/format violations in the audit modules (F841, W292, formatting)

### Documentation

- Restored `docs/ROADMAP.md` (recovered from a stash; had never been committed to any branch)
- Roadmap now schedules the response JSON-tree right-click copy feature (copy value / key / JSON path, issue #113) for 1.2.0
