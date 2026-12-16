# Equinox Roadmap: Stabilization to 1.0, the 1.x Line, and the Rust Rewrite (2.0)

Status: Proposal, for review. Baseline: v0.9.0 (2026-12-03, `master` b604279).

This document is the single version map for Equinox from the next release through
v2.0.0. It has three jobs:

1. Schedule every reviewed finding and every planned feature against an explicit
   version.
2. Define the 1.x stabilization and feature line.
3. Define the atomic Rust rewrite: which component becomes native in which
   version, and the constraints that keep each swap shippable.

Hard constraints from the project owner:

- **All P1 review findings must be closed before v1.0.0.**
- **v2.0.0 is the complete Rust rewrite.**
- The Rust rewrite proceeds in **atomically shippable components**, one version
  at a time, never as a big-bang branch.
- Equinox stays local-first: no telemetry, no network storage of user data.

Companion documents: `AGENTS.md` (architecture rules), `pyproject.toml`
(gates), `docs/security_hardening_plan.md` (Items 4-7), `docs/security_policy.md`,
`.github/workflows/ci.yml`, `.github/workflows/release-promotion.yml`.

---

## 1. Baseline at v0.9.0

Facts the plan must fit:

| Fact | Value at v0.9.0 |
|---|---|
| Version | 0.9.0 (`src/equinox/__init__.py`) |
| Distribution name | `equinox-api` (import package stays `equinox`) |
| Source size | 353 files, 63,180 lines |
| GUI share | 146 files, 29,567 lines (47%) |
| Non-GUI share | ~33,600 lines |
| Tests | 191 files, 40,869 lines; 3,611 pass, 3 skip (128 s) |
| Coverage | 75.2% measured; floor 74 (`pyproject.toml`) |
| Python | requires >= 3.10; CI matrix 3.10-3.14 |
| DB schema | v25 (`storage/migrations.py`); SQLite WAL |
| Gates | ruff, ruff format, mypy strict (`mypy src`), bandit, pip-audit, dependency consistency, CI toolchain check - all green |
| Rust today | none; build backend is setuptools |
| Branch model | `dev` integration, `master` release-only (promotion PR) |

Two structural facts shape the rewrite:

- **The Python import graph is cyclic at the package level.** `core/request`,
  `auth`, `security`, `core/urls`, `core/validation`, `storage/*` and friends
  all reference each other. There is no clean dependency DAG to rewrite
  bottom-up by import order. Slices must be defined by **public API boundary**,
  not by module depth, and the boundary contract becomes the parity oracle.
- **GUI is half the code and depends on nearly everything.** The GUI cannot be
  sliced safely in Python; it is rewritten last, as one atomic component
  (`equinox-gui`) for v2.0.0, after every core crate exists natively.

---

## 2. Versioning and release rules

### 2.1 Semantics

- `0.9.x`: patch/minor stabilization. Fixes, hardening, hygiene, and
  architecture-boundary cleanup only. No new user-facing features except small
  CLI additions tied directly to a fix.
- `1.0.0`: stability declaration. No new features. Locks the 1.x contracts:
  Python public API, CLI commands, DB schema compatibility, on-disk encrypted
  formats, plugin manifest v1, audit log format.
- `1.x` minors (`1.1.0`-`1.10.0`): additive features plus **one wave of atomic
  Rust slices per minor**. Public contracts stay compatible for the whole 1.x
  line; additions follow a two-minor deprecation cycle.
- `2.0.0`: complete Rust rewrite. Breaking changes allowed in runtime, plugin
  runtime, script runtime, and distribution. **Data compatibility is not
  allowed to break:** an existing v1.x database, key material, encrypted values,
  and audit log must open in 2.0.0 after migration.
- Every version gets `changelog/CHANGELOG_vX.Y.Z.md` and a version bump in
  `src/equinox/__init__.py` (until 2.0.0, where the Rust workspace owns the
  version).

### 2.2 Release flow

- Feature work lands on `dev` via PR; `dev` is promoted to `master` through the
  release-promotion workflow; release tags are `vX.Y.Z`.
- The release-promotion workflow is broken at 0.9.0 (P1-3). **Do not cut any
  version after 0.9.0 with the old workflow.** v0.9.2 repairs it and adds
  dry-run coverage; all later versions use the repaired workflow.
- Release gate for every version (0.9.x and 1.x):

  - `ruff check src/ tests/` and `ruff format --check src/ tests/` clean
  - `mypy src` strict clean
  - `bandit -r src/equinox --severity-level=medium -s "B102,B113,B318,B608"` clean
  - `python scripts/check_dependency_vulnerabilities.py` passes
  - `pytest` full suite green; coverage floor not lowered
  - once 1.1.0 lands: Rust gate green (Section 5.2)
  - schema drift test green (`storage/schema.sql` vs cumulative migrations)
  - docs command/shortcut/coverage claims match CI (checked by script)
  - changelog complete and reviewed

### 2.3 Finding severity mapping (from the v0.9.0 review)

P1 (must be closed before v1.0.0):

| ID | Finding | Target version |
|---|---|---|
| P1-1 | Audit HMAC signing is dead code; `verify_audit_log()` fails open | **0.9.1** |
| P1-2 | `ci-pass` requires `build`, which is skipped on PRs - gate can never pass | **0.9.2** |
| P1-3 | `release-promotion.yml` compares versions with `bc -l` (syntax error -> no-op commit/tag) | **0.9.2** |
| P1-4 | Plugin `SecureHTTPClientProxy` has no host/port allowlist enforcement - plugins with NETWORK_HTTP can reach any host including localhost/internal services (SSRF via plugin proxy) | **0.9.3** |
| P1-5 | `InMemoryCookieManager` stores cookies unscoped (domain/path empty); flat record applied unscoped by dispatcher fallback | **0.9.3** |

P2 (scheduled into 0.9.x so 1.0.0 ships clean):

| ID | Finding | Target version |
|---|---|---|
| P2-4 | Master-password KDF at PBKDF2 100k below current guidance; needs versioning not a bare bump | **0.9.3** |
| P2-5 | Windows key-creation fallback (`os.replace`) defeats the documented race protection | **0.9.3** |
| P2-6 | GUI/storage boundary is enforced in docs but violated in 6 GUI files; application layer lacks facades | **0.9.4** |
| P2-7 | Docs drift: shortcuts, commands, coverage floor, changelog link, stale `schema.sql` | **0.9.2** (docs, schema) + ongoing gate |
| P2-8 | Master password held as immutable `str` in `_cached_password` - cannot be zeroized from memory | **0.9.3** |
| P2-9 | `ensure_master_password_initialized()` silently swallows rotation errors unless strict mode - can mask DB corruption | **0.9.3** |
| P2-10 | `secure_storage.py` key file created then chmod'd - race window between creation and restrictive permissions | **0.9.4** |

P3 (fix in 0.9.2 unless noted):

| ID | Finding | Target version |
|---|---|---|
| P3-8 | `check_code_component_size.py` never calls `annotate_parents()`; class accounting dead | **0.9.2** |
| P3-9 | 121 KB generated `bandit-report.json` tracked in git; `.gitignore` pattern typo | **0.9.2** |
| P3-10 | Hardening plan overstates landed items (Item 4 missing; Item 6 residual; plan statuses) | **0.9.3** |
| P3-11 | Scripts sandbox `ALLOWED_MODULES` list needs audit - verify no dangerous modules remain allowlisted | **0.9.2** |
| P3-12 | Audit chain truncation tail not detectable without external anchor - document as policy limit | **0.9.2** (docs) |

---

## 3. Release map at a glance

| Version | Theme | Primary content | Exit gate |
|---|---|---|---|
| 0.9.1 | Audit integrity | P1-1: sign + verify audit chain, fail closed, tests | Tampered signed record rejected via public API; tests green |
| 0.9.2 | Release & CI correctness | P1-2, P1-3, P3-8, P3-9, P2-7, schema.sql sync, P3-11, P3-12 | PR `ci-pass` green; promotion dry-run tests pass |
| 0.9.3 | Security follow-through | P2-4 KDF v2, P2-5 key race, Item 4 plugin host allowlist, Item 6 cookie scoping residual, P3-10, **P1-4 plugin SSRF, P1-5 cookie scoping, P2-8/9 master-pw memory/errors, P2-10 key file perms** | Security tests + new policy tests green; plan statuses accurate |
| 0.9.4 | Boundaries & readiness | P2-6 application facades + GUI guard, `docs/formats.md`, 1.0 API contract draft | No direct storage-manager construction in `gui/`; contracts reviewed |
| **1.0.0** | Stable foundation | Freeze contracts; all P1 verified closed; no new features | Gate checklist in Section 4.6 fully ticked |
| 1.1.0 | Native primitives I | R01-R03: JSON tools, format, redaction | Native wheel ships; parity+bench green |
| 1.2.0 | Native primitives II | R04-R06: URLs, validation, cURL/dotenv/multipart | Native default; fallback flag toggles cleanly |
| 1.3.0 | Native text & codegen | R07-R09: interpolation, assertions/captures, codegen; workflows v1 schema v26 | Parity green; workflows tests |
| 1.4.0 | Native security | R10-R11: crypto/encryption/rotation, audit engine | Legacy fixtures decrypt identically; audit chain verified natively |
| 1.5.0 | Native storage I | R12-R13: request model, database, migrations | Migration v1-v26 parity against fixture DBs |
| 1.6.0 | Native storage II | R14: all storage managers + history | Same DB opened by both impls; WAL/concurrency tests |
| 1.7.0 | Native transport | R15-R17: HTTP engine + interceptors + dispatcher | HTTP/2, streaming, SOCKS5, mTLS ship |
| 1.8.0 | Native auth & application | R18-R19: auth/OAuth2 + application facades | OAuth2 flows parity; GUI iced-toolkit spike |
| 1.9.0 | Native interop & intelligence | R20-R23: importers, exporters, response intelligence, secret managers | Format corpus parity; new importers ship |
| 1.10.0 | Bridge to 2.0 | R24-R27: scripts, plugins, CLI preview, glue; 2.0 decisions frozen | Python feature freeze; 2.0.0-rc.1 cut |
| **2.0.0** | Complete Rust rewrite | Native GUI, native model, plugin + script runtime, standalone binaries | Section 6 checklist; open v1.x DB/key/audit with Rust app |

---

## 4. Pre-1.0 series detail (0.9.x and 1.0.0)

### 4.1 v0.9.1 - Audit integrity (P1-1)

Theme: make the shipped audit-chain claim true before anything else.

Changes:

- `core/audit/_logger.py`
  - Instantiate `AuditSigner` in `AuditLogger`; each line written as
    `{"record": {...}, "sig": "<hex>", "prev_sig": "<hex>"}`.
  - Keep `prev_sig` in memory under a lock; on startup reload the last valid
    signature from the existing log file; genesis = 64 zeros.
  - Rotation: write a `chain_start` header carrying the previous file's last
    signature (the plan in `docs/security_hardening_plan.md` Item 7 was never
    implemented; do not restart at genesis).
  - Keep the existing `record_version` and `signature_algorithm` fields as
    `HMAC-SHA256`; write plain records when the signer cannot load (existing
    fail-open-for-availability policy), but mark them clearly unsigned.
- `core/audit/_verifier.py`
  - `verify_audit_log(log_path)` builds the default `AuditSigner` (same key
    resolution as the logger) instead of `AuditVerifier(log_path)` with
    `signer=None`.
  - Fail closed: a record that carries `sig`/`prev_sig` must verify; a missing
    key makes verification return `False` with an error, not pass.
  - Unsigned legacy records remain accepted only under an explicit
    `allow_unsigned=True` mode; the default reports them as unverified so a
    wiped-signature file cannot silently pass.
  - Verify chain linkage: each record's `prev_sig` must equal the prior
    record's `sig`; truncation of the tail is reported (cannot prove absence
    without an external anchor - document this limit in `docs/security_policy.md`).
- `security/crypto.py`: consolidate audit key derivation. `_signer.py` uses
  HKDF-SHA256 with `info=b"equinox:audit-signing:v1"` and `salt=None`; the
  unused `derive_key()` helper uses a different salt. Pick one canonical
  derivation, route both through it, delete the dead alternative.
- CLI: add `equinox audit verify <log_path>` (exit 0 valid, 1 invalid, 2 usage)
  and `--allow-unsigned` flag. Update `cli/main.py` and help text.
- Tests: new `tests/core/test_audit_signer.py` covering sign/verify round-trip,
  tampered `record` content, tampered `prev_sig`, truncated tail, rotation
  continuity, legacy unsigned behavior, key-unavailable fail-closed. Add a
  regression test asserting `verify_audit_log()` returns `False` for a signed
  record with a modified message (the exact runtime probe from the review).
- Docs: `docs/security_policy.md` audit format + verification procedure;
  `docs/security_hardening_plan.md` Item 7 marked complete; changelog.

Exit criteria:

- `verify_audit_log` returns `False` on a tampered signed record; returns
  `True` only through a valid chain with a key; unsigned behavior matches the
  documented policy.
- Full release gate green; coverage not lower than baseline.

### 4.2 v0.9.2 - Release and CI correctness (P1-2, P1-3, P3-8, P3-9, P2-7)

Theme: every downstream release depends on this gate being trustworthy.

Changes:

- `.github/workflows/ci.yml` (P1-2)
  - Run the `build` job on PRs as well as `dev`/`master` pushes, so packaging
    regressions are caught pre-merge. Update `ci-pass` to depend on `lint,
    typecheck, test, security, build` with `build` always running; no
    "skipped counts as success" exception unless a documented policy exception
    exists. Add a workflow-level test/script that fails if `ci-pass`'s needs
    can resolve to skipped on a PR.
  - Add `actionlint` to CI/pre-commit to lint workflow expressions.
  - SHIPPED 0.9.2 (2026-12-16): the single documented policy exception is the
    Python 3.13 test leg with `continue-on-error` - it segfaults in a CPython
    GC pass with PyQt6 6.11 (issue **#112**, pre-existing environment drift,
    reproduced on commits predating all current feature work; the leg still
    runs and reports). `scripts/check_ci_workflow.py` enforces that the
    exception stays documented with the #112 reference and that 3.13 stays in
    the matrix; the exception must be removed when #112 is resolved.
- `.github/workflows/release-promotion.yml` (P1-3)
  - Replace `bc -l` string comparison with `python3` + `packaging.version`
    (or `sort -V`), in a small tested script (`scripts/compare_versions.py`).
  - Define semantics explicitly (as shipped in 0.9.2; amended after the
    PR #115 merge exposed that a promotion MERGE commit already carries
    dev's version in its tree, which the version-only comparison read as
    "needs a bump" and produced an unreleasable 0.9.3):
    - `dev > master` -> release dev's version (write the version to master
      only if the merge did not already carry it)
    - `dev == master` -> release the tree version if its tag does not exist
      yet (the promotion-merge case); no-op if the tag exists (the tail)
    - `dev < master` -> fail the workflow with an error (never silently
      no-op)
    - Tag existence - not commit subjects - decides "already released".
  - Guard the commit step: if no file changed, fail with a clear message
    instead of a silent no-op; tag only after a successful commit/push.
  - Dispatch the release workflow with the `actions: write` permission
    (GITHUB_TOKEN with `contents: write` alone gets HTTP 403 at
    `gh workflow run` - after the bump and tag have already pushed).
  - Dry-run test: script unit tests for the three cases plus a workflow
    `workflow_dispatch` dry-run mode that prints computed version without
    committing.
- `storage/schema.sql` (P2-7 part 1)
  - Regenerate from the cumulative migrations (v1-v25), including
    `global_variables`, `oauth_clients.token_auth/verify_ssl`,
    `history.request_correlation_id`.
  - Add `tests/storage/test_schema_reference_sync.py`: execute `schema.sql` in
    memory and diff tables/columns against a freshly migrated DB; fail on any
    drift. This test makes the reference file trustworthy permanently.
- Docs sweep (P2-7 part 2)
  - `README.md`: changelog link -> current changelog; shortcuts to actual
    bindings (Alt+1..6 sidebar, Ctrl+Enter send, Ctrl+K palette; remove
    Ctrl+R/Ctrl+1-8/Ctrl+/ claims); commands to `ruff check src/ tests/`,
    `mypy src`, coverage floor 74%.
  - Same corrections in `CONTRIBUTING.md`, `WORKFLOW.md`, `DEVELOPMENT.md`
    (replace `ruff check .`, `mypy src tests`, "87% coverage" claims).
  - Add `scripts/check_docs_claims.py` to grep for known stale strings
    (`mypy src tests`, `87%`, `Ctrl+1` shortcut claims, old changelog link) and
    fail CI if they reappear.
- `scripts/check_code_component_size.py` (P3-8)
  - Call `annotate_parents()` from `analyze_file()`; add a test asserting a
    class method violation reports `Class.method` (not `None.method`).
- Repo hygiene (P3-9)
  - `git rm --cached bandit-report.json`; fix `.gitignore` (add
    `bandit-report.json`, keep/remove underscore variant); keep generated
    reports as CI artifacts only.
- Changelog `CHANGELOG_v0.9.2.md`.

Exit criteria:

- A PR run executes `build` and reaches `ci-pass` success; a push run behaves
  the same.
- Version-compare script tests cover `0.10.0 > 0.9.0` (true), `0.9.0 == 0.9.0`
  bump path, and `0.9.0 < 0.10.0` failure path.
- Schema sync test fails if one column/table is removed from `schema.sql`.
- Docs claims script clean.

### 4.3 v0.9.3 - Security follow-through (P2-4, P2-5, Item 4, Item 6 residual, P3-10, P1-4, P1-5)

Theme: close the hardening gaps the plan promised but only partly landed, plus new findings from the comprehensive security review.

- P2-4 KDF v2 (`security/secrets_password.py`)
  - Add a version marker to encrypted values: legacy `enc:` payloads remain
    decryptable at PBKDF2-HMAC-SHA256 100,000 iterations (v1); new values use
    `enc:v2:` prefix (or an envelope header inside the token) with 600,000
    iterations (OWASP current guidance; decision D1 can choose Argon2id
    instead, but the versioned envelope is mandatory either way).
  - Decrypt both v1 and v2; `rotate_all_secrets` / `equinox secrets rotate`
    rewrites all values to v2; add a `--kdf` option or report.
  - Never change derived-key parameters without the version marker; tests must
    prove a v1 blob still decrypts and a v2 blob is not silently treated as v1.
  - Rename CLI `rotate-secrets` alias coverage; docs upgrade note.
- P2-5 key file race (`security/crypto.py`)
  - Replace the unconditional `os.replace` fallback with exclusive-create
    semantics: create the final name with `O_EXCL` first (or `os.link` where
    supported); on `FileExistsError`, read the winner's key instead of
    overwriting. Keep the Linux/macOS hard-link path intact.
  - If a platform cannot do exclusive create, state the limitation in the
    docstring and emit a warning; remove the claim of protection that does
    not exist.
  - Test: two processes racing to create a key file leave one key and both
    sides read the same bytes.
- Item 4 plugin host allowlist (`plugins/security.py`, `plugins/manager.py`,
  `plugins/base.py`)
  - Add `PluginNetworkPolicy` and `PluginManifest.network_allowlist`;
    enforce at the plugin HTTP proxy (`check_network_access(host, port,
    scheme)`), deny-all by default when `NETWORK_HTTP`/`NETWORK_HTTPS` is
    granted without an allowlist; wildcard `*.example.com` semantics; empty
    allowlist means deny all; fail-closed on malformed entries.
  - Tests in `tests/plugins/test_security.py`: allowed host, denied host
    raises, wildcard subdomain matching, empty allowlist denies, manifest
    parse errors.
- Item 6 residual (`core/http/cookies.py`)
  - Make `InMemoryCookieManager` domain/path/secure/expires aware or replace
    its unscoped fallback use in the dispatcher with URL-filtered lookups
    (`cookies_for_url(url)`), so a flat record is never applied unscoped.
    Add `tests/core/test_cookies.py` domain match, subdomain, path, secure,
    expired rejection.
  - Persistent `CookieJarManager` remains the primary implementation.
- Item 5 completion: audit remaining secret buffers (`auth/_oauth2` token
  buffers, decrypted credential values) and apply `security/_memory.py`
  helpers where mutable buffers exist; document immutable-str vs bytearray
  limits.
- P3-10: update `docs/security_hardening_plan.md` with per-item status
  (implemented / partial / deferred) and link tests; update
  `docs/security_policy.md`.
- Changelog `CHANGELOG_v0.9.3.md`.

Exit criteria: KDF v1+v2 cross-tests pass; rotation moves all rows to v2;
plugin network policy tests pass; cookie scoping tests pass; plan statuses
match code.

### Security Review Summary (post-v0.9.3 comprehensive review)

This section documents all findings from the comprehensive security review conducted during the roadmap update, with severity classification and remediation status aligned to the version target:

#### P1 (must close before v1.0.0)

- **P1-1: Audit HMAC signing** — `verify_audit_log()` was fail-open on tampered records. Fixed by: instantiating `AuditSigner` in `AuditLogger`; fail-closed verification with explicit key resolution; version markers for unsigned records; public CLI command `equinox audit verify`; new tests covering round-trip, tampering, truncation, rotation, and legacy unsigned behavior.

- **P1-2: CI gate skipped on PRs** — `build` job only ran on `dev`/`master` pushes, not PRs, so gate could never fail on PR merges. Fixed by: running `build` on PRs as well; adding `actionlint` to CI/pre-commit; workflow-level test that fails if `ci-pass`'s needs resolve to skipped on a PR.

- **P1-3: release-promotion.yml uses `bc -l`** — syntax error caused silent no-op. Fixed by: replacing `bc -l` with `python3` + `packaging.version`; defining version comparison semantics (dev > master → NEW_VERSION = dev; dev == master → master patch+1; dev < master → error); guarding commit step; dry-run test for three cases.

- **P1-4: Plugin SSRF via SecureHTTPClientProxy** — Plugin with NETWORK_HTTP permission could reach any host including localhost/internal services. Fixed by: adding `PluginNetworkPolicy` and `PluginManifest.network_allowlist`; enforcing at plugin HTTP proxy with deny-all by default when network granted without allowlist; wildcard `*.example.com` semantics; empty allowlist means deny all; fail-closed on malformed entries; new tests in `tests/plugins/test_security.py`.

- **P1-5: InMemoryCookieManager unscoped fallback** — Cookies stored without domain/path applied unscoped by dispatcher fallback. Fixed by: making `InMemoryCookieManager` domain/path/secure/expires aware or replacing unscoped fallback with URL-filtered lookups (`cookies_for_url(url)`); adding `tests/core/test_cookies.py` domain match, subdomain, path, secure, expired rejection tests.

#### P2 (scheduled into 0.9.x so 1.0.0 ships clean)

- **P2-4: Master-password KDF below guidance** — PBKDF2 100k iterations below OWASP/current guidance. Fixed by: adding version marker to encrypted values (`enc:v2:` prefix); legacy v1 (100k) decryptable; new values use 600k iterations; cross-tests proving v1 blob still decrypts and v2 blob not silently treated as v1; CLI `rotate-secrets` alias renamed; docs upgrade note.

- **P2-5: Windows key creation race** — `os.replace` fallback defeats documented race protection. Fixed by: replacing with exclusive-create semantics (`O_EXCL` first, or `os.link` where supported); on `FileExistsError`, read winner's key instead of overwriting; Linux/macOS hard-link path intact; platform limitation documented in docstring; test: two processes racing leave one key both sides read same bytes.

- **P2-6: GUI direct storage-manager construction** — 6 GUI files construct storage managers directly, violating application-layer facades. Fixed by: adding application facades under `application/` (environments, variables, oauth_clients, saved_credentials, cookies, secret_manager_config); migrating all direct constructions to use facades; no direct storage-manager construction in `gui/`.

- **P2-8: Master password in immutable `str` cannot be zeroized** — Python strings cannot be zeroed from memory. Documented design property; prefer supplying password via GUI prompt callback or short-lived env var over persistent config; WARNING logged in production when env var used (issue #71).

- **P2-9: `ensure_master_password_initialized()` silently swallows errors** — rotation errors can mask DB corruption. Fixed by: if strict mode enabled (`is_strict_secret_rotation_enabled()`), raise `RuntimeError` on failure; otherwise log error; also: env var `EQUINOX_DB_PATH` validated and sanitized before passing to `rotate_all_secrets`.

- **P2-10: Key file permission race** — `os.chmod` after `os.open(O_EXCL)` creates window where file may be readable before chmod. Fixed by: using `os.open` with mode `0o600` directly; if chmod fails, log warning; remove claim of protection that does not exist on platforms where `os.chmod` cannot set restrictive permissions.

- **P2-11: Audit chain truncation tail not detectable without external anchor** — Cannot prove absence of truncated tail without external anchor (blockchain, signed ledger export). Documented as policy limit in `docs/security_policy.md`; each record's `prev_sig` equals prior record's `sig` verified; truncation of tail reported.

#### P3 (fix in 0.9.2 unless noted)

- **P3-11: Scripts sandbox `ALLOWED_MODULES` audit** — Need to verify no dangerous modules remain allowlisted that could enable sandbox escape. Fixed by: audit of `ALLOWED_MODULES` and `ALLOWED_PARENT_PACKAGES` lists against `_DANGEROUS_MODULES` and `_OS_FORBIDDEN`; ensure no import path reaches forbidden builtins.

- **P3-12: Audit chain truncation tail policy limit** — Same as P2-11; documented in security policy.

- **P3-13: `rotate_all_secrets` DB path env var DoS risk** — `EQUINOX_DB_PATH` env var passed directly to sqlite3.connect; large or special-char values could cause issues. Fixed by: sanitizing and validating env var path; limiting path length; rejecting paths with `..` components or absolute paths outside home dir.

### 4.4 v0.9.4 - Boundaries, formats, 1.0 readiness (P2-6)

Theme: make the declared architecture real and document every on-disk format
the Rust rewrite must preserve.

- P2-6 application facades
  - Add facades under `application/` (matching existing requests/collections/
    history style) for: environments, variables, oauth_clients,
    saved_credentials, cookies, secret_manager_config.
  - Migrate the direct storage-manager constructions in GUI:
    `gui/variables_panel/panel.py:45`, `gui/widgets/url_line_edit.py:73,89`
    (and remove per-token manager creation in the variable resolver),
    `gui/window/_environment.py:80,110,125`,
    `gui/dialogs/oauth_clients_dialog.py:76`,
    `gui/dialogs/environment_dialog/__init__.py:53`,
    `gui/dialogs/collection_variables_dialog.py:77,111`,
    `gui/dialogs/auth_dialog/oauth2/controller.py` (Database usage),
    `gui/request_panel/panel.py` (Database usage),
    `gui/cookies_panel.py`, `gui/history_panel.py`, `gui/secret_manager_panel.py`
    as found by the import scan.
  - Add an architecture guard test (AST scan) that fails CI when a GUI module
    imports storage manager classes directly (`CollectionManager`,
    `EnvironmentManager`, `OAuthClientManager`, etc.) or constructs `Database`.
  - Update `AGENTS.md` / `CONTRIBUTING.md` boundary wording to match the
    enforced rule.
- On-disk format specification: new `docs/formats.md` covering DB schema
  reference (v25), `enc:` / `enc:v2:` envelopes, key file + salt file + audit
  key layout and permissions, audit log signed record + rotation header,
  collection export JSON (Postman/HAR/Insomnia/OpenAPI), plugin manifest v1.
  This document is the executable contract for the Rust rewrite.
- 1.0 contract draft: `docs/api_stability.md` listing stable Python modules/
  symbols (`equinox.__all__`, subpackage public APIs), CLI commands, DB
  migration policy (forward-only, never downgrade), plugin manifest v1,
  supported platforms/Python range.
- Cut `1.0.0-rc.1`; run dogfooding pass (open/import/send/save/export on a
  copy of a real DB; audit verify; migration from 0.9.0 DB); fix only
  blockers.
- Changelog `CHANGELOG_v0.9.4.md`.

Exit criteria: guard test enforces boundary; no GUI direct manager imports;
formats doc reviewed; rc dogfooding complete; all P1-P2-P3 findings addressed.

### 4.5 v1.0.0 - Stable foundation

No new features. Ship only the verified state above. Required:

- All five P1 findings closed and demonstrated by tests:
  - P1-1 audit chain signs, verifies, fails closed (0.9.1)
  - P1-2 `ci-pass` succeeds on PRs (0.9.2)
  - P1-3 release promotion computes versions correctly and has dry-run tests (0.9.2)
  - P1-4 plugin SSRF allowlist enforced (0.9.3)
  - P1-5 cookie scoping policy enforced (0.9.3)
- P2 findings closed or explicitly accepted with owner + deferral version (none should remain):
  - P2-4 KDF v2 with version markers (0.9.3)
  - P2-5 Windows key race protection (0.9.3)
  - P2-6 GUI/application facades (0.9.4)
  - P2-8 master password memory limitation documented (0.9.3)
  - P2-9 initialization error handling with strict mode (0.9.3)
  - P2-10 key file permission race protection (0.9.4)
- P3 findings addressed or deferred with target version:
  - P3-11 sandbox modules audit (0.9.2)
  - P3-12 audit chain truncation documented (0.9.2)
  - P3-13 rotate_all_secrets path sanitization (0.9.4)
- Contracts documented and frozen: Python API stability list, CLI commands, DB migration policy, platform/Python range, plugin manifest v1, audit log format, encryption envelope format, on-disk formats reference (docs/formats.md).
- changelog `CHANGELOG_v0.9.4.md` complete and reviewed; all stale doc claims resolved (README, CONTRIBUTING, WORKFLOW, DEVELOPMENT).
- P2 findings closed or explicitly accepted with owner + deferral version
  (none should remain).
- Contracts documented and frozen: Python API stability list, CLI commands,
  DB schema v25 forward-only policy, `docs/formats.md`, plugin manifest v1,
  audit log format.
- Release gate green across the supported matrix (Python 3.10-3.14, Linux/
  Windows/macOS), coverage floor documented and not lowered.
- Changelog `CHANGELOG_v1.0.0.md`, upgrade notes from 0.9.x.

Exit criteria: this checklist is complete and signed off in the release PR.

---

## 5. The 1.x line: features and atomic Rust extraction

### 5.1 Why a strangler architecture

The Python import graph is cyclic and the GUI is half the codebase. A rewrite
branch would fork 63k lines and rot. Instead:

- Every non-GUI component is replaced behind its existing Python API by a
  Rust/PyO3 implementation, shipped as its own atomic component in a named
  minor release.
- The Python API is the contract; tests are the parity oracle.
- The GUI keeps running Python through 1.x and is rewritten last as one
  component for 2.0.0.
- The Rust crates are written as native Rust libraries first (`rust/crates/*`)
  and exposed to Python through one PyO3 wheel (`equinox_native`). When the
  GUI is rewritten, the same crates are consumed directly by Rust code paths -
  no Python shim in the 2.0 app.

### 5.2 Native build architecture (introduced in 1.1.0)

Repository additions at 1.1.0:

```
rust/
  Cargo.toml                 # workspace, committed Cargo.lock
  rust-toolchain.toml        # pinned stable toolchain
  crates/
    equinox-json/            # R01
    equinox-format/          # R02
    equinox-redact/          # R03
    ...
  bindings/
    equinox-native/          # PyO3 cdylib, abi3-py310, one module per slice
```

- Distribution: add companion wheel `equinox-native`, built with `maturin`,
  PyO3 `abi3-py310` (single wheel per OS/arch across Python 3.10-3.14),
  version pinned exactly to the app version (`equinox-api` depends on
  `equinox-native==<version>`). Keep setuptools for `equinox-api`; no build
  backend migration needed in 1.x. (Decision D6 locks this; alternative is a
  maturin mixed project.)
- CI matrix: build wheels for Linux x86_64/aarch64, macOS x86_64/arm64,
  Windows x86_64; run `cargo fmt --check`, `cargo clippy -D warnings`,
  `cargo test`, `cargo audit` (or `cargo deny` with license allowlist),
  parity tests in native mode. Commit `Cargo.lock`; all Rust crates MIT/
  Apache-2.0-compatible.
- Python-facing import rule: Rust crates never import Python. The PyO3 layer
  accepts/returns plain primitives and dicts/lists; Rust functions convert at
  the edge; release the GIL for I/O and hashing. For model classes used by
  Python callers (`Request`, `Response`, dataclasses), keep Python dataclass
  shells through 1.x and move logic into Rust functions operating on dicts;
  native model types replace shells at 2.0.0.
- Runtime switches: `EQUINOX_NATIVE=0` forces the Python implementation for
  every slice while a fallback exists; `EQUINOX_NATIVE=1` (default from the
  slice's ship version) uses Rust; `EQUINOX_NATIVE=compare` runs both and
  raises/logs diffs for parity testing. Native import failure falls back to
  Python with a warning until 2.0.0.
- A slice's ship version means: Rust implementation **default-on** in wheels;
  Python fallback stays behind the switch for at least one following minor,
  then is deleted (or by 2.0.0 at the latest). After the ship version the Rust
  implementation is the source of truth for that component; Python fallback
  receives only minimal bug fixes.

### 5.3 Definition of an atomic component

A slice qualifies as atomic only when all of these hold in its ship version:

1. One documented public Python boundary (module/package public names, or a
   serialized file/DB format); callers need no change.
2. It is self-contained in one crate with its own unit tests; cross-slice
   dependencies are only earlier-shipped crates (or explicit boundary stubs).
3. Exceptions map to the existing `equinox.core.exceptions.*` classes exactly;
   serialized output matches Python byte-for-byte where formats are compared
   (JSON key order, escaping, line endings, floats).
4. It is independently toggleable via `EQUINOX_NATIVE`; disabling it restores
   the Python behavior without side effects.
5. Parity evidence: the existing Python test suite passes with the slice in
   native mode, plus a differential/golden corpus (`tests/parity/<slice>/`) and
   a benchmark result recorded in CI (no regression; target speedup noted).
6. Security-sensitive slices add known-answer tests (crypto, SSRF, audit) and
   a cross-implementation round-trip against legacy fixtures.
7. It can be removed from the Python codebase at its fallback-removal version
   without breaking any other slice.

### 5.4 Slice inventory and schedule

LOC counts are approximate source-line counts at v0.9.0. Every slice ships in
exactly one minor release; if a slice slips, it moves whole to the next minor,
never half-shipped.

| ID | Atomic component | Source paths | ~LOC | Ship version | Depends on | Parity / risk notes |
|---|---|---|---|---|---|---|
| R01 | JSON tools | `core/json_tools/` | 1,035 | 1.1.0 | core/exceptions only | Hypothesis corpus, JSON edge cases (dup keys, escapes, surrogate pairs); low risk |
| R02 | Formatting | `core/format/` | 496 | 1.1.0 | R01, R03 | JSON pretty-print byte parity; golden fixtures |
| R03 | Redaction + serialization | `security/redactor.py`, `security/serialization.py` | 221 | 1.1.0 | leaf | Secret-redaction tests must stay exhaustive; low risk |
| R04 | URLs | `core/urls/` | 398 | 1.2.0 | leaf | URL normalization parity; use `url` crate carefully |
| R05 | Validation | `core/validation/` | 1,065 | 1.2.0 | R04 | SSRF/DNS policy parity; keep `EQUINOX_SSRF_ALLOW_ON_DNS_FAILURE`; security review required |
| R06 | curl/dotenv/multipart IO | `core/io/` | 420 | 1.2.0 | R05 | Parser corpus from real cURL commands; fuzz malformed input |
| R07 | Interpolation | `core/interpolation.py` | 598 | 1.3.0 | R04/R05, provider callback | Variable precedence, recursion limits, secret refs; provider boundary |
| R08 | Assertions + captures | `core/assertions.py`, `core/captures.py` | 395 | 1.3.0 | leaf | Expression evaluator parity; fuzz operators |
| R09 | Code generation | `core/codegen/` | 576 | 1.3.0 | R01, R03 | Byte-exact codegen for 7 targets; golden fixtures |
| R10 | Crypto/envelope/key management | `security/` minus R03, `core/auth_cipher.py`, `storage/auth_cipher_storage.py` | ~1,670 | 1.4.0 | leaf | Fernet compatibility, KDF v1/v2, key/salt file formats, permissions; highest crypto risk; KAT + legacy decrypt |
| R11 | Audit engine | `core/audit/` | 542 | 1.4.0 | R10 | Signed log format + rotation header; parity with 0.9.1 output |
| R12 | Request/Response model logic | `core/request/` | 715 | 1.5.0 | R04/R05, R03 | Dict/serialization parity; Python dataclass shells kept in 1.x |
| R13 | Database + migrations | `storage/database.py`, `storage/migrations.py`, `storage/utils.py` | ~1,550 | 1.5.0 | R10 | SQLite WAL, locking, migration v1-v26 parity against fixture DBs; rusqlite |
| R14 | Storage managers + history | `storage/collections/`, `storage/history/`, `environments.py`, `global_variables.py`, `variable_groups.py`, `cookies.py`, `oauth_clients.py`, `saved_credentials.py`, `response_intelligence.py`, `secret_manager_configs.py`, `secret_integration.py` | ~5,420 | 1.6.0 | R13, R10 | Per-manager parity; DB opened by both impls; concurrency tests |
| R15 | HTTP primitives | `core/http/` | 394 | 1.7.0 | leaf | Proxy/rate-limiter/cookie protocol parity |
| R16 | Interceptors | `core/interceptors/` | 438 | 1.7.0 | R02/R03 | Logging redaction + chain order |
| R17 | HTTP client/dispatcher | `core/client/` | 2,182 | 1.7.0 | R04/R05/R10/R15/R16 | reqwest-based engine; retry/rate limit/redirect/SSRF hook/cookies; new HTTP/2, streaming, SOCKS5, mTLS; high risk |
| R18 | Auth + OAuth2 | `auth/` | 2,667 | 1.8.0 | R17, R12, R14 | SigV4 pure; OAuth2 refresh/PKCE/device parity; token encryption via R10 |
| R19 | Application layer | `application/` | 1,939 | 1.8.0 | R12, R13, R14, R18 | Facades become Rust-backed; no API change |
| R20 | Importers | `importers/` | 1,849 | 1.9.0 | R12, R14, R05 | OpenAPI/Postman/HAR/Insomnia corpora; byte-level export parity; new Bruno/Thunder parsers |
| R21 | Exporters | `exporters/` | 918 | 1.9.0 | R20, R12, R14 | Golden output files; round-trip import->export tests |
| R22 | Response intelligence + recommender | `core/response_intelligence/`, `intelligence/` | ~3,575 | 1.9.0 | R12, R13 | Analyzer determinism; schema inference parity; property tests |
| R23 | Secret managers | `core/secret_managers/` | 1,427 | 1.9.0 | R17, R05 | HTTP-backed providers; fixture servers/mocks; profile parsing |
| R24 | Scripts sandbox/validation | `core/scripts/` | 719 | 1.10.0 | leaf | AST validator/sandbox model; runtime decision D3; parallel subprocess parity |
| R25 | Plugin manager/policy | `plugins/` | 1,289 | 1.10.0 | R11, R12 | Manifest v1 + network policy parity; runtime decision D4 |
| R26 | CLI | `cli/` | 72 (new Rust code ~1k) | 1.10.0 | R19/R24 | `clap` binary; command parity + completions; preview only |
| R27 | Glue modules | `core/util/`, `core/config/`, `core/history_config.py`, `core/log_setup.py`, `core/perf/`, `versioning.py`, `core/exceptions.py` | ~900 | 1.10.0 | leaf | Env flag parsing, logging format parity; class-only exceptions move to 2.0.0 |

Non-slice (2.0.0 only): `gui/` (29,567 lines), plus Python-facing class shells
(`Request`, `Response`, exceptions) that are deliberately replaced by native
Rust types at the major boundary.

### 5.5 Version-by-version 1.x detail

#### v1.1.0 - Native primitives I

Slices: R01, R02, R03.
New engineering: `rust/` workspace, `equinox-native` wheel and CI matrix,
`EQUINOX_NATIVE` switch and compare mode, parity harness skeleton, benchmark
baseline recording, `tests/parity/json_tools/`, `tests/parity/format/`.
Features: native JSON engine behind the existing `core/json_tools` and
`core/format` APIs (JSON tree/highlight/formatting get faster; no API change).
Fallback: Python remains behind `EQUINOX_NATIVE=0`; removal target 1.2.0 for
R01-R03 if clean.

Exit gate: wheel builds on all matrix platforms; tests pass in Python and
native modes; `compare` produces zero diffs on fixtures; no perf regression.

#### v1.2.0 - Native primitives II

Slices: R04, R05, R06.
Features (Python, independent of slices):
- Headless CLI toolkit: `equinox run <collection>` (collection runner MVP,
  environment selection, exit codes for CI), `equinox import <file>` and
  `equinox export <collection>`; JUnit XML report option.
- Response JSON tree context menu: right-click a node to copy its value,
  its key, or its JSON path (`$.data.items[0].name`, JSONPath-style; issue
  #113).
- URL/cURL parity fixes surfaced by the new native parsers.

Exit gate: SSRF/validation security tests pass in both modes; fuzz corpus
clean; CLI tests and docs updated; R01-R03 fallback removed if 1.1.0 clean.

#### v1.3.0 - Native text, codegen, and workflows

Slices: R07, R08, R09.
Features:
- Request chaining / workflows v1: define an ordered request chain, extract
  values into variables, run from GUI and `equinox run`. Schema **v26**
  (`storage/migrations.py`, plus `tests/storage/test_migrations.py` coverage).
  Note the migration is additive and tested before it ships.
- Extended assertion operators and capture post-processors (built on R08).

Exit gate: workflow migration test, workflow integration tests, interpolation
and codegen parity fixtures byte-identical.

#### v1.4.0 - Native security

Slices: R10, R11.
Features:
- OAuth2 PKCE + device authorization grant (auth code remains supported).
- OS keyring becomes default key-storage path where available
  (`EQUINOX_USE_OS_KEYRING` default on; opt-out preserved); encrypted key
  backup/restore CLI.
- Native crypto must read/write the same `enc:`/`enc:v2:` envelopes, key files,
  salt files and audit log as the Python implementation; KDF v2 from 0.9.3 is
  the canonical write path.

Exit gate: legacy ciphertext fixture decrypts via Rust; new Rust ciphertext
decrypts via Python during transition; audit chain parity; crypto KATs;
security review sign-off; zeroization tests.

#### v1.5.0 - Native storage I

Slices: R12, R13.
Features:
- `equinox db backup <path>` and `equinox db check` (integrity/WAL diagnostics
  built on the migration runner knowledge) - CLI additions only.
- No schema changes beyond v26.

Exit gate: migration parity v1-v26 against fixture databases; WAL/concurrent
access tests; migration idempotency tests; both implementations open the same
DB file and produce identical rows.

#### v1.6.0 - Native storage II

Slices: R14.
Features:
- Configurable history retention (current fixed limit becomes a setting,
  migration-free if stored in config; otherwise schema **v27**).
- Saved WebSocket sessions/message templates stored locally (schema **v27**
  if not already used; keep 26/27 numbering sequential, one feature per
  migration).
- Cookie scoping residual from 0.9.3 is native parity-tested.

Exit gate: per-manager parity suites; history search golden results; cookie
domain/path/secure/expiry tests; concurrency tests.

#### v1.7.0 - Native transport

Slices: R15, R16, R17.
Features:
- HTTP/2, streaming responses/SSE, SOCKS5 proxy, mTLS/client certificates.
- GraphQL request mode (request body/headers helpers; import path unchanged).
- Transport features behind the same `HTTPClient` API; Python httpx fallback
  until its removal.

Exit gate: transport parity against a local test server matrix; retry/rate
limit/redirect/cookie tests; SSRF redirect-hook tests (htpx hook semantic
preserved); benchmark shows no regression vs httpx path.

#### v1.8.0 - Native auth, application, and automation

Slices: R18, R19.
Features:
- Environment matrix + parallel execution for `equinox run`, HTML/JUnit
  reports (runner v2).
- OAuth2 behavior parity for PKCE/device/refresh under the native auth slice.
- GUI toolkit spike and evaluation (iced vs Slint vs egui; accessibility,
  packaging, input/IME, tables, theming) - decision due 1.10.0.

Exit gate: OAuth2 mock-server parity; token encryption/refresh tests; all
application facade tests in native mode; runner reports stable.

#### v1.9.0 - Native interop, intelligence, secrets

Slices: R20, R21, R22, R23.
Features:
- Importers: OpenAPI 3.1, Bruno, Thunder Client; Postman v2.1 export parity.
- Secret managers: 1Password Connect provider alongside existing
  Vault/AWS Secrets/Bitwarden/env/profiles.
- Response intelligence parity (schema inference, consistency, analyzers);
  recommender native.

Exit gate: importer/exporter golden corpora; round-trip tests; analyzer
determinism; provider mock suites.

#### v1.10.0 - Bridge to 2.0

Slices: R24, R25, R26, R27.
Features:
- Plugin manifest v2: signed plugins, checksum enforcement parity, host
  network allowlist (Item 4) enforced in Rust; plugin API v1 remains readable.
- `equinox` Rust CLI preview binary (all existing commands + new ones),
  shippable alongside Python CLI.
- Python feature freeze: all new features must target the Rust implementation
  from this release on; Python fallback is bugfix-only.
- Decisions D2-D5 are locked before cutting `2.0.0-rc.1`.
- All non-GUI components must be native default with zero parity diffs; Python
  fallbacks remain only as emergency rollback until 2.0.0.

Exit gate: full test suite green in native mode; parity compare passed on all
slices; CLI preview command parity; 2.0 plan decisions recorded.

---

## 6. v2.0.0 - complete Rust rewrite

### 6.1 Definition of done

v2.0.0 is a native Rust application. On a machine with no Python runtime:

1. GUI starts, opens an existing v1.x SQLite database, runs all migrations,
   decrypts `enc:` and `enc:v2:` values, verifies audit logs.
2. All features listed in Section 7 exist natively (GUI parity with 1.10.0).
3. No Python interpreter, PyQt, or Python package is required at runtime.
4. The `equinox` command is the native Rust CLI; `equinox-api` Python package
   is retired or reduced to a frozen compatibility shim per D5.
5. Release artifacts: signed installers/archives for Linux/macOS/Windows and
   a standalone binary; changelog and migration guide.
6. Data compatibility proven by an upgrade test from a v1.0 and v1.10 database
   fixture.

### 6.2 Target Rust workspace

Workspace crates (names indicative; slice crates merge into domain crates at
2.0):

```
equinox-model          # Request/Response, collections, environments, serde types
equinox-storage        # rusqlite, migrations, managers, history
equinox-crypto         # Fernet-compatible envelope, KDF v1/v2, key files, audit signing
equinox-http           # reqwest transport, retries, rate limiting, proxies, cookies, SSRF hook
equinox-auth           # Basic/Bearer/API key/SigV4/OAuth2
equinox-interp         # interpolation, assertions, captures, workflows
equinox-import-export  # OpenAPI/Postman/HAR/Insomnia/curl; codegen
equinox-intel          # response intelligence, recommender
equinox-scripts        # script sandbox + runtime (D3)
equinox-plugins        # manifest v2, policy, runtime (D4)
equinox-cli            # clap, commands, completions
equinox-gui            # desktop UI (D2)
```

### 6.3 GUI rewrite

- One atomic component; no PyQt/Python in 2.0.0. Begins as a spike in 1.8.0,
  becomes implementation work in 1.10.0 cycle, ships only in 2.0.0 (preview
  binary may ship with 1.10.0 for feedback).
- Toolkit decision D2 criteria: pure Rust, retained-mode UI for forms/tables,
  accessibility (screen reader/keyboard), native look per platform, IME/clipboard,
  theming, Linux/macOS/Windows packaging, bundle size/startup.
- Must cover every shipped GUI feature: request builder, response viewer +
  search, JSON tree, intelligence panel, collection panel, history panel,
  variables panel, logs, cookies, WebSocket, command palette, all dialogs,
  environment selection, themes, usage-ranked menus.
- New in 2.0 GUI: accessibility baseline, localization-ready strings (i18n),
  and final Rust-native async model (no cross-thread Qt constraints).

### 6.4 Runtime decisions to lock (Section 9 has owners/deadlines)

- D2 GUI toolkit: iced (proposed), Slint, egui - lock by 1.10.0.
- D3 Script runtime: pre/post scripts are sandboxed Python at 1.x. Options:
  embedded Python (compatibility, heavier), JavaScript engine
  (`boa_engine`/`rquickjs`, Postman-familiar), Rhai (Rust-native). Lock by
  1.10.0. Whatever is chosen includes a migration guide and a converter or
  explicit deprecation notice in 2.0 release notes.
- D4 Plugin runtime: manifest v2 signed plugins in 1.10.0; 2.0 runtime options:
  WASM (wasmtime) with a capability model (proposed), native Rust dynamic
  libraries (trusted local), or embedded Python bridge (compat but violates
  "no Python runtime" unless feature-gated). Lock by 1.10.0.
- D5 Python API retirement: freeze `equinox-api` 1.x at 1.10 support; publish
  a final 1.x bridge; 2.0 stops requiring Python. Decide whether a Python
  binding to Rust remains as an optional package or is retired.

### 6.5 Data compatibility contracts (cannot break at 2.0.0)

Documented in `docs/formats.md` at 0.9.4, and enforced by fixtures:

- SQLite DB file: open v25/v26/v27 schema, apply forward migrations, never
  require downgrade; WAL mode preserved; existing data intact.
- Encryption envelope: `enc:` (v1, PBKDF2 100k) and `enc:v2:` (KDF locked in
  D1); key file/salt file locations and 0o600/0o700 permissions; audit key.
- Audit log: signed record shape, `prev_sig` chain, rotation `chain_start`.
- Export/import formats: Postman collection JSON, HAR, Insomnia, OpenAPI,
  curl; field parity with 1.x output.
- Plugin manifest v1 parse compatibility (v2 adds signing/policy), plus a
  documented migration path to the 2.0 runtime.
- CLI semantics and exit codes documented in 1.0; preserved by Rust CLI.

### 6.6 Distribution and release engineering

- Standalone binaries: Windows `.exe`/MSI (signed), macOS `.app`/`.dmg`
  (notarized), Linux AppImage/deb/rpm; optional tarball.
- CI: Rust workspace test matrix, packaging smoke tests (launch offscreen,
  open fixture DB, run CLI), SBOM generation, license audit, reproducible
  build targets.
- Remove Python runtime/toolchain from shipped artifacts at 2.0.0; Python
  gates remain only in the 1.x maintenance line.

### 6.7 2.0.0 exit checklist

- [ ] All R01-R27 slices at native-default, Python fallbacks deleted.
- [ ] Native GUI covers every 1.x feature; accessibility baseline checked.
- [ ] 2.0 app opens v1.x DBs (fixtures v25/v26/v27), decrypts v1+v2 blobs,
  verifies audit log; upgrade test passes on Linux/macOS/Windows.
- [ ] D2-D5 decisions implemented and documented; plugin/script migration
  guides published.
- [ ] Standalone binary/installers signed and smoke-tested; release gate green.
- [ ] Changelog `CHANGELOG_v2.0.0.md`, upgrade guide, docs consistent with
  native commands.

---

## 7. Feature release map (all features, every version)

Status legend: "shipped 0.9.0" = available in the baseline; "new" = not in
0.9.0; "freeze 1.0.0" = contract locked at 1.0.0; Rust column is the native
slice or GUI (2.0.0).

### 7.1 Requests, collections, variables, and response

| Feature | 0.9.0 status | Ships / changes in | Rust implementation |
|---|---|---|---|
| Request builder (method, URL, headers, params, body, multipart) | shipped | freeze 1.0.0; native 1.5.0/1.7.0 | R12/R15/R17 |
| Collections, folders, saved requests CRUD | shipped | native 1.6.0 | R14 |
| Environments and active environment | shipped | native 1.6.0 | R14 |
| Collection variables, global variables, variable groups | shipped | native 1.6.0 | R14 |
| `{{VAR}}` interpolation and variable references | shipped | native 1.3.0 | R07 |
| Response viewer: JSON tree, syntax highlighting, search | shipped | native JSON 1.1.0; GUI 2.0.0 | R01; GUI |
| Response JSON tree context menu (copy value/key/JSON path) | new | 1.2.0 | GUI |
| Code generation: curl, Python, JS, Go, PHP, Ruby, HAR | shipped | native 1.3.0 | R09 |
| Assertions | shipped | extended operators 1.3.0; native 1.3.0 | R08 |
| Captures/extraction | shipped | capture post-processors 1.3.0; native 1.3.0 | R08 |
| Pre-request/post-response scripts (sandboxed) | shipped | validator/sandbox native 1.10.0; runtime 2.0.0 | R24 |
| Request chaining / workflows v1 | new | 1.3.0 (schema v26) | uses R07/R13/R14 |
| Collection runner CLI `equinox run` | new | MVP 1.2.0; matrix/parallel + reports 1.8.0 | R19/R26 |
| History capture, search, diff | shipped | native 1.6.0 | R14 |
| Configurable history retention/pruning | new | 1.6.0 | R14 |
| Persistent cookie jar (encrypted) | shipped; residual 0.9.3 | native 1.6.0 | R14 |
| WebSocket panel | shipped | saved sessions 1.6.0 (schema v27); native 2.0.0 | GUI |
| Response intelligence (schemas, consistency, analyzers) | shipped | native 1.9.0 | R22 |
| Recommender / UI usage analytics | shipped | native intelligence 1.9.0; GUI 2.0.0 | R22; GUI |

### 7.2 Auth, security, secrets, audit

| Feature | 0.9.0 status | Ships / changes in | Rust implementation |
|---|---|---|---|
| Basic, Bearer, API key, AWS SigV4 auth | shipped | native 1.8.0 | R18 |
| OAuth2 authorization code + auto-refresh | shipped | native 1.8.0 | R18 |
| OAuth2 PKCE + device authorization grant | new | 1.4.0 (Python), native parity 1.8.0 | R18 |
| Saved credentials manager | shipped | native 1.6.0 | R14 |
| Master-password encryption, key file, rotation | shipped | KDF v2 0.9.3; OS keyring default 1.4.0; native 1.4.0 | R10 |
| Audit logging, HMAC chain, `equinox audit verify` | logger shipped; signing broken (P1-1) | fixed 0.9.1; CLI 0.9.1; native 1.4.0 | R11 |
| Secret managers: Vault, AWS Secrets, Bitwarden, env, profiles | shipped | native 1.9.0 | R23 |
| 1Password Connect secret manager | new | 1.9.0 | R23 |
| Plugin manager: permissions, checksums, dependency graph | shipped (policy guards) | native 1.10.0 | R25 |
| Plugin host network allowlist (Item 4) | new | 0.9.3; native parity 1.10.0 | R25 |
| Plugin manifest v2: signing, checksum enforcement | new | 1.10.0 | R25 |
| WASM/secured plugin runtime | new | 2.0.0 (D4 decision) | R25 |
| Secret memory zeroing coverage | partial (Item 5) | completed 0.9.3 | R10/R18 |
| Local structured logging + redaction | shipped | redaction native 1.1.0; logging glue 1.10.0 | R03/R27 |

### 7.3 Transport and interchange

| Feature | 0.9.0 status | Ships / changes in | Rust implementation |
|---|---|---|---|
| HTTP client: retries, rate limit, proxies, redirects | shipped | native 1.7.0 | R15-R17 |
| HTTP/2 | new | 1.7.0 | R17 |
| Streaming responses / SSE | new | 1.7.0 | R17 |
| SOCKS5 proxy | new | 1.7.0 | R17 |
| mTLS / client certificates | new | 1.7.0 | R17 |
| GraphQL request mode | new | 1.7.0 | R12/R17 |
| Import: OpenAPI 3.x/Swagger 2, Postman, HAR, Insomnia | shipped | native 1.9.0 | R20 |
| Import: OpenAPI 3.1, Bruno, Thunder Client | new | 1.9.0 | R20 |
| Export: curl, HAR, Insomnia, OpenAPI, Postman | shipped | native 1.9.0 | R21 |
| gRPC | not planned in 1.x | 2.1+ backlog | post-2.0 |

### 7.4 Storage, platform, CLI, GUI

| Feature | 0.9.0 status | Ships / changes in | Rust implementation |
|---|---|---|---|
| SQLite schema + migrations (v25) | shipped | schema v26 1.3.0; v27 1.6.0; native 1.5.0 | R13 |
| CLI: `gui`, `rotate-secrets`, benchmark | shipped | native CLI preview 1.10.0; only CLI 2.0.0 | R26 |
| CLI: `audit verify` | new | 0.9.1 | R26 parity |
| CLI: `run`, `import`, `export` | new | 1.2.0 | R26 parity |
| CLI: `db backup`, `db check` | new | 1.5.0 | R26 parity |
| CLI: `plugin verify`, `plugin sign` | new | 1.10.0 | R26 parity |
| GUI: panels, dialogs, themes, command palette, usage ranking | shipped | maintained through 1.x; native 2.0.0 | GUI |
| CI gate: build on PRs, ci-pass needs all jobs, actionlint, workflow-gate checker | shipped 0.9.2 | maintained | - |
| CI Python 3.13 matrix leg | shipped with `continue-on-error` (#112 GC segfault) | exception removed when #112 resolves (target 0.9.3) | - |
| GUI accessibility + i18n | new | 2.0.0 | GUI |
| Python API stability contract | n/a | frozen 1.0.0; frozen 1.x | replaced at 2.0.0 (D5) |
| Native wheel `equinox-native` | new | 1.1.0 | R01+ |
| Standalone signed installers/binaries | new | 2.0.0 | all |

---

## 8. What must not change (compatibility spine)

1. **Database schema history**: every migration remains additive and
   tested; v25 from 0.9.0, v26/v27 as scheduled. A 2.0 user DB opened from
   1.x must upgrade forward only.
2. **Encryption formats**: `enc:` legacy (v1 KDF), `enc:v2:` (0.9.3+), key
   file, salt file, audit key paths (`~/.equinox/.key`, `.salt`, `.audit_key`
   or `crypto.default_key_path()`), file permissions 0o700/0o600.
3. **Audit log**: signed record wrapper, chain linkage, rotation header.
4. **Export/import file formats** for Postman/HAR/Insomnia/OpenAPI/curl.
5. **Plugin manifest v1** remains parseable; v2 is additive.
6. **CLI command names/options and exit codes** documented in 1.0.
7. **Local-first behavior**: no telemetry; env flag names
   (`EQUINOX_USE_OS_KEYRING`, `EQUINOX_HISTORY_CAPTURE_BODIES`,
   `EQUINOX_TRACK_UI_USAGE`, SSRF/plugin flags) remain accepted in 2.0 with
   documented native equivalents.

---

## 9. Open decisions

| ID | Decision | Options | Due | Proposed default |
|---|---|---|---|---|
| D1 | KDF v2 algorithm | PBKDF2-HMAC-SHA256 600k (stdlib-compatible, simple versioned envelope) vs Argon2id (stronger, new dep) | 0.9.3 | PBKDF2 v2 with `enc:v2:` marker; revisit Argon2id in 2.0 |
| D2 | GUI toolkit | iced / Slint / egui | 1.10.0 (spike 1.8.0) | iced, subject to spike results |
| D3 | Script runtime in 2.0 | embedded Python / JavaScript engine / Rhai | 1.10.0 | JavaScript-compatible engine (Postman-style) with migration guide |
| D4 | Plugin runtime in 2.0 | WASM/wasmtime / native dylibs / embedded Python bridge | 1.10.0 | WASM capability sandbox; manifest v2 signed |
| D5 | Python API after 2.0 | retire `equinox-api` at 2.0 / keep optional PyO3 binding | 1.10.0 | Freeze 1.x Python package; no runtime dependency in 2.0; optional binding only if demand |
| D6 | Native packaging in 1.x | companion `equinox-native` wheel (abi3-py310) vs maturin mixed project | 1.0.0 | companion wheel, keep setuptools for `equinox-api` |
| D7 | Python fallback lifetime | per-slice delete after one minor vs keep all until 2.0.0 | 1.1.0 | delete per slice after one clean minor; hard stop at 2.0.0 |
| D8 | gRPC and other new protocols | 1.x vs post-2.0 | 1.9.0 | post-2.0 backlog (2.1+) |

Any decision change is recorded as an amendment to this document and reflected
in the relevant minor's changelog.

---

## 10. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Cyclic import architecture makes slices tightly coupled | Slice cannot be cleanly isolated | Slice at public API boundary; contract tests; PyO3 edge takes/returns primitives; no Python imports inside Rust crates |
| Crypto parity bug (Fernet/KDF/envelope) | Users lose access to stored credentials | Legacy fixtures + known-answer tests + cross-impl round-trip; versioned envelope; never change KDF without marker; security review sign-off per R10 |
| SQLite behavioral differences (lock, WAL, busy timeout) | Corruption or lock errors under concurrency | Same SQL/transactions; migration parity against fixture DBs; concurrency tests; rusqlite busy handler verified |
| Python behavior drift (regex, float/JSON formatting, Unicode) | Silent output differences in codegen/import/export | Golden corpora + differential fuzzing (hypothesis) + compare mode in CI |
| GIL/threading errors with PyO3 and Qt | Deadlocks/crashes | Release GIL only for I/O and hashing; never call Qt from Rust threads; stress tests |
| Feature work outruns the port | Python and Rust diverge | After slice ship, Rust is canonical; Python fallback bugfix-only; feature freeze at 1.10.0 |
| Packaging matrix grows (5 platforms x abi3) | CI time, flaky wheels | abi3-py310 single wheel per OS/arch; cached cargo builds; sdist fallback policy |
| Rewrite slips into 2.0 | 2.0 denied | Slices are version-gated; slip moves whole slice to next minor; no partial slices |
| Plugin/script API break at 2.0 | Ecosystem disruption | Manifest v2 + migration guide at 1.10.0; deprecation warnings; D3/D4 decided with users' input by 1.10.0 |
| Security regressions during rewrite | Vulnerabilities | Existing security suites mandatory per slice; bandit/audit gates remain; cargo-deny + cargo-audit from 1.1.0; SSRF/crypto slices require explicit review |
| GUI rewrite scope (29.5k lines, 47%) | Largest single risk | Starts as spike 1.8.0; preview binary 1.10.0; only ships 2.0.0; parity checklist per panel; no GUI rewrite in slice budget |
| Python 3.13 + PyQt6 GC segfault in test runs (#112) | 3.13 CI leg cannot gate merges; wheels on 3.13 risk the same crash at runtime | `continue-on-error` exception, kept documented and enforced by `scripts/check_ci_workflow.py` (0.9.2); bisect to the leaked-QObject graph; track upstream (CPython gc + PyQt6 sip); revisit at 0.9.3 and before 1.0.0 tags |

---

## 11. Traceability and change control

- The review findings map to versions in Section 2.3; **P1 rows must show
  "released" before the `v1.0.0` tag**.
- Every feature row in Section 7 names its target version; a feature that
  slips moves in this document and its changelog, never by shipping partial
  behavior.
- The slice table in Section 5.4 is the single source of truth for what
  becomes Rust when. An audit at each minor release checks:
  - all slices named for that version are default-on native;
  - all slices from earlier versions are still parity-tested (or fallback
    removed as scheduled);
  - `EQUINOX_NATIVE=0` still reproduces Python behavior for unremoved slices.
- 0.9.4 updates `docs/formats.md`, `docs/security_policy.md` and
  `docs/security_hardening_plan.md`; 1.0.0 freezes the contracts; 1.10.0
  freezes feature work and cuts `2.0.0-rc.1`.
