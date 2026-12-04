"""Worker process (backend/app/worker.py) — run with `uv run python -m app.worker` (R17: the worker runs separately).

Full Flow:
  STEP 1: Write a heartbeat row every few seconds (14B alert 2 fires when it stops)
  STEP 2: Claim and run due outbox jobs (actions, notifications, approval timeouts) through the runner
  STEP 3: Sleep briefly when the queue is empty; Ctrl+C stops it cleanly
"""

from __future__ import annotations

import os
import socket
import time

from app.adapters import store
from app.application import runner

POLL_SECONDS = 0.5
HEARTBEAT_SECONDS = 5


def main() -> None:
    name = os.environ.get("WORKER_NAME") or f"worker-{socket.gethostname()}-{os.getpid()}"
    store.init()
    done = 0
    last_beat = 0.0
    print(f"{name}: running outbox jobs from {store.DB_PATH}", flush=True)
    try:
        while True:
            if time.monotonic() - last_beat >= HEARTBEAT_SECONDS:
                store.heartbeat(name, os.getpid(), done)
                last_beat = time.monotonic()
            ran = runner.run_due(name)
            done += ran
            if ran == 0:
                time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print(f"{name}: stopped after {done} jobs", flush=True)


if __name__ == "__main__":
    main()
