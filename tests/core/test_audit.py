"""Tests for core/audit.py — audit logger convenience methods and sanitisation.

Note: v0.9.1 changes the audit log output format. Each line is now a JSON object
with {"record": {...}, "sig": "<hex>", "prev_sig": "<hex>"} instead of flat
records. Tests reference events[0]["record"][...] to access record fields.
"""

import json

import pytest

from equinox.core.audit import AuditEventType, AuditLogger


@pytest.fixture
def audit(tmp_path):
    log_path = tmp_path / "audit.log"
    return AuditLogger(log_path=str(log_path))


def _read_events(audit):
    """Read all JSON events written to the audit log file.

    Returns list of parsed JSON objects. Each line is now
    ``{"record": {...}, "sig": "<hex>", "prev_sig": "<hex>"}``.
    """
    text = audit.log_path.read_text(encoding="utf-8").strip()
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# ── log_event basics ──────────────────────────────────────────────────────


class TestLogEvent:
    def test_basic_event_written(self, audit):
        audit.log_event(AuditEventType.CONFIG_CHANGED, message="cfg updated")
        events = _read_events(audit)
        assert len(events) == 1
        assert events[0]["record"]["event_type"] == "config_changed"
        assert events[0]["record"]["message"] == "cfg updated"
        assert events[0]["record"]["level"] == "info"
        assert events[0]["record"]["user"] == "system"
        # Check signature fields exist
        assert events[0].get("sig") != ""
        assert events[0].get("prev_sig") != ""

    def test_event_with_user(self, audit):
        audit.log_event(AuditEventType.CONFIG_CHANGED, user="admin", message="x")
        events = _read_events(audit)
        assert events[0]["record"]["user"] == "admin"

    def test_event_with_details(self, audit):
        audit.log_event(
            AuditEventType.SETTINGS_UPDATED,
            details={"key": "theme", "value": "dark"},
        )
        events = _read_events(audit)
        assert events[0]["record"]["details"]["key"] == "theme"

    def test_non_serializable_details_are_stringified(self, audit):
        """Non-JSON-serializable details must not break the audit chain (v0.9.1)."""
        sentinel = object()
        audit.log_event(AuditEventType.SETTINGS_UPDATED, details={"obj": sentinel})
        events = _read_events(audit)
        record = events[0]["record"]
        # Value is written as a string; record stays signed (chain intact)
        assert isinstance(record["details"]["obj"], str)
        assert events[0]["sig"] != ""
        assert record["signature_algorithm"] == "HMAC-SHA256"


# ── _sanitize_details ─────────────────────────────────────────────────────


class TestSanitizeDetails:
    def test_sensitive_keys_redacted(self, audit):
        audit.log_event(
            AuditEventType.CREDENTIAL_STORED,
            details={
                "api_key": "super-secret",
                "password": "hunter2",
                "token": "tok-abc",
                "username": "alice",
            },
        )
        events = _read_events(audit)
        d = events[0]["record"]["details"]
        assert d["api_key"] == "[REDACTED]"
        assert d["password"] == "[REDACTED]"
        assert d["token"] == "[REDACTED]"
        assert d["username"] == "alice"

    def test_nested_dict_sanitized(self, audit):
        audit.log_event(
            AuditEventType.CREDENTIAL_STORED,
            details={"auth": {"client_secret": "sec", "scope": "read"}},
        )
        events = _read_events(audit)
        d = events[0]["record"]["details"]
        assert d["auth"]["client_secret"] == "[REDACTED]"
        assert d["auth"]["scope"] == "read"

    def test_list_with_dicts_sanitized(self, audit):
        audit.log_event(
            AuditEventType.CREDENTIAL_STORED,
            details={"creds": [{"token": "abc"}, {"name": "ok"}]},
        )
        events = _read_events(audit)
        creds = events[0]["record"]["details"]["creds"]
        assert creds[0]["token"] == "[REDACTED]"
        assert creds[1]["name"] == "ok"

    def test_long_string_truncated(self, audit):
        audit.log_event(
            AuditEventType.REQUEST_SENT,
            details={"body": "x" * 300},
        )
        events = _read_events(audit)
        val = events[0]["record"]["details"]["body"]
        assert len(val) <= 204  # 200 + "..."
        assert val.endswith("...")


# ── Convenience methods ───────────────────────────────────────────────────


class TestConvenienceMethods:
    def test_log_auth_success(self, audit):
        audit.log_auth_success("bearer", user="alice")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "auth_success"
        assert "bearer" in events[0]["record"]["message"]

    def test_log_auth_failure(self, audit):
        audit.log_auth_failure("basic", "invalid password", user="bob")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "auth_failure"
        assert events[0]["record"]["level"] == "warning"

    def test_log_credential_access_store(self, audit):
        audit.log_credential_access("store", "my-key")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "credential_stored"

    def test_log_credential_access_retrieve(self, audit):
        audit.log_credential_access("retrieve", "my-key")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "credential_retrieved"

    def test_log_credential_access_delete(self, audit):
        audit.log_credential_access("delete", "my-key")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "credential_deleted"

    def test_log_credential_access_unknown_fallback(self, audit):
        audit.log_credential_access("rotate", "my-key")
        # Falls back to CREDENTIAL_RETRIEVED
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "credential_retrieved"

    def test_log_request_success(self, audit):
        audit.log_request("GET", "https://api.example.com/users", status_code=200)
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "request_sent"
        assert "200" in events[0]["record"]["message"]

    def test_log_request_failure(self, audit):
        audit.log_request("POST", "https://api.example.com", error="timeout")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "request_failed"
        assert events[0]["record"]["level"] == "error"

    def test_log_plugin_loaded(self, audit):
        audit.log_plugin_event("my-plugin", "loaded")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "plugin_loaded"

    def test_log_plugin_error(self, audit):
        audit.log_plugin_event("my-plugin", "error", error="crash")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "plugin_error"
        assert events[0]["record"]["level"] == "error"

    def test_log_plugin_unknown_action(self, audit):
        audit.log_plugin_event("my-plugin", "mystery")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "plugin_error"  # fallback

    def test_log_security_violation(self, audit):
        audit.log_security_violation("injection", {"payload": "'; DROP TABLE--"})
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "injection_attempt"

    def test_log_security_violation_rate_limit(self, audit):
        audit.log_security_violation("rate_limit", {"ip": "1.2.3.4"})
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "rate_limit_exceeded"

    def test_log_security_violation_unknown(self, audit):
        audit.log_security_violation("unknown_type", {})
        # Falls back to VALIDATION_FAILURE
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "validation_failure"

    def test_log_file_operation_read(self, audit):
        audit.log_file_operation("read", "/tmp/data.json")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "file_read"

    def test_log_file_operation_write(self, audit):
        audit.log_file_operation("write", "/tmp/out.json")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "file_write"

    def test_log_file_operation_delete(self, audit):
        audit.log_file_operation("delete", "/tmp/old.json")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "file_delete"

    def test_log_file_operation_unknown(self, audit):
        audit.log_file_operation("move", "/tmp/x")
        events = _read_events(audit)
        assert events[0]["record"]["event_type"] == "file_read"  # fallback


# ── rotate_log ────────────────────────────────────────────────────────────


class TestRotateLog:
    def test_no_rotation_when_small(self, audit):
        audit.log_event(AuditEventType.CONFIG_CHANGED, message="tiny")
        audit.rotate_log(max_size_mb=10)
        # Original file still exists
        assert audit.log_path.exists()

    def test_no_rotation_when_missing(self, tmp_path):
        # Point to a path where the file genuinely doesn't exist (no logger opened it)
        fake_path = tmp_path / "no_log_here" / "audit.log"
        fake_path.parent.mkdir(parents=True, exist_ok=True)
        al = AuditLogger.__new__(AuditLogger)
        al.log_path = fake_path
        al.rotate_log()  # Should not raise

    def test_rotation_creates_archive(self, audit):
        # Write enough data to exceed the threshold
        for _ in range(200):
            audit.log_event(AuditEventType.REQUEST_SENT, message="x" * 500)
        audit.rotate_log(max_size_mb=0)  # 0 MB forces rotation
        # Either the original was renamed or copy+truncate happened
        parent = audit.log_path.parent
        archives = list(parent.glob("audit_*.log"))
        assert len(archives) >= 1
