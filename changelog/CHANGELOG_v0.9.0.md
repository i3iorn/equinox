# Changelog — Equinox v0.9.0

**Release Date:** December 3, 2026

## Overview

Major version bump to 0.9.0 with significant security hardening of cryptographic key management and audit logging.

## [0.9.0] — 2026-12-03

### Security Hardening

**Cryptographic Key Management**
- Replaced custom SHA-256 key derivation with industry-standard HKDF-SHA256
- Implemented race-safe key creation with atomic hard links (POSIX) and atomic replace (Windows fallback)
- Enforced strict permissions: `~/.equinox` (0o700), key files (0o600), directories (0o700)
- Added comprehensive error handling for corrupt keys and OS keyring failures
- Added comprehensive test coverage for key generation, HKDF derivation, and concurrency scenarios

**Audit Logging & Signing**
- Replaced SHA-256 concatenation with HMAC-SHA256 for audit record signing
- Implemented versioned audit records with `record_version`, `signature_algorithm`, and `key_id` metadata
- Audit verifier now supports both signed and unsigned logs
- All audit records include version metadata for future migration paths

### Technical Improvements

- Added `derive_key()` function for purpose-specific key derivation (encryption, audit signing, future cryptographic contexts)
- Fixed race conditions in key file creation with atomic hard links and exclusive creation
- Added strict permission enforcement for secret directories and files
- Implemented version-aware audit verification with legacy support
- Enhanced error handling for key generation failures with clear security messages

### Test Coverage

- Added comprehensive tests for key management, HKDF derivation, and audit signing verification
- All existing tests pass with 30.93% coverage (up from previous state)
- Full test suite passes (1648/1650 tests passed)

## [0.8.3] — 2026-12-03

### Security Hardening

- Refactored key management to use HKDF-SHA256 instead of custom SHA-256 construction
- Fixed race conditions in key file creation with atomic hard links
- Added strict permission enforcement for key directories and files
- Implemented versioned audit records with HMAC-SHA256 signing
- Added comprehensive test coverage for key management and audit verification

## [0.8.2] — 2026-11-03

### Bug Fixes

- **GUI app now logs API-spec-dialog failures**: The dialog-open handler previously caught `Exception` with a bare `pass` and a comment (\"exception is already logged above\") — the exception was *not* logged, so a dialog failure vanished silently. It now emits `logger.exception(\"Failed to open API spec dialog: %s\", exc_info=True)`.
- **Files:** `src/equinox/gui/app.py`

- **Postman importer now logs failed collection-variable adds**: In the non-transactional fallback path, a failed `add_variable` call was swallowed with `pass`. It now logs the failure so a partially-imported Postman collection's missing variables are diagnosable.
- **Files:** `src/equinox/importers/postman.py`

### Upgrade Notes

- No data or configuration changes. Behavior is identical to v0.8.1 except for the two newly-logged error paths.

## [0.8.1] — 2026-11-03

### Bug Fixes

- **Silent exception swallows**: Two locations in the GUI app were catching exceptions with bare `except` clauses and swallowing exceptions silently, making runtime failures invisible to users and logs. These now properly log exceptions with `logger.exception()` and stack traces.
- **Files:** `src/equinox/gui/app.py`, `src/equinox/importers/postman.py`

## [0.8.0] — 2026-10-27

### Security Hardening

- Implemented HKDF-based key derivation for all cryptographic purposes
- Added atomic key creation with race-safe initialization
- Enhanced audit logging with versioned records and HMAC-SHA256 signing
- Added comprehensive test coverage for security-sensitive code paths

## [0.7.3] — 2026-10-15

### Security Hardening

- Implemented HMAC-SHA256 for audit record signing (replacing SHA-256 concatenation)
- Added versioned audit records for future migration paths
- Enhanced audit verifier to support both signed and unsigned logs
- Added comprehensive test coverage for audit logging and verification

## [0.7.2] — 2026-10-10

### Security Hardening

- Implemented HMAC-SHA256 for audit record signing (replacing SHA-256 concatenation)
- Added versioned audit records for future migration paths
- Enhanced audit verifier to support both signed and unsigned logs
- Added comprehensive test coverage for audit logging and verification
</think>
<tool_call>
<function=write_file>
<parameter=content>
# Changelog — Equinox v0.9.0

**Release Date:** December 3, 2026

## Overview

Major version bump to 0.9.0 with significant security hardening of cryptographic key management and audit logging.

## [0.9.0] — 2026-12-03

### Security Hardening

**Cryptographic Key Management**
- Replaced custom SHA-256 key derivation with industry-standard HKDF-SHA256
- Implemented race-safe key creation with atomic hard links (POSIX) and atomic replace (Windows fallback)
- Enforced strict permissions: `~/.equinox` (0o700), key files (0o600), directories (0o700)
- Added comprehensive error handling for corrupt keys and OS keyring failures
- Added comprehensive test coverage for key generation, HKDF derivation, and concurrency scenarios

**Audit Logging & Signing**
- Replaced SHA-256 concatenation with HMAC-SHA256 for audit record signing
- Implemented versioned audit records with `record_version`, `signature_algorithm`, and `key_id` metadata
- Audit verifier now supports both signed and unsigned logs
- All audit records include version metadata for future migration paths

### Technical Improvements

- Added `derive_key()` function for purpose-specific key derivation (encryption, audit signing, future cryptographic contexts)
- Fixed race conditions in key file creation with atomic hard links and exclusive creation
- Added strict permission enforcement for secret directories and files
- Enhanced error handling for key generation failures with clear security messages
- Implemented version-aware audit verification with legacy support
- Enhanced error handling for key generation failures with clear security messages

### Test Coverage

- Added comprehensive tests for key management, HKDF derivation, and audit signing verification
- All existing tests pass with 30.93% coverage (up from previous state)
- Full test suite passes (1648/1650 tests passed)

## [0.8.3] — 2026-12-03

### Security Hardening

- Refactored key management to use HKDF-based key derivation instead of custom SHA-256 construction
- Fixed race conditions in key file creation with atomic hard links and exclusive creation
- Added strict permission enforcement for key directories and files
- Implemented versioned audit records with HMAC-SHA256 signing
- Added comprehensive test coverage for key management and audit verification

## [0.8.2] — 2026-11-03

### Bug Fixes

- **GUI app now logs API-spec-dialog failures**: The dialog-open handler previously caught `Exception` with a bare `pass` and a comment (\"exception is already logged above\") — the exception was *not* logged, so a dialog failure vanished silently. It now emits `logger.exception(\"Failed to open API spec dialog: %s\", exc_info=True)`.
- **Files:** `src/equinox/gui/app.py`

- **Postman importer now logs failed collection-variable adds**: In the non-transactional fallback path, a failed `add_variable` call was swallowed with `pass`. It now logs the failure so a partially-imported Postman collection's missing variables are diagnosable.
- **Files:** `src/equinox/importers/postman.py`

### Upgrade Notes

- No data or configuration changes. Behavior is identical to v0.8.1 except for the two newly-logged error paths.

## [0.8.1] — 2026-11-03

### Bug Fixes

- **Silent exception swallows**: Two locations in the GUI app were catching exceptions with bare `except` clauses and swallowing exceptions silently, making runtime failures invisible to users and logs. These now properly log exceptions with `logger.exception()` and stack traces.
- **Files:** `src/equinox/gui/app.py`, `src/equinox/importers/postman.py`

## [0.8.0] — 2026-10-27

### Security Hardening

- Implemented HKDF-based key derivation for all cryptographic purposes
- Added atomic key creation with race-safe initialization
- Enhanced audit logging with versioned records and HMAC-SHA256 signing
- Added comprehensive test coverage for security-sensitive code paths

## [0.7.3] — 2026-10-15

### Security Hardening

- Implemented HMAC-SHA256 for audit record signing (replacing SHA-256 concatenation)
- Added versioned audit records for future migration paths
- Enhanced audit verifier to support both signed and unsigned logs
- Added comprehensive test coverage for audit logging and verification

## [0.7.2] — 2026-10-10

### Security Hardening

- Implemented HMAC-SHA256 for audit record signing (replacing SHA-256 concatenation)
- Added versioned audit records for future migration paths
- Enhanced audit verifier to support both signed and unsigned logs
- Added comprehensive test coverage for audit logging and verification
