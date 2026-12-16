"""Tests for audit signing/verification chain integrity (v0.9.1, P1-1).

Covers sign/verify round-trip, tampered record content, tampered prev_sig,
rotation continuity, legacy unsigned behavior, key-unavailable fail-closed,
and allow_unsigned mode.
"""

from __future__ import annotations

from pathlib import Path
import json
from unittest.mock import patch

from equinox.core.audit import AuditEventType, AuditLogger
from equinox.core.audit._signer import AuditSigner, GENESIS_SIGNATURE
from equinox.core.audit._verifier import AuditVerifier, verify_audit_log


# ── Helpers ──────────────────────────────────────────────────────────────


def _write_raw_line(path: Path, record: dict) -> None:
    """Append a JSON line to *path*."""
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _read_all_lines(path: Path) -> list[dict]:
    """Read all JSON lines from *path*."""
    lines = []
    if not path.exists():
        return lines
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                lines.append(json.loads(line))
    return lines


# ── AuditLogger signing ──────────────────────────────────────────────────


class TestAuditLoggerSigning:
    def test_first_event_has_genesis_prev_sig(self, tmp_path):
        log_path = Path(tmp_path) / "audit.log"
        logger = AuditLogger(log_path=log_path)
        logger.log_event(AuditEventType.CONFIG_CHANGED, message="first")
        events = _read_all_lines(log_path)
        assert len(events) == 1
        assert events[0]["prev_sig"] == GENESIS_SIGNATURE
        assert events[0]["sig"] != ""
        assert events[0]["record"]["signature_algorithm"] == "HMAC-SHA256"

    def test_subsequent_event_chains_from_previous(self, tmp_path):
        log_path = Path(tmp_path) / "audit.log"
        logger = AuditLogger(log_path=log_path)
        logger.log_event(AuditEventType.CONFIG_CHANGED, message="first")
        logger.log_event(AuditEventType.CONFIG_CHANGED, message="second")
        events = _read_all_lines(log_path)
        assert len(events) == 2
        assert events[1]["prev_sig"] == events[0]["sig"]

    def test_signer_unavailable_writes_unsigned(self, tmp_path):
        """When AuditSigner cannot load, records are written unsigned."""
        with patch("equinox.core.audit._logger.AuditSigner.__new__") as mock_new:
            mock_new.side_effect = RuntimeError("key unavailable")
            log_path = Path(tmp_path) / "audit.log"
            logger = AuditLogger(log_path=log_path)
            logger.log_event(AuditEventType.CONFIG_CHANGED, message="unsigned")
            events = _read_all_lines(log_path)
            assert events[0]["record"]["signature_algorithm"] == "NONE"
            assert events[0]["sig"] == ""
            assert events[0]["prev_sig"] == ""

    def test_reload_last_signature_on_restart(self, tmp_path):
        """New logger instance reloads last sig from existing log file."""
        log_path = Path(tmp_path) / "audit.log"
        logger1 = AuditLogger(log_path=log_path)
        logger1.log_event(AuditEventType.CONFIG_CHANGED, message="first")
        logger1.log_event(AuditEventType.CONFIG_CHANGED, message="second")
        last_sig = logger1._prev_sig

        # Create new logger instance on same file
        logger2 = AuditLogger(log_path=log_path)
        assert logger2._prev_sig == last_sig

        # New event chains from last sig
        logger2.log_event(AuditEventType.CONFIG_CHANGED, message="third")
        events = _read_all_lines(log_path)
        assert events[2]["prev_sig"] == last_sig


class TestAuditSignerUnit:
    def test_sign_round_trip(self):
        signer = AuditSigner.__new__(AuditSigner)
        signer._key = b"\x00" * 32
        sig = signer.sign(GENESIS_SIGNATURE, '{"test": true}')
        assert sig != GENESIS_SIGNATURE
        assert len(sig) == 64  # hex-encoded SHA-256
        assert len(sig) % 2 == 0

    def test_sign_chain_linkage(self):
        signer = AuditSigner.__new__(AuditSigner)
        signer._key = b"\x00" * 32
        s1 = signer.sign(GENESIS_SIGNATURE, '{"a": 1}')
        s2 = signer.sign(s1, '{"b": 2}')
        assert s1 != s2

    def test_verify_returns_true_for_valid(self):
        signer = AuditSigner.__new__(AuditSigner)
        signer._key = b"\x00" * 32
        sig = signer.sign(GENESIS_SIGNATURE, '{"test": true}')
        assert signer.verify(GENESIS_SIGNATURE, '{"test": true}', sig)

    def test_verify_returns_false_for_tampered_record(self):
        signer = AuditSigner.__new__(AuditSigner)
        signer._key = b"\x00" * 32
        sig = signer.sign(GENESIS_SIGNATURE, '{"test": true}')
        assert not signer.verify(GENESIS_SIGNATURE, '{"test": false}', sig)


# ── AuditVerifier ────────────────────────────────────────────────────────


class TestAuditVerifierSigned:
    def test_verify_valid_signed_log(self, tmp_path):
        signer = AuditSigner()
        log_path = Path(tmp_path) / "audit.log"

        record1 = {"test": 1}
        s1 = signer.sign(GENESIS_SIGNATURE, json.dumps(record1))
        _write_raw_line(log_path, {"record": record1, "sig": s1, "prev_sig": GENESIS_SIGNATURE})

        record2 = {"test": 2}
        s2 = signer.sign(s1, json.dumps(record2))
        _write_raw_line(log_path, {"record": record2, "sig": s2, "prev_sig": s1})

        verifier = AuditVerifier(log_path, signer=signer)
        assert verifier.verify_chain()

    def test_verify_tampered_record_returns_false(self, tmp_path):
        signer = AuditSigner()
        log_path = Path(tmp_path) / "audit.log"

        record1 = {"test": 1}
        s1 = signer.sign(GENESIS_SIGNATURE, json.dumps(record1))
        _write_raw_line(log_path, {"record": record1, "sig": s1, "prev_sig": GENESIS_SIGNATURE})

        # Tamper: change record content of the same line
        _write_raw_line(
            log_path, {"record": {"test": 999}, "sig": s1, "prev_sig": GENESIS_SIGNATURE}
        )

        verifier = AuditVerifier(log_path, signer=signer)
        assert not verifier.verify_chain()

    def test_verify_chain_mismatch_returns_false(self, tmp_path):
        signer = AuditSigner()
        log_path = Path(tmp_path) / "audit.log"

        record1 = {"test": 1}
        s1 = signer.sign(GENESIS_SIGNATURE, json.dumps(record1))
        _write_raw_line(log_path, {"record": record1, "sig": s1, "prev_sig": GENESIS_SIGNATURE})

        record2 = {"test": 2}
        s2 = signer.sign(s1, json.dumps(record2))
        # Write with wrong prev_sig
        _write_raw_line(log_path, {"record": record2, "sig": s2, "prev_sig": "0" * 64})

        verifier = AuditVerifier(log_path, signer=signer)
        assert not verifier.verify_chain()

    def test_verify_signed_log_without_signer_fails_closed(self, tmp_path):
        """Signed record present but no signer → fail closed."""
        log_path = Path(tmp_path) / "audit.log"
        _write_raw_line(
            log_path, {"record": {"test": 1}, "sig": "a" * 64, "prev_sig": GENESIS_SIGNATURE}
        )

        verifier = AuditVerifier(log_path, signer=None)
        assert not verifier.verify_chain()

    def test_verify_empty_log_returns_true(self, tmp_path):
        verifier = AuditVerifier(tmp_path / "nonexistent.log")
        assert verifier.verify_chain()


class TestAuditVerifierUnsigned:
    def test_unsigned_log_default_fails(self, tmp_path):
        log_path = Path(tmp_path) / "audit.log"
        _write_raw_line(log_path, {"record": {"test": 1}, "sig": "", "prev_sig": ""})
        verifier = AuditVerifier(log_path, signer=AuditSigner())
        assert not verifier.verify_chain()

    def test_unsigned_log_accepted_with_allow_unsigned(self, tmp_path):
        log_path = Path(tmp_path) / "audit.log"
        _write_raw_line(log_path, {"record": {"test": 1}, "sig": "", "prev_sig": ""})
        verifier = AuditVerifier(log_path, signer=AuditSigner(), allow_unsigned=True)
        assert verifier.verify_chain()


class TestVerifyAuditLogPublicAPI:
    def test_verify_audit_log_valid(self, tmp_path):
        signer = AuditSigner()
        log_path = Path(tmp_path) / "audit.log"
        record = {"test": 1}
        s1 = signer.sign(GENESIS_SIGNATURE, json.dumps(record))
        _write_raw_line(log_path, {"record": record, "sig": s1, "prev_sig": GENESIS_SIGNATURE})
        assert verify_audit_log(log_path) is True

    def test_verify_audit_log_tampered_returns_false(self, tmp_path):
        signer = AuditSigner()
        log_path = Path(tmp_path) / "audit.log"
        record = {"test": 1}
        s1 = signer.sign(GENESIS_SIGNATURE, json.dumps(record))
        _write_raw_line(log_path, {"record": record, "sig": s1, "prev_sig": GENESIS_SIGNATURE})

        # Tamper: change record content
        _write_raw_line(
            log_path, {"record": {"test": 999}, "sig": s1, "prev_sig": GENESIS_SIGNATURE}
        )

        assert verify_audit_log(log_path) is False

    def test_verify_audit_log_without_key_for_signed_record_fails_closed(self, tmp_path):
        log_path = Path(tmp_path) / "audit.log"
        _write_raw_line(
            log_path, {"record": {"test": 1}, "sig": "a" * 64, "prev_sig": GENESIS_SIGNATURE}
        )

        with patch("equinox.core.audit._verifier.AuditSigner") as mock:
            mock.side_effect = RuntimeError("key unavailable")
            assert verify_audit_log(log_path) is False

    def test_verify_audit_log_allow_unsigned(self, tmp_path):
        log_path = Path(tmp_path) / "audit.log"
        _write_raw_line(log_path, {"record": {"test": 1}, "sig": "", "prev_sig": ""})
        assert verify_audit_log(log_path, allow_unsigned=True) is True
        assert verify_audit_log(log_path, allow_unsigned=False) is False


# ── Rotation ─────────────────────────────────────────────────────────────


class TestRotationContinuity:
    def test_rotation_preserves_chain_start(self, tmp_path):
        """After rotation, new log starts with chain_start carrying last sig."""
        log_path = Path(tmp_path) / "audit.log"
        logger = AuditLogger(log_path=log_path)
        logger.log_event(AuditEventType.CONFIG_CHANGED, message="before")
        last_sig = logger._prev_sig

        # Force rotation
        logger.rotate_log(max_size_mb=0)

        # New file should have a chain_start header
        assert log_path.exists()
        events = _read_all_lines(log_path)
        assert len(events) == 1
        assert events[0]["record"]["event_type"] == "audit_chain_start"
        assert events[0]["prev_sig"] == last_sig

    def test_rotation_continues_chain_after_header(self, tmp_path):
        """Events after rotation chain from the chain_start sig."""
        log_path = Path(tmp_path) / "audit.log"
        logger = AuditLogger(log_path=log_path)
        logger.log_event(AuditEventType.CONFIG_CHANGED, message="before")
        logger.rotate_log(max_size_mb=0)
        logger.log_event(AuditEventType.CONFIG_CHANGED, message="after")
        events = _read_all_lines(log_path)
        assert len(events) == 2  # chain_start + new event
        assert events[1]["prev_sig"] == events[0]["sig"]
