"""Secure memory helpers for secret material.

Python ``str`` and ``bytes`` objects are immutable, so their contents cannot be
reliably overwritten in place -- CPython may keep copies in object pools,
free lists, or debug buffers.  These helpers provide best-effort zeroing of
mutable ``bytearray`` buffers and the underlying buffer of ``bytes`` objects
via ``ctypes``.  The overwrite reduces the window of exposure; it is not a
guarantee that every trace of the secret is erased from process memory.

All wipe functions are best-effort: they never raise, and they never return a
value.  After wiping, callers should drop references so CPython can reclaim
the memory.
"""

from __future__ import annotations

import ctypes
import gc
import logging

logger = logging.getLogger(__name__)


def wipe_bytes(b: bytes | None) -> None:
    """Best-effort overwrite of *b*'s underlying buffer in memory.

    CPython may have copied the bytes elsewhere (interning, buffer copies,
    debug buffers) so this is **not** a guarantee that the secret is erased
    from process memory.  It reduces the window of exposure, however.
    """
    if not b:
        return
    try:
        size = len(b)
        ctypes.memmove(id(b) + bytes.__basicsize__, bytes(size), size)
    except Exception:
        logger.exception("wipe_bytes: ctypes overwrite failed (non-critical)")
    finally:
        gc.collect()


def wipe_bytearray(ba: bytearray | None) -> None:
    """Overwrite *ba* in place with zero bytes.

    Unlike :func:`wipe_bytes`, this operates on a mutable buffer so the
    overwrite is certain for the parts of the buffer we control.
    """
    if ba is None:
        return
    try:
        ba[:] = bytes(len(ba))
    except Exception:
        logger.exception("wipe_bytearray: overwrite failed (non-critical)")
