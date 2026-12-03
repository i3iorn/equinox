# Security Hardening Plan: Items 4, 5, 6, 7

This plan addresses four defense-in-depth gaps identified in the security review. Each item is self-contained with clear scope, implementation steps, and verification criteria.

---

## Item 4: Plugin Host-Level Allowlist

### Gap
Plugins with `Permission.NETWORK_HTTP` / `NETWORK_HTTPS` can reach any host. A malicious or compromised plugin with network permission can exfiltrate data to arbitrary endpoints.

### Goal
Add a per-plugin host allowlist that restricts which hosts a plugin may contact via HTTP/HTTPS.

### Scope
- `src/equinox/plugins/security.py` — add `PluginNetworkPolicy` dataclass and `check_network_access(host, port, scheme)` method
- `src/equinox/plugins/manager.py` — load allowlist from manifest and plugin policy config; enforce before dispatching HTTP requests through the plugin proxy
- `src/equinox/plugins/base.py` — expose `network_policy` property on `PluginBase` so plugins can query their own policy
- `tests/plugins/test_security.py` — test allowlist enforcement (allowed host passes, denied host raises `SecurityError`, wildcard subdomain matching, empty allowlist = deny all)

### Design
1. Extend `PluginManifest` with `network_allowlist: set[str]` field (parsed from manifest `"network_allowlist"` key; entries are hostname patterns like `"api.example.com"` or `"*.example.com"`).
2. Add `PluginNetworkPolicy` dataclass in `security.py`:
   - `allowed_hosts: frozenset[str]` — normalized lowercase host patterns
   - `check(host: str, port: int, scheme: str) -> None` — raises `SecurityError` if host not matched
3. Wire into `PluginSandbox.check_network_access()` — called by the plugin HTTP proxy before any outbound request.
4. Default: empty allowlist + network permission granted → deny all (fail-closed). Operators must explicitly list hosts in manifest or `plugin_policy.json`.
5. Wildcard: `*.example.com` matches `api.example.com` and `sub.api.example.com` but not `example.com` itself.

### Verification
- `pytest tests/plugins/test_security.py` — all pass
- `ruff check src/ tests/` — clean
- `mypy src` — clean
- Manual: plugin with `NETWORK_HTTP` but no allowlist entry gets `SecurityError` on first request

---

## Item 5: Secret Memory Zeroing Coverage

### Gap
`_wipe_bytes` exists in `secure_storage.py` and is called for Fernet keys (lines 354, 391), but other secret buffers — master password strings in transit, OAuth2 access/refresh tokens after use, decrypted credential values in `_load()` / `retrieve()` — are not wiped. Python strings are immutable so true zeroing is impossible, but byte buffers and `bytearray` can be partially mitigated.

### Goal
Apply `_wipe_bytes` (or equivalent) consistently to all mutable secret buffers after use, and document the immutable-string limitation.

### Scope
- `src/equinox/security/secure_storage.py` — extract `_wipe_bytes` to a shared utility module (`security/_memory.py`), add `_wipe_bytearray()` for mutable buffers
- `src/equinox/security/auth_cipher.py` — wipe derived keys and decrypted token bytes after use
- `src/equinox/core/client/http_client.py` — wipe request body bytes after send if they contain credentials
- `src/equinox/auth/_oauth2/oauth2_auth.py` — wipe token byte buffers after refresh/storage
- `tests/security/test_memory_wipe.py` — test that `_wipe_bytes` / `_wipe_bytearray` zero the buffer and handle `None`, empty, and large inputs

### Design
1. Create `src/equinox/security/_memory.py`:
   - `wipe_bytes(b: bytes | None) -> None` — move existing `_wipe_bytes` here
   - `wipe_bytearray(ba: bytearray | None) -> None` — overwrite with zeros via slice assignment
2. Replace all `from ...secure_storage import _wipe_bytes` with `from ...security._memory import wipe_bytes`.
3. Audit every location where secrets exist as `bytes` or `bytearray`:
   - `_derive_scrypt` / `_derive_pbkdf2` return values → wipe after `Fernet(key)` construction
   - `cipher.decrypt()` return values → wipe after parsing
   - OAuth2 token storage values → wipe after encrypt+store
4. Document in `docs/security_policy.md`: Python `str` is immutable; secret strings cannot be reliably zeroed. Use `bytes`/`bytearray` for transient secret material and wipe promptly.

### Verification
- `pytest tests/security/test_memory_wipe.py tests/security/ -q` — all pass
- `mypy src` — clean
- `ruff check src/ tests/` — clean

---

## Item 6: Cookie Domain/Path Scoping Enforcement

### Gap
`InMemoryCookieManager` stores `name -> value` without domain or path. `to_httpx_cookie_records()` returns records with empty `domain` and hardcoded `path="/"`, so cookies from one origin can be sent to another. The protocol docstring says implementations "should expose" scoped records but enforcement is absent.

### Goal
Enforce RFC 6265 domain/path matching so cookies are only sent to the origin that set them (or a domain ancestor).

### Scope
- `src/equinox/core/http/cookies.py` — rewrite `InMemoryCookieManager` to store `CookieRecord(name, value, domain, path, secure, expires)` and filter on send
- `src/equinox/core/client/http_client.py` — use `to_httpx_cookie_records()` filtered by request URL before building the httpx cookie jar
- `tests/core/test_cookies.py` — test domain match, subdomain match, path match, secure flag, expired cookie rejection

### Design
1. Define `CookieRecord` dataclass: `name, value, domain, path, secure: bool, expires: float | None`.
2. `InMemoryCookieManager._cookies: list[CookieRecord]` instead of `dict[str, str]`.
3. `update_from_response()`: parse `Set-Cookie` attributes (`Domain`, `Path`, `Secure`, `Max-Age`/`Expires`), default domain to request host, default path to request path directory.
4. `to_httpx_cookies()`: filter cookies where `domain_match(record.domain, request_host)` and `path_match(record.path, request_path)` — but since `to_httpx_cookies()` has no URL parameter, add `cookies_for_url(url: str) -> dict[str, str]` and have `HTTPClient` call it per-request.
5. `domain_match`: exact match or `record.domain` is a suffix of `request_host` with leading dot (e.g. `.example.com` matches `api.example.com`).
6. `path_match`: `record.path` is a prefix of `request_path` (RFC 6265 §5.1.4).

### Verification
- `pytest tests/core/test_cookies.py -q` — all pass
- `pytest tests/core/test_urls_coverage.py -q` — existing tests still pass
- `mypy src` — clean

---

## Item 7: Audit Log Tamper Resistance

### Gap
`AuditLogger` opens the log file with `logging.FileHandler` (default mode `"a"` is actually append, but rotation uses `open(self.log_path, "w")` which truncates). There is no integrity protection — an attacker with local file access can rewrite or truncate the audit log to hide activity.

### Goal
Make the audit log append-only with optional HMAC chain signing so tampering is detectable.

### Scope
- `src/equinox/core/audit/_logger.py` — add `AuditSigner` class, sign each record with HMAC-SHA256 chained to previous record's signature
- `src/equinox/core/audit/_signer.py` — new module with `AuditSigner` (key derivation from master key, `sign(prev_sig, record_json) -> str`, `verify_chain(records) -> bool`)
- `src/equinox/core/audit/_verifier.py` — new module with `verify_audit_log(path, key) -> AuditVerificationResult`
- `tests/core/test_audit_signer.py` — test sign/verify round-trip, tamper detection, chain continuity
- `docs/security_policy.md` — document audit log format and verification procedure

### Design
1. `AuditSigner`:
   - Constructor takes `key: bytes` (derived from master key via HKDF-SHA256 with info `"equinox-audit-signing"`).
   - `sign(prev_signature: str, record_json: str) -> str`: returns `hex(HMAC-SHA256(key, prev_signature + record_json))`.
   - Genesis signature: `"0" * 64` (64 hex zeros).
2. Each audit log line becomes: `{"record": {...}, "sig": "abc123...", "prev_sig": "def456..."}`.
3. `AuditLogger.log_event()`: compute signature, write signed line.
4. `verify_audit_log(path, key)`: read lines, recompute chain, return `AuditVerificationResult(valid: bool, broken_at_line: int | None, total_records: int)`.
5. Rotation: rotated files keep their chain; the new file starts with genesis sig but records the last sig of the previous file in a `"chain_start"` header line.
6. Key management: audit signing key stored alongside master key (`.equinox/.audit_key`), encrypted with master key. If key is unavailable, audit logging continues unsigned with a warning (fail-open for availability, but verification will report unsigned).

### Verification
- `pytest tests/core/test_audit_signer.py -q` — all pass
- `pytest tests/core/test_audit/ -q` — existing audit tests pass
- `mypy src` — clean
- Manual: tamper with a log line, run verifier, confirm `valid=False` with correct `broken_at_line`

---

## Execution Order

1. **Item 5** (memory zeroing) — smallest, no API changes, unblocks cleaner secret handling for items 4/7.
2. **Item 6** (cookie scoping) — self-contained, improves HTTP client correctness.
3. **Item 7** (audit signing) — depends on stable audit logger; do after 5.
4. **Item 4** (plugin host allowlist) — most complex (manifest format + proxy wiring); do last.

## Cross-Cutting Verification

After all four items:
- `pre-commit run --all-files`
- `pytest --no-cov` (full suite)
- `pytest --cov=equinox --cov-report=html` (coverage ≥74%)
- `python scripts/check_dependency_vulnerabilities.py`
- `mypy src`
- `ruff check src/ tests/ && ruff format --check src/ tests/`
- `bandit -r src/equinox -lll -iii`

## Risk Assessment

| Item | Risk | Mitigation |
|------|------|------------|
| 4 | Plugin manifest format change breaks existing plugins | Bump manifest version, default empty allowlist = deny with clear error message |
| 5 | Wiping bytes that Python still references could cause crashes | `_wipe_bytes` catches all exceptions; only wipe after last use |
| 6 | Stricter cookie scoping breaks legitimate cross-origin flows | RFC 6265 compliance; test with real-world Set-Cookie headers |
| 7 | HMAC key loss makes audit log unverifiable | Key stored encrypted with master key; unsigned fallback with warning |
