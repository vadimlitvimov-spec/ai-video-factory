"""Independent worker entry point. Never tied to browser/API process lifetime."""
from __future__ import annotations

import argparse
import logging
import signal
import threading

from .core import Store


def main(argv=None):
    parser = argparse.ArgumentParser(description="Private studio durable worker")
    parser.add_argument("--once", action="store_true", help="Perform one worker action and exit")
    parser.add_argument("--poll-seconds", type=float, default=3.0)
    args = parser.parse_args(argv)
    if not 1 <= args.poll_seconds <= 60:
        parser.error("--poll-seconds must be between 1 and 60")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    store = Store()
    logging.info("Personal studio worker started")
    while not stop.is_set():
        try:
            store.tick()
        except Exception:
            # Log no request objects, provider bodies or traceback with credentials.
            logging.error("Worker action failed; durable state retained")
        if args.once:
            break
        stop.wait(args.poll_seconds)
    # Stopping/restarting the worker is never a request to stop the rented GPU.
    logging.info("Personal studio worker stopped; GPU lifecycle unchanged")


if __name__ == "__main__":
    main()
