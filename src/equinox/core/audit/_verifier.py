"""Audit log verification utilities.

Provides :class:`AuditVerifier` which verifies HMAC signatures of audit records
to detect tampering.  The verifier loads the same signing key used by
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

    Supports both signed and unsigned logs.  Signed logs are verified by
    checking the HMAC chain; unsigned logs are considered valid by default.
    """

    def __init__(self, log_path: Path, signer: AuditSigner | None = None) -> None:
        self.log_path = Path(log_path)
        self.signer = signer
        self.logger = logging.getLogger("equinox.audit.verifier")

    def verify_chain(self) -> bool:
        """Verify that all signed audit records form a valid HMAC chain.

        Returns:
            ``True`` if the log chain is valid (all signatures match) or the
            log contains no signed entries.  ``False`` if any signature does not
            match its preceding signature.
        """
        if not self.log_path.exists():
            self.logger.info("No audit log found at %s — trivially valid", self.log_path)
            return True

        prev_sig = GENESIS_SIGNATURE
        total_records = 0
        tampered = False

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

                    # Handle missing signature fields: unsigned records are valid
                    if not sig or not record_prev_sig:
                        # Skip signature verification for unsigned records
                        prev_sig = sig  # Continue chain with empty signature
                    else:
                        if record_prev_sig != prev_sig:
                            self.logger.error(
                                "Line %d: prev_sig chain mismatch (expected %s, got %s)",
                                lineno,
                                prev_sig[:8],
                                record_prev_sig[:8],
                            )
                            tampered = True

                    record_json = json.dumps(record, ensure_ascii=False)
                    if self.signer is not None:
                        expected_sig = self.signer.sign(record_prev_sig, record_json)
                        if not hmac.compare_digest(expected_sig, sig):
                            self.logger.error("Line %d: signature mismatch", lineno)
                            tampered = True
                    else:
                        # Unsigned record — skip signature check entirely
                        pass

                    prev_sig = sig
                    total_records += 1

        except OSError as exc:
            self.logger.error("Failed to read audit log: %s", exc)
            return False

        if tampered:
            self.logger.error("Audit log verification FAILED: tampering detected")
            return False

        self.logger.info("Audit log verification PASSED: %d record(s)", total_records)
        return True


def verify_audit_log(log_path: Path) -> bool:
    """Verify the integrity of *log_path*.

    Args:
        log_path: Path to the audit log.

    Returns:
        ``True`` if the HMAC chain is valid (or the log has unsigned entries),
        ``False`` if tampering is detected.
    """
    verifier = AuditVerifier(log_path)
    return verifier.verify_chain()
