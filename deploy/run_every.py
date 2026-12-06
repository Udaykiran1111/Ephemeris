"""Run a one-shot command on a fixed interval, forever (the Linux stand-in for Windows Task Scheduler).

    python -m deploy.run_every 1800 -- python -m pipeline.scheduler --once
    python -m deploy.run_every 1800 --align -- python -m backend.monitors --once

Each run is a separate process: nothing is kept between runs, so the command's own switches (env + database) are
read fresh every time. The command's exit code is logged, never retried early; the next run waits for the next
slot. --align starts runs on wall-clock multiples of the interval (e.g. :00 and :30), like the laptop task.
SIGTERM (docker stop) stops the loop between runs, or forwards to a running command.
"""
from __future__ import annotations

import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

_stop = False
_child: subprocess.Popen | None = None


def _on_term(signum, frame):            # noqa: ARG001
    global _stop
    _stop = True
    if _child is not None and _child.poll() is None:
        _child.terminate()


def next_start(now: float, interval: int, align: bool) -> float:
    if not align:
        return now + interval
    return (int(now) // interval + 1) * interval


def main(argv: list[str]) -> int:
    global _child
    if "--" not in argv or len(argv) < 3:
        print(__doc__)
        return 2
    sep = argv.index("--")
    opts, cmd = argv[:sep], argv[sep + 1:]
    interval = int(opts[0])
    align = "--align" in opts[1:]
    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)
    print(f"[run_every] every {interval} s{' (aligned)' if align else ''}: {' '.join(cmd)}", flush=True)
    start = next_start(time.time(), interval, align) if align else time.time()
    while not _stop:
        while not _stop and time.time() < start:
            time.sleep(min(5.0, max(0.0, start - time.time())))
        if _stop:
            break
        t0 = time.time()
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        _child = subprocess.Popen(cmd)
        code = _child.wait()
        _child = None
        print(f"[run_every] {stamp} UTC exit {code} in {time.time() - t0:.1f} s", flush=True)
        start = next_start(time.time(), interval, align) if align else t0 + interval
        if start <= time.time():                      # a run longer than the interval: start the next one now
            start = time.time()
    print("[run_every] stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
