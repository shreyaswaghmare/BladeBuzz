"""python -m bladebuzz serve | fetch COMP | replay COMP"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import os
import threading
import time

from .config import Config
from .db import Database
from .engine import Engine
from .mailer import FileTransport, SmtpTransport, deliver
from .source import LiveSource
from .timing import UTC


def main():
    ap = argparse.ArgumentParser(prog="bladebuzz")
    sub = ap.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="run the website and the alerts")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    fetch = sub.add_parser("fetch", help="save a finished competition for a replay")
    fetch.add_argument("comp", type=int)
    replay = sub.add_parser("replay", help="replay a saved competition and check every alert")
    replay.add_argument("comp", type=int)
    for p in (fetch, replay):
        p.add_argument("--folder", default="replay")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.cmd == "fetch":
        from .replay import save_pages
        save_pages(LiveSource(), args.comp, args.folder)
        return
    if args.cmd == "replay":
        from .replay import run_replay
        raise SystemExit(0 if run_replay(args.comp, args.folder) else 1)

    from waitress import serve as run_server

    from .web import create_app
    cfg = Config()
    db, source = Database(cfg.data_dir), LiveSource()
    engine = Engine(db, source, cfg)
    if cfg.smtp_user and cfg.smtp_password:
        transport = SmtpTransport(cfg)
    else:
        transport = FileTransport(os.path.join(cfg.data_dir, "outbox"))
        logging.warning("SMTP_USER and SMTP_PASSWORD are not set: emails are written to %s", transport.folder)

    def clock():
        return dt.datetime.now(UTC)

    def forever(work, seconds):
        while True:
            try:
                work()
            except Exception:
                logging.exception("will try again")
            time.sleep(seconds)

    threading.Thread(target=forever, args=(lambda: engine.tick(clock()), 5), daemon=True).start()
    threading.Thread(target=forever, args=(lambda: deliver(db, transport, clock(), cfg.daily_emails), 2),
                     daemon=True).start()
    run_server(create_app(db, source, cfg, clock), host=args.host, port=args.port, threads=8)


if __name__ == "__main__":
    main()
