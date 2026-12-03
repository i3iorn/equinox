from __future__ import annotations

import logging
import multiprocessing
import queue
import time
from multiprocessing.process import BaseProcess
from typing import Any

from .models import ScriptResult
from .sandbox import get_safe_builtins
from .validation import _validate_ast

logger = logging.getLogger(__name__)

# Maximum virtual address space granted to each sandbox subprocess (Unix only).
# This prevents runaway scripts from exhausting host memory.
_SCRIPT_MEMORY_LIMIT_BYTES: int = 128 * 1024 * 1024  # 128 MB


def _apply_resource_limits() -> None:
    """Apply OS-level resource limits inside the sandbox subprocess (Unix only).

    Silently no-ops on Windows and in restricted environments where the
    ``resource`` module is unavailable or limits cannot be lowered.
    """
    try:
        import resource  # Unix-only stdlib module

        if not hasattr(resource, "setrlimit") or not hasattr(resource, "RLIMIT_AS"):
            return

        # Cap virtual address space — catches runaway allocations before they
        # affect the host process or other concurrent scripts.
        resource.setrlimit(
            resource.RLIMIT_AS,
            (_SCRIPT_MEMORY_LIMIT_BYTES, _SCRIPT_MEMORY_LIMIT_BYTES),
        )
    except (ImportError, AttributeError, ValueError, OSError):
        pass  # Not available (Windows) or limits cannot be applied


def _subprocess_exec_target(
    q: multiprocessing.Queue[Any],
    source: str,
    extra_locals: dict[str, Any],
    session_vars: dict[str, str],
    filename: str,
) -> None:
    """Top-level subprocess target for sandboxed script execution."""
    _apply_resource_limits()
    try:
        # get_safe_builtins is reconstructed here inside the child process.
        globs: dict[str, Any] = {"__builtins__": get_safe_builtins()}
        locs: dict[str, Any] = dict(extra_locals)
        # `env` is reserved: it must always reference the session-variable copy
        # so result collection (`locs.get("env", {})`) is never hijacked by a
        # caller-supplied "env" key in extra_locals.
        locs["env"] = dict(session_vars)
        exec(compile(source, filename, "exec"), globs, locs)
        q.put(("ok", locs.get("env", {})))
    except BaseException as exc:
        q.put(("error", str(exc)))


def _terminate_process(p: BaseProcess | None) -> None:
    """Terminate and join *p*, escalating to kill if it does not exit promptly.

    Always no-ops when *p* is ``None`` or already dead so callers can call this
    unconditionally from ``finally`` blocks. Each step is guarded separately so
    a failure in one (e.g. ``terminate()`` raising during teardown) does not
    skip the subsequent join/kill escalation.
    """
    if p is None:
        return
    try:
        if not p.is_alive():
            return
    except Exception:
        return
    if p.is_alive():
        try:
            p.terminate()
        except Exception:
            pass
    try:
        p.join(timeout=2.0)
    except Exception:
        pass
    if p.is_alive():
        try:
            p.kill()
        except Exception:
            pass
        try:
            p.join(timeout=1.0)
        except Exception:
            pass


def _close_queue(q: multiprocessing.Queue[tuple[str, Any]]) -> None:
    """Close *q* and drain its feeder thread to prevent resource leaks."""
    try:
        q.close()
        q.join_thread()
    except Exception:
        pass


class ScriptRunner:
    """Execute sandboxed Python scripts."""

    MAX_SOURCE_LENGTH = 64 * 1024
    EXECUTION_TIMEOUT = 10.0
    MAX_OUTPUT_VARS = 128
    MAX_OUTPUT_TOTAL_BYTES = 16 * 1024
    MAX_ENV_KEY_LENGTH = 128
    MAX_ENV_VALUE_LENGTH = 4096

    @classmethod
    def run_pre(
        cls,
        script: str,
        request_dict: dict[str, Any],
        session_vars: dict[str, str],
    ) -> ScriptResult:
        logger.debug(
            "Running pre-request script",
            extra={
                "payload": {
                    "script_length": len(script),
                    "session_var_count": len(session_vars),
                },
            },
        )
        result = cls._run(script, {"request": dict(request_dict)}, session_vars, "<pre_script>")
        if result.error:
            logger.warning("Pre-request script failed: %s", result.error)
        return result

    @classmethod
    def run_post(
        cls,
        script: str,
        response_dict: dict[str, Any],
        session_vars: dict[str, str],
    ) -> ScriptResult:
        logger.debug(
            "Running post-response script",
            extra={
                "payload": {
                    "script_length": len(script),
                    "session_var_count": len(session_vars),
                },
            },
        )
        result = cls._run(script, {"response": dict(response_dict)}, session_vars, "<post_script>")
        if result.error:
            logger.warning("Post-response script failed: %s", result.error)
        return result

    @classmethod
    def _run(
        cls,
        script: str,
        extra_locals: dict[str, Any],
        session_vars: dict[str, str],
        filename: str,
    ) -> ScriptResult:
        if not script or not script.strip():
            return ScriptResult()

        if len(script) > cls.MAX_SOURCE_LENGTH:
            return ScriptResult(
                error=f"Script too long ({len(script)} chars, max {cls.MAX_SOURCE_LENGTH})",
            )

        try:
            tree = _validate_ast(script, filename)
            compile(tree, filename, "exec")
        except Exception as exc:
            return ScriptResult(error=str(exc))

        start_time = time.time()

        try:
            # Forced explicitly rather than relying on the platform default.
            # Linux defaults to "fork", which duplicates the parent's memory
            # as-is - including any Qt/PyQt6 state the GUI (or a test
            # session's QApplication) has already initialized. Forking a
            # process with Qt's internal threads and mutexes already running
            # is a well-documented deadlock source: the child can hang
            # forever waiting on a lock that will never be released, since
            # fork() only copies the calling thread. "spawn" starts a fresh
            # interpreter instead, at the cost of a small startup delay well
            # within EXECUTION_TIMEOUT. Windows already only supports spawn,
            # so this changes behavior only on Linux/macOS.
            ctx = multiprocessing.get_context("spawn")
            q: multiprocessing.Queue[tuple[str, Any]] = ctx.Queue()
            p: BaseProcess | None = None
        except Exception as e:
            return ScriptResult(
                error=f"Failed to start script execution: {e}",
                duration=time.time() - start_time,
            )

        try:
            p = ctx.Process(
                target=_subprocess_exec_target,
                args=(q, script, extra_locals, session_vars, filename),
                daemon=True,
            )
            p.start()
        except Exception as e:
            _close_queue(q)
            return ScriptResult(
                error=f"Failed to start script execution: {e}",
                duration=time.time() - start_time,
            )

        try:
            status, data = q.get(timeout=cls.EXECUTION_TIMEOUT)
            if status == "error":
                return ScriptResult(error=data, duration=time.time() - start_time)

            env_changes = cls._collect_changed_env(data, session_vars)
            return ScriptResult(env_changes=env_changes, duration=time.time() - start_time)
        except queue.Empty:
            return ScriptResult(
                error=f"Script timed out after {cls.EXECUTION_TIMEOUT}s",
                duration=time.time() - start_time,
            )
        except ValueError as ve:
            return ScriptResult(error=str(ve), duration=time.time() - start_time)
        finally:
            _terminate_process(p)
            _close_queue(q)

    @classmethod
    def _collect_changed_env(cls, new_env: Any, session_vars: dict[str, str]) -> dict[str, str]:
        if not isinstance(new_env, dict):
            return {}

        changed: dict[str, str] = {}
        total_bytes = 0

        for k, v in new_env.items():
            if not isinstance(k, str):
                raise ValueError(f"Environment keys must be strings, got {type(k).__name__}: {k!r}")

            sv = str(v)
            if k not in session_vars or session_vars[k] != sv:
                if len(changed) >= cls.MAX_OUTPUT_VARS:
                    raise ValueError(f"Too many environment variables (max {cls.MAX_OUTPUT_VARS})")

                if len(k) > cls.MAX_ENV_KEY_LENGTH:
                    raise ValueError(f"Environment key too long (max {cls.MAX_ENV_KEY_LENGTH})")
                if len(sv) > cls.MAX_ENV_VALUE_LENGTH:
                    raise ValueError(f"Environment value too long (max {cls.MAX_ENV_VALUE_LENGTH})")

                entry_size = len(k.encode("utf-8")) + len(sv.encode("utf-8"))
                if total_bytes + entry_size > cls.MAX_OUTPUT_TOTAL_BYTES:
                    raise ValueError(
                        f"Total environment size too large (max {cls.MAX_OUTPUT_TOTAL_BYTES} bytes)",
                    )

                changed[k] = sv
                total_bytes += entry_size
        return changed
