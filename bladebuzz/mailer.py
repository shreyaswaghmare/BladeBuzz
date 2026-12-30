"""Sends queued emails, most urgent first, within the daily limit."""
from __future__ import annotations

import datetime as dt
import logging
import os
import smtplib
import ssl
import uuid
from email.message import EmailMessage

from .db import iso

log = logging.getLogger("bladebuzz.mail")

# kind: (priority, minutes the email stays useful)
KINDS = {"otp": (0, 10), "skates": (1, 15), "heat": (2, 180), "welcome": (2, 180), "change": (2, 60), "result": (3, 360)}


def queue(c, now, kind, to_addr, subject, body, signup=None, stop_url=None):
    priority, minutes = KINDS[kind]
    c.execute("INSERT INTO outbox(signup,to_addr,subject,body,kind,priority,stop_url,expires,next_try)"
              " VALUES(?,?,?,?,?,?,?,?,?)",
              (signup, to_addr, subject, body, kind, priority, stop_url,
               iso(now + dt.timedelta(minutes=minutes)), iso(now)))


class SmtpTransport:
    def __init__(self, cfg):
        self.cfg, self.conn = cfg, None

    def send(self, to_addr, subject, body, stop_url=None):
        m = EmailMessage()
        m["From"] = f"BladeBuzz <{self.cfg.smtp_user}>"
        m["To"], m["Subject"] = to_addr, subject
        if stop_url:
            m["List-Unsubscribe"] = f"<{stop_url}>"
        m.set_content(body)
        for attempt in (1, 2):  # the open connection may have timed out
            try:
                if self.conn is None:
                    self.conn = smtplib.SMTP_SSL(self.cfg.smtp_host, self.cfg.smtp_port, timeout=20,
                                                 context=ssl.create_default_context())
                    self.conn.login(self.cfg.smtp_user, self.cfg.smtp_password)
                self.conn.send_message(m)
                return
            except (smtplib.SMTPServerDisconnected, OSError) as e:
                self.conn = None
                if attempt == 2 or (isinstance(e, smtplib.SMTPException)
                                    and not isinstance(e, smtplib.SMTPServerDisconnected)):
                    raise


class FileTransport:
    """Used until a mailbox is set up: writes each email to a file."""
    def __init__(self, folder):
        self.folder = folder
        os.makedirs(folder, mode=0o700, exist_ok=True)

    def send(self, to_addr, subject, body, stop_url=None):
        with open(os.path.join(self.folder, f"{uuid.uuid4().hex}.txt"), "w", encoding="utf-8") as f:
            f.write(f"To: {to_addr}\nSubject: {subject}\n\n{body}")


def deliver(db, transport, now, daily_limit) -> int:
    """Sends what is due. Results are dropped first when the daily limit is near."""
    done = 0
    while True:
        with db.open() as c:
            c.execute("DELETE FROM sent WHERE at < ?", (iso(now - dt.timedelta(hours=24)),))
            c.execute("DELETE FROM outbox WHERE expires < ?", (iso(now),))
            used = c.execute("SELECT count(*) FROM sent").fetchone()[0]
            if used >= daily_limit * 0.9:
                c.execute("DELETE FROM outbox WHERE kind='result'")
            row = c.execute("SELECT * FROM outbox WHERE next_try <= ? ORDER BY priority, id LIMIT 1",
                            (iso(now),)).fetchone()
        if row is None or used >= daily_limit:
            return done
        try:
            transport.send(row["to_addr"], row["subject"], row["body"], row["stop_url"])
        except (OSError, smtplib.SMTPException) as e:
            log.warning("email %s failed: %s", row["id"], type(e).__name__)  # no address in logs
            refused = isinstance(e, smtplib.SMTPRecipientsRefused)
            with db.open() as c:
                if refused or row["tries"] >= 6:
                    c.execute("DELETE FROM outbox WHERE id=?", (row["id"],))
                else:
                    wait = dt.timedelta(seconds=15 * 2 ** row["tries"])
                    c.execute("UPDATE outbox SET tries=tries+1, next_try=? WHERE id=?",
                              (iso(now + wait), row["id"]))
            if not refused:
                return done  # the mail server has a problem: pause instead of hammering it
            continue
        with db.open() as c:
            c.execute("DELETE FROM outbox WHERE id=?", (row["id"],))
            c.execute("INSERT INTO sent VALUES(?)", (iso(now),))
        done += 1
