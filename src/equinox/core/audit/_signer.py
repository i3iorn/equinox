"""HMAC-SHA256 audit log signing.

Provides :class:`AuditSigner` which signs each audit record with an HMAC key
derived from the master encryption key via Scrypt.  Each signature is chained:
``sign(prev_signature, record_json)`` returns the hex digest of
``HMAC_SHA256(key, prev_signature + record_json)``.  The first signature is a
genesis value of 64 zero bytes.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from pathlib import Path

from equinox.core.exceptions import SecurityError
from equinox.security import crypto

logger = logging.getLogger(__name__)

GENESIS_SIGNATURE = "0" * 64


class AuditSigner:
    """Sign audit records with HMAC-SHA256 and maintain a tamper-evident chain.

    Attributes:
        key: Derived signing key (32 bytes).
    """

    def __init__(self, key: bytes | None = None) -> None:
        if key is None:
            key = self._load_key()
        self._key = key

    @staticmethod
    def _load_key() -> bytes:
        """Load or create the audit signing key from disk."""
        local = Path.home() / ".equinox" / ".audit_key"
        key_path = local if local.exists() else crypto.default_key_path()

        try:
            raw = crypto.get_or_create_raw_key(key_path)

            if len(raw) < 32:
                raise SecurityError("Audit master key has insufficient entropy")

            return crypto.HKDF(
                algorithm=crypto.hashes.SHA256(),
                length=32,
                salt=None,
                info=b"equinox:audit-signing:v1",
            ).derive(raw)

        except Exception as exc:
            logger.exception("Audit signing key generation failed")
            raise SecurityError("Failed to load audit signing key") from exc

    def sign(self, prev_signature: str, record_json: str) -> str:
        """Return the next signature in the chain.

        Args:
            prev_signature: Signature of the previous event (genesis = 64 zeros).
            record_json: JSON string of the current audit record.

        Returns:
            Hex-encoded HMAC-SHA256 digest of ``prev_signature + record_json``.
        """
        raw_prev = bytes.fromhex(prev_signature)
        data = raw_prev + record_json.encode("utf-8")
        return hmac.new(self._key, data, hashlib.sha256).hexdigest()

    def verify(self, prev_signature: str, record_json: str, signature: str) -> bool:
        """Return True when *signature* is the correct HMAC for *record_json*."""
        expected = self.sign(prev_signature, record_json)
        return hmac.compare_digest(expected, signature)
