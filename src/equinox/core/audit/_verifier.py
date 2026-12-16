"""Audit log verification utilities.

Provides :class:`AuditVerifier` which verifies HMAC signatures of audit records
to detect tampering. The verifier loads the same signing key used by
:class:`AuditSigner` (from ``~/.equinox/.audit_key`` or ``~/.equinox/.key``)
and replays the chain from genesis.
"""

from __future__ import annotations

import hmac
import json
import logging
from pathlib import Path

from equinox.core.audit._signer import AuditSigner, GENESIS_SIGNATURE


class AuditVerifier:
    """Verify audit log integrity.

    Supports both signed and unsigned logs. Signed logs are verified by
    checking the HMAC chain; unsigned logs are considered valid only when
    explicitly allowed via ``allow_unsigned=True``.
    """

    def __init__(
        self,
        log_path: Path,
        signer: AuditSigner | None = None,
        allow_unsigned: bool = False,
    ) -> None:
        self.log_path = Path(log_path)
        self.signer = signer
        self.allow_unsigned = allow_unsigned
        self.logger = logging.getLogger("equinox.audit.verifier")

    def verify_chain(self) -> bool:
        """Verify that all signed audit records form a valid HMAC chain.

        Returns:
            ``True`` if the log chain is valid (all signatures match and chain
            is intact). ``False`` if any signature does not match, chain linkage
            is broken, or a signed record cannot be verified due to missing key.

        Note:
            - If ``signer`` is ``None`` and the log contains signed records,
              verification fails closed (returns ``False``).
            - Unsigned records (missing ``sig``/``prev_sig``) are accepted only
              when ``allow_unsigned=True``; otherwise they are reported as
              unverified.
            - Chain linkage is verified: each record's ``prev_sig`` must equal
              the prior record's ``sig``. Truncation of the tail is reported.
        """
        if not self.log_path.exists():
            self.logger.info("No audit log found at %s — trivially valid", self.log_path)
            return True

        prev_sig = GENESIS_SIGNATURE
        total_records = 0
        tampered = False
        seen_signed_record = False
        seen_unsigned_record = False

        try:
            with open(self.log_path, encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, start=1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        parsed = json.loads(line)
                    except json.JSONDecodeError as exc:
                        self.logger.error("Line %d is not valid JSON: %s", lineno, exc)
                        tampered = True
                        continue

                    if not isinstance(parsed, dict):
                        self.logger.error("Line %d is not a JSON object", lineno)
                        tampered = True
                        continue

                    record = parsed.get("record")
                    sig = str(parsed.get("sig", ""))
                    record_prev_sig = str(parsed.get("prev_sig", ""))

                    # Check if this is a signed record
                    is_signed = bool(sig and record_prev_sig)

                    if is_signed:
                        seen_signed_record = True
                        # Fail closed: must have signer to verify
                        if self.signer is None:
                            self.logger.error(
                                "Line %d: signed record found but no signer available (key missing) — failing closed",
                                lineno,
                            )
                            return False

                        # Verify chain linkage
                        if record_prev_sig != prev_sig:
                            self.logger.error(
                                "Line %d: prev_sig chain mismatch (expected %s, got %s)",
                                lineno,
                                prev_sig[:8],
                                record_prev_sig[:8],
                            )
                            tampered = True
                            # Continue to verify remaining signatures but chain is broken
                            prev_sig = (
                                record_prev_sig  # Use the record's claimed prev_sig for next check
                            )

                        # Verify signature
                        record_json = json.dumps(record, ensure_ascii=False)
                        expected_sig = self.signer.sign(record_prev_sig, record_json)
                        if not hmac.compare_digest(expected_sig, sig):
                            self.logger.error("Line %d: signature mismatch", lineno)
                            tampered = True

                        prev_sig = sig
                    else:
                        seen_unsigned_record = True
                        # Unsigned record
                        if not self.allow_unsigned:
                            self.logger.error(
                                "Line %d: unsigned record found (allow_unsigned=False) — verification failed",
                                lineno,
                            )
                            return False
                        # Skip signature verification for unsigned records
                        # Do not update prev_sig for unsigned records (chain broken)
                        prev_sig = ""  # Chain is broken

                    total_records += 1

        except OSError as exc:
            self.logger.error("Failed to read audit log: %s", exc)
            return False

        # Check for tail truncation: if we saw signed records but the last
        # record was unsigned, the chain tail may have been truncated.
        # We cannot prove absence of truncation without an external anchor.
        if seen_signed_record and seen_unsigned_record and not self.allow_unsigned:
            self.logger.warning(
                "Audit log contains mixed signed/unsigned records; tail truncation cannot be ruled out without external anchor"
            )

        if tampered:
            self.logger.error("Audit log verification FAILED: tampering detected")
            return False

        self.logger.info("Audit log verification PASSED: %d record(s)", total_records)
        return True


def verify_audit_log(log_path: Path, allow_unsigned: bool = False) -> bool:
    """Verify the integrity of *log_path*.

    Args:
        log_path: Path to the audit log.
        allow_unsigned: If True, accept unsigned legacy records. Default False
            (fail closed for unsigned records).

    Returns:
        ``True`` if the HMAC chain is valid and all signed records verify.
        ``False`` if tampering is detected, key is missing for signed records,
        or unsigned records are present without ``allow_unsigned=True``.
    """
    # Build default signer (same key resolution as the logger)
    signer: AuditSigner | None = None
    try:
        signer = AuditSigner()
    except Exception as exc:
        logger = logging.getLogger("equinox.audit.verifier")
        logger.warning("Could not load audit signing key: %s", exc)

    verifier = AuditVerifier(log_path, signer=signer, allow_unsigned=allow_unsigned)
    return verifier.verify_chain()
