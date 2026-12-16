#!/usr/bin/env python3
"""Compare master and dev versions and decide the release-promotion action.

Replaces the old `bc -l` string comparison in release-promotion.yml, which
silently produced empty versions when the dev ref was unreadable and then
fell through to a no-op "bump". This script is explicit and fail-fast.

Semantics (docs/ROADMAP.md section 4.2, P1-3):

    dev >  master -> promote dev's version        (exit 0)
    dev == master -> bump master patch +1         (exit 0)
    dev <  master -> fail: never silently no-op   (exit 3)

Usage:
    compare_versions.py MASTER_VERSION DEV_VERSION

Output (GITHUB_OUTPUT-ready lines on stdout):
    DECISION=promote|bump|fail
    NEW_VERSION=X.Y.Z
    MASTER_VERSION=...
    DEV_VERSION=...

Exit codes: 0 proceed, 3 fail decision, 4 unparseable input.
"""

from __future__ import annotations

import re
import sys

VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")


def parse_version(raw: str) -> tuple[int, int, int]:
    """Parse X.Y.Z (optionally v-prefixed, suffix ignored) into an int tuple."""
    match = VERSION_RE.match(raw.strip())
    if not match:
        raise ValueError(f"not a three-component version: {raw!r}")
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def decide(
    master: tuple[int, int, int],
    dev: tuple[int, int, int],
) -> tuple[str, tuple[int, int, int]]:
    """Return (decision, new_version) for the promotion flow."""
    if dev > master:
        return "promote", dev
    if dev == master:
        return "bump", (master[0], master[1], master[2] + 1)
    return "fail", master


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: compare_versions.py MASTER_VERSION DEV_VERSION", file=sys.stderr)
        return 4
    try:
        master = parse_version(argv[1])
        dev = parse_version(argv[2])
    except ValueError as exc:
        print(f"::error::compare_versions: {exc}", file=sys.stderr)
        return 4

    decision, new_version = decide(master, dev)
    new_raw = ".".join(str(part) for part in new_version)

    print(f"DECISION={decision}")
    print(f"NEW_VERSION={new_raw}")
    print(f"MASTER_VERSION={'.'.join(str(p) for p in master)}")
    print(f"DEV_VERSION={'.'.join(str(p) for p in dev)}")

    if decision == "fail":
        print(
            f"::error::dev ({'.'.join(str(p) for p in dev)}) is behind master "
            f"({'.'.join(str(p) for p in master)}) - refusing to promote or "
            "bump. Sync dev with master, then re-run.",
            file=sys.stderr,
        )
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
