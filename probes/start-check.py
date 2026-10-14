"""Prove the TUI starts cleanly on the real chat, for a screenshot.

Launches willia --tui in a pty on ~/.willia (read-only in practice: nothing is unbuilt, so no
compaction runs and no turn is sent), holds it a few seconds, then quits with :q and checks the
screen it produced and the restore on the way out.
"""

from __future__ import annotations

import fcntl
import os
import pathlib
import pty
import select
import struct
import subprocess
import sys
import termios
import time

WILLIA = pathlib.Path.home() / ".local/bin/willia"
ROOT = pathlib.Path(os.environ.get("WILLIA_CHECK_ROOT") or (pathlib.Path.home() / ".willia"))
ROWS, COLS = 34, 120
ALT_ON, ALT_OFF = b"\x1b[?1049h", b"\x1b[?1049l"
SYNC_ON, CURSOR_SHOW = b"\x1b[?2026h", b"\x1b[?25h"

checks: list[tuple[bool, str]] = []


def say(ok: bool, text: str) -> None:
    checks.append((ok, text))
    print(("ok   " if ok else "FAIL ") + text, flush=True)


def main() -> int:
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
    environment = dict(os.environ, WILLIA_HOME=str(ROOT))
    environment.pop("WILLIA_TUI", None)
    proc = subprocess.Popen([str(WILLIA), "--tui"], stdin=slave, stdout=slave, stderr=slave,
                            env=environment, close_fds=True, cwd=str(ROOT))
    os.close(slave)

    seen = b""

    def drain(seconds: float) -> None:
        nonlocal seen
        end = time.time() + seconds
        while time.time() < end:
            ready, _, _ = select.select([master], [], [], 0.25)
            if ready:
                try:
                    seen += os.read(master, 1 << 16)
                except OSError:
                    return

    drain(10.0)
    say(ALT_ON in seen, "the alternate screen was entered")
    say(SYNC_ON in seen, "paints are synchronised (ESC[?2026h present)")
    text = seen.decode("utf-8", "replace")
    say("settled" in text, "the rail reports the chat as settled")
    say("unbuilt" in text, "the rail shows the unbuilt count")
    say("NORMAL" in text, "the mode indicator says NORMAL at start")

    idle_before = len(seen)
    drain(3.0)
    say(len(seen) == idle_before, "an idle screen writes nothing (0 new bytes)")

    # The field is an insert-mode thing by design, so press i as he would before a screenshot.
    os.write(master, b"i")
    drain(1.5)
    insert = seen.decode("utf-8", "replace")
    say("\u276f" in insert, "pressing i draws the input field's prompt marker")
    say("INSERT" in insert, "the mode indicator says INSERT while composing")
    say(insert.count("\u2500") > 0, "the field is bounded by a rule")

    os.write(master, b"\x1b")          # back to normal, so :q is a command again
    drain(1.0)
    os.write(master, b":q\r")
    deadline = time.time() + 10
    while time.time() < deadline and proc.poll() is None:
        drain(0.5)
    drain(1.0)
    say(proc.poll() is not None, f"it quit and exited (code {proc.poll()})")
    say(ALT_OFF in seen, "the alternate screen was left")
    say(CURSOR_SHOW in seen, "the cursor was given back")

    try:
        os.close(master)
    except OSError:
        pass
    if proc.poll() is None:
        proc.kill()

    print("\n=== RESULT")
    bad = [t for ok, t in checks if not ok]
    if bad:
        print(f"    FAIL - {len(bad)} of {len(checks)} checks failed")
        for t in bad:
            print("      " + t)
        return 1
    print(f"    PASS - all {len(checks)} checks passed: it starts clean and exits clean")
    return 0


raise SystemExit(main())
