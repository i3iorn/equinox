import json
import logging
import threading
from pathlib import Path
from typing import Any

from equinox.core.audit._level import AuditLevel
from equinox.core.audit._type import AuditEventType
from equinox.core.audit._signer import AuditSigner, GENESIS_SIGNATURE
from equinox.core.log_setup import get_app_corr_id, get_current_request_id
from equinox.core.util.time import utc_now
from equinox.security import redact_body, redact_url, sanitize_details

logger = logging.getLogger(__name__)


class AuditLogger:
    def __init__(self, log_path: Path | None = None):
        if log_path is None:
            log_path = Path.home() / ".equinox" / "audit.log"

        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

        self.logger = logging.getLogger("equinox.audit")
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False

        # Close and remove existing handlers to avoid leaked file descriptors
        for h in list(self.logger.handlers):
            try:
                h.close()
            except Exception:
                pass
            self.logger.removeHandler(h)

        handler = logging.FileHandler(self.log_path, encoding="utf-8")
        handler.setLevel(logging.INFO)
        handler.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(handler)

        # Initialize chain tracking with genesis signature
        self._prev_sig = GENESIS_SIGNATURE
        self._sig_lock = threading.Lock()
        self._signer: AuditSigner | None = None
        self._signature_algorithm = "HMAC-SHA256"

        # If the log file already exists and has content, reload the last sig
        if self.log_path.exists() and self.log_path.stat().st_size > 0:
            self._reload_last_signature()

    @property
    def signer(self) -> AuditSigner:
        """Return the :class:`AuditSigner` instance (lazily initialized)."""
        if self._signer is None:
            self._signer = AuditSigner()
        return self._signer

    def _reload_last_signature(self) -> None:
        """Read the last line of the existing log and recover ``prev_sig`` / ``sig``."""
        try:
            with open(self.log_path, encoding="utf-8") as fh:
                last_line = None
                for line in fh:
                    line = line.strip()
                    if line:
                        last_line = line
                if last_line:
                    parsed = json.loads(last_line)
                    # New-format record: {"record": {...}, "sig": "...", "prev_sig": "..."}
                    if isinstance(parsed, dict) and "sig" in parsed and "prev_sig" in parsed:
                        self._prev_sig = str(parsed["sig"])
                        logger.info("Reloaded last audit signature from existing log")
                    # Old-format record: flat {"timestamp": "...", ...}
                    elif isinstance(parsed, dict) and "sig" not in parsed:
                        # No chain info — start fresh (genesis)
                        self._prev_sig = GENESIS_SIGNATURE
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not reload last signature from log: %s", exc)
            self._prev_sig = GENESIS_SIGNATURE

    def log_event(
        self,
        event_type: AuditEventType,
        level: AuditLevel = AuditLevel.INFO,
        message: str = "",
        details: dict[str, Any] | None = None,
        user: str | None = None,
        request_id: str | None = None,
    ) -> None:
        """Log an audit event.

        Args:
            event_type: Type of event
            level: Severity level
            message: Human-readable message
            details: Additional event details (will be sanitized)
            user: User identifier
        """
        # Create audit record with version metadata
        record = {
            "timestamp": utc_now().isoformat() + "Z",
            "app_corr_id": get_app_corr_id(),
            "request_id": request_id or get_current_request_id(),
            "event_type": event_type.value,
            "level": level.value,
            "message": message,
            "user": user or "system",
            "details": self._sanitize_details(details or {}),
            # Version metadata for audit chain integrity
            "record_version": 1,
            "signature_algorithm": self._signature_algorithm,
            "key_id": None,
        }

        # Sign the record and chain it to the previous signature
        prev_sig = self._prev_sig
        try:
            sig = self.signer.sign(prev_sig, json.dumps(record, ensure_ascii=False, default=str))
            entry = {"record": record, "sig": sig, "prev_sig": prev_sig}
            log_line = json.dumps(entry, ensure_ascii=False, default=str)
            # Update chain tracking
            with self._sig_lock:
                self._prev_sig = sig
        except Exception:
            # If signing fails (e.g., no key available), write unsigned record
            # (fail-open for writing, but verifier will fail closed)
            record["signature_algorithm"] = "NONE"
            entry = {"record": record, "sig": "", "prev_sig": ""}
            log_line = json.dumps(entry, ensure_ascii=False, default=str)
            self._signature_algorithm = "NONE"

        # Log as JSON
        try:
            self.logger.info(log_line)
            logger.debug("Audit event logged: type=%s level=%s", event_type.value, level.value)
        except Exception as e:
            logger.error("Failed to write audit log: %s", e)

    def _sanitize_details(self, details: dict[str, Any]) -> dict[str, Any]:
        """Sanitize details to remove sensitive information.

        Args:
            details: Event details

        Returns:
            Sanitized details
        """
        # Delegate to central redact.sanitize_details to keep behavior
        # consistent across modules (audit, logging, exports).
        return sanitize_details(details, max_string_len=200)

    def log_auth_success(self, auth_type: str, user: str | None = None) -> None:
        """Log successful authentication."""
        self.log_event(
            AuditEventType.AUTH_SUCCESS,
            AuditLevel.INFO,
            f"Authentication successful: {auth_type}",
            {"auth_type": auth_type},
            user=user,
        )

    def log_auth_failure(self, auth_type: str, reason: str, user: str | None = None) -> None:
        """Log failed authentication."""
        safe_reason = redact_body(reason, max_length=200) or "unknown"
        self.log_event(
            AuditEventType.AUTH_FAILURE,
            AuditLevel.WARNING,
            f"Authentication failed: {auth_type} - {safe_reason}",
            {"auth_type": auth_type, "reason": safe_reason},
            user=user,
        )

    def log_credential_access(self, operation: str, key: str, user: str | None = None) -> None:
        """Log credential access."""
        event_map = {
            "store": AuditEventType.CREDENTIAL_STORED,
            "retrieve": AuditEventType.CREDENTIAL_RETRIEVED,
            "delete": AuditEventType.CREDENTIAL_DELETED,
        }

        self.log_event(
            event_map.get(operation, AuditEventType.CREDENTIAL_RETRIEVED),
            AuditLevel.INFO,
            f"Credential {operation}: {key}",
            {"operation": operation, "credential_key": key},
            user=user,
        )

    def log_request(
        self,
        method: str,
        url: str,
        status_code: int | None = None,
        error: str | None = None,
        user: str | None = None,
        request_id: str | None = None,
    ) -> None:
        """Log HTTP request."""
        safe_url = redact_url(url)
        safe_error = redact_body(error, max_length=200) if error else None
        if error:
            self.log_event(
                AuditEventType.REQUEST_FAILED,
                AuditLevel.ERROR,
                f"{method} {safe_url} failed: {safe_error}",
                {"method": method, "url": safe_url, "error": safe_error},
                user=user,
                request_id=request_id,
            )
        else:
            self.log_event(
                AuditEventType.REQUEST_SENT,
                AuditLevel.INFO,
                f"{method} {safe_url} - {status_code}",
                {"method": method, "url": safe_url, "status_code": status_code},
                user=user,
                request_id=request_id,
            )

    def log_plugin_event(
        self,
        plugin_name: str,
        action: str,
        error: str | None = None,
        user: str | None = None,
    ) -> None:
        """Log plugin event."""
        event_map = {
            "loaded": AuditEventType.PLUGIN_LOADED,
            "unloaded": AuditEventType.PLUGIN_UNLOADED,
            "error": AuditEventType.PLUGIN_ERROR,
        }

        level = AuditLevel.ERROR if error else AuditLevel.INFO

        self.log_event(
            event_map.get(action, AuditEventType.PLUGIN_ERROR),
            level,
            f"Plugin {action}: {plugin_name}",
            {"plugin_name": plugin_name, "action": action, "error": error},
            user=user,
        )

    def log_security_violation(
        self,
        violation_type: str,
        details: dict[str, Any],
        user: str | None = None,
    ) -> None:
        """Log security violation."""
        event_map = {
            "validation": AuditEventType.VALIDATION_FAILURE,
            "rate_limit": AuditEventType.RATE_LIMIT_EXCEEDED,
            "ssl": AuditEventType.SSL_VERIFICATION_FAILED,
            "injection": AuditEventType.INJECTION_ATTEMPT,
        }

        self.log_event(
            event_map.get(violation_type, AuditEventType.VALIDATION_FAILURE),
            AuditLevel.WARNING,
            f"Security violation: {violation_type}",
            details,
            user=user,
        )

    def log_file_operation(
        self,
        operation: str,
        file_path: str,
        user: str | None = None,
    ) -> None:
        """Log file operation."""
        event_map = {
            "read": AuditEventType.FILE_READ,
            "write": AuditEventType.FILE_WRITE,
            "delete": AuditEventType.FILE_DELETE,
        }

        self.log_event(
            event_map.get(operation, AuditEventType.FILE_READ),
            AuditLevel.INFO,
            f"File {operation}: {file_path}",
            {"operation": operation, "file_path": file_path},
            user=user,
        )

    def rotate_log(self, max_size_mb: int = 10) -> None:
        """Rotate audit log if it exceeds size limit.

        Args:
            max_size_mb: Maximum log size in megabytes
        """
        if not self.log_path.exists():
            return

        try:
            size_mb = self.log_path.stat().st_size / (1024 * 1024)
        except OSError:
            return

        if size_mb > max_size_mb:
            # Get the last signature before rotation for chain continuity
            with self._sig_lock:
                last_sig = self._prev_sig

            # Rotate log
            timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
            rotated_path = self.log_path.parent / f"audit_{timestamp}.log"

            try:
                self.log_path.rename(rotated_path)
                logger.info("Rotated audit log to %s", rotated_path)
            except OSError:
                # On Windows the file may be locked by another handler;
                # fall back to copy-and-truncate.
                try:
                    import shutil

                    shutil.copy2(self.log_path, rotated_path)
                    with open(self.log_path, "w") as f:
                        f.truncate(0)
                    logger.info("Rotated audit log to %s (copy+truncate)", rotated_path)
                except Exception as e:
                    logger.error("Failed to rotate audit log: %s", type(e).__name__)

            # Reinitialize the FileHandler on self.log_path so subsequent writes go there.
            old_handler = self.logger.handlers[0]  # the FileHandler we added
            old_handler.close()
            handler = logging.FileHandler(self.log_path, encoding="utf-8")
            handler.setLevel(logging.INFO)
            handler.setFormatter(logging.Formatter("%(message)s"))
            self.logger.addHandler(handler)
            self.logger.removeHandler(old_handler)

            # Write chain_start header to new log to maintain chain continuity
            self._write_chain_start(last_sig)

    def _write_chain_start(self, prev_sig: str) -> None:
        """Write a chain_start header record to the new log file."""
        record = {
            "timestamp": utc_now().isoformat() + "Z",
            "event_type": "audit_chain_start",
            "level": "info",
            "message": "audit log rotation chain start",
            "user": "system",
            "details": {},
            "record_version": 1,
            "signature_algorithm": "HMAC-SHA256",
            "key_id": None,
        }

        signer = self.signer
        try:
            sig = signer.sign(prev_sig, json.dumps(record, ensure_ascii=False))
            entry = {"record": record, "sig": sig, "prev_sig": prev_sig}
            log_line = json.dumps(entry, ensure_ascii=False)
            # Reset chain tracking so new events chain from chain_start sig
            with self._sig_lock:
                self._prev_sig = sig
        except Exception as e:
            logger.error("Failed to write chain_start: %s", e)
            return

        self.logger.info(log_line)
