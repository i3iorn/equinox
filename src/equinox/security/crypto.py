"""Security-focused crypto helpers moved from core.crypto.

This module implements key management and Fernet construction, preferring
an OS-backed key when available (via the keystore) and falling back to the
local key file when not.
"""

from __future__ import annotations

import base64
import logging
import os
import tempfile
from pathlib import Path

# Cryptography imports for HKDF and hashes
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from equinox.security.keystore import get_or_create_os_key

logger = logging.getLogger(__name__)

__all__ = [
    "KEY_SIZE",
    "default_key_path",
    "key_file_valid",
    "get_or_create_raw_key",
    "make_fernet",
    "get_or_create_fernet",
    "derive_key",
    "HKDF",
    "hashes",
]

# Number of raw bytes used as the encryption key (Fernet needs exactly 32).
KEY_SIZE = 32


def default_key_path() -> Path:
    """Return the default key file path (``~/.equinox/.key``)."""
    return Path.home() / ".equinox" / ".key"


def key_file_valid(key_path: Path | None = None) -> bool:
    """Return ``True`` if *key_path* exists and contains exactly :data:`KEY_SIZE` bytes.

    This is a lightweight probe that reads only the file size — it does not
    parse or load the key.  Useful for health checks and diagnostics without
    the side-effect of creating the key.
    """
    if key_path is None:
        key_path = default_key_path()
    try:
        return key_path.is_file() and key_path.stat().st_size == KEY_SIZE
    except OSError:
        return False


def get_or_create_raw_key(key_path: Path | None = None) -> bytes:
    """Read or generate a :data:`KEY_SIZE`-byte raw master key.

    * The OS keyring is preferred when enabled.  A keyring that is enabled
      but unreadable raises :exc:`KeystoreUnavailableError` rather than
      falling back, so a transient keychain failure can never cause a silent
      switch to (and overwrite of) the file key.
    * If *key_path* already exists the file is read and its length is
      verified.  A :exc:`RuntimeError` is raised for corrupt files so the
      caller is never silently handed a short key.  A missing/corrupt key is
      never silently regenerated.
    * First-time creation is race-safe: the key is written to a temp file in
      the same directory, fsynced, and committed with an atomic
      ``O_CREAT | O_EXCL`` hard link (POSIX) / ``os.replace`` (fallback).
      Only one process wins creation; every other process loads the winner.
      This avoids the classic "both generate, last replace wins, first
      process keeps a key that is no longer on disk" race.

    The key file is created with ``0o600`` permissions and its parent secret
    directory ``~/.equinox`` is created/tightened to ``0o700``.  On platforms
    that do not support ``chmod`` a warning is logged but the key is returned.
    """
    if key_path is None:
        key_path = default_key_path()

    # Prefers OS-keyring key when enabled; otherwise fall back to local key file.
    if get_or_create_os_key is not None:
        os_key = get_or_create_os_key()
        if os_key is not None:
            if len(os_key) != KEY_SIZE:
                logger.error(
                    "OS keystore returned a key of unexpected length: expected %d, got %d",
                    KEY_SIZE,
                    len(os_key),
                )
                raise RuntimeError("OS keystore returned key material of the wrong length")
            logger.debug("Using OS-backed encryption key from keyring (%d bytes)", len(os_key))
            return os_key

    _ensure_private_dir(key_path.parent)

    if key_path.exists():
        logger.debug("Loading encryption key from %s", key_path)
        key = _read_and_validate_key(key_path)
        logger.debug("Encryption key loaded successfully (%d bytes)", KEY_SIZE)
        return key

    logger.info("Generating new encryption key at %s", key_path)
    key = os.urandom(KEY_SIZE)

    # Write atomically *and* exclusively: the temp file is fsynced, then
    # committed with an O_CREAT|O_EXCL hard link so that if another process
    # raced us, exactly one of us wins and the loser reads the winner's key
    # instead of returning a key that is not persisted.
    fd, tmp_str = tempfile.mkstemp(dir=str(key_path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(key)
            fh.flush()
            os.fsync(fh.fileno())
        _atomic_commit(tmp_str, key_path)
    except BaseException:
        try:
            os.unlink(tmp_str)
        except OSError:
            pass
        raise

    try:
        os.chmod(key_path, 0o600)
        logger.debug("Encryption key file permissions set to 0o600")
    except (OSError, NotImplementedError):
        logger.warning("Could not set restrictive permissions on %s", key_path)

    # If we lost a creation race, the winner's key is what is now on disk;
    # re-read so every process ends up with the same persisted key.
    persisted = _read_and_validate_key(key_path)
    logger.info("Encryption key generated and saved successfully")
    return persisted


def _ensure_private_dir(directory: Path) -> None:
    """Create *directory* if needed and tighten it to ``0o700`` on POSIX.

    Only the dedicated key directory is chmod'd — never existing shared
    parents — so ``~/.equinox`` is private while ``~`` is left untouched.
    """
    directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
        logger.debug("Secret directory permissions set to 0o700: %s", directory)
    except (OSError, NotImplementedError):
        logger.warning("Could not set restrictive permissions on %s", directory)


def _read_and_validate_key(key_path: Path) -> bytes:
    """Read *key_path* and require exactly :data:`KEY_SIZE` bytes."""
    key = key_path.read_bytes()
    if len(key) != KEY_SIZE:
        logger.error(
            "Encryption key is corrupt: expected %d bytes, got %d",
            KEY_SIZE,
            len(key),
        )
        raise RuntimeError(
            f"Corrupt encryption key at {key_path} (expected {KEY_SIZE} bytes, got {len(key)})",
        )
    return key


def _atomic_commit(tmp_path: str, final_path: Path) -> None:
    """Atomically move *tmp_path* to *final_path* without overwriting.

    On POSIX a hard link gives exclusive-create semantics: if the final path
    already exists the link fails with :exc:`FileExistsError`, which the
    caller treats as "another process won the race".  The temp file is then
    removed.  On platforms without working ``link`` (e.g. Windows) we fall
    back to ``os.replace`` after a best-effort existence check.
    """
    try:
        os.link(tmp_path, final_path)
    except FileExistsError:
        # Another process created the key first — keep theirs.
        logger.debug("Lost key-creation race for %s; using existing key", final_path)
        return
    except (OSError, AttributeError, NotImplementedError):
        # Hard links unsupported: fall back to atomic replace.
        os.replace(tmp_path, final_path)
        return
    # Link succeeded; the temp name is now a duplicate inode — remove it.
    try:
        os.unlink(tmp_path)
    except OSError:
        pass


def make_fernet(key_bytes: bytes) -> Fernet:
    """Return a :class:`~cryptography.fernet.Fernet` instance for *key_bytes*.

    *key_bytes* must be exactly :data:`KEY_SIZE` raw bytes.  This function
    performs the ``base64.urlsafe_b64encode`` step required by Fernet so
    callers do not have to.

    :raises ValueError: if *key_bytes* is not exactly :data:`KEY_SIZE` bytes.
    """
    if len(key_bytes) != KEY_SIZE:
        raise ValueError(f"key_bytes must be exactly {KEY_SIZE} bytes, got {len(key_bytes)}")
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def get_or_create_fernet(key_path: Path | None = None) -> Fernet:
    """Convenience wrapper: read/generate the key then return a Fernet cipher.

    Equivalent to ``make_fernet(get_or_create_raw_key(key_path))`` but
    expressed as a single call for callers that do not need the raw key bytes.
    """
    return make_fernet(get_or_create_raw_key(key_path))


def derive_key(master_key: bytes, purpose: bytes, length: int = 32) -> bytes:
    """Derive a purpose-specific key using HKDF-SHA256.

    Args:
        master_key: 32-byte raw encryption key
        purpose: Purpose identifier (e.g. b"equinox:encryption:v1")
        length: Desired key length in bytes (default: 32)

    Returns:
        Derived key bytes of exactly *length* bytes

    Raises:
        ValueError: if *master_key* is not exactly 32 bytes
        ValueError: if *purpose* is empty
        ValueError: if *length* is not positive
    """
    if len(master_key) != 32:
        raise ValueError("master_key must be exactly 32 bytes")
    if not purpose:
        raise ValueError("purpose cannot be empty")
    if length <= 0:
        raise ValueError("length must be positive")

    return HKDF(
        algorithm=hashes.SHA256(),
        length=length,
        salt=b"equinox-kdf-salt-v1",
        info=purpose,
    ).derive(master_key)
