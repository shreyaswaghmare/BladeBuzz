# BladeBuzz

Short track heat and lane alerts by email.

A skater, parent or coach picks a competition, types a bib number and gets an email:

- when a heat list is posted: heat, lane and the skaters in the race
- when the heat or lane changes
- about 15 minutes before the race: wear your skates
- after the race: the result and the next round

Everything about them is deleted when the competition ends. The website and the emails are in English and Hindi.

## Run it

Needs Python 3.11 or newer.

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m bladebuzz serve
```

Open http://localhost:8080. Without a mailbox, emails are written to `data/outbox/` so you can try everything.

| Setting | Meaning |
|---|---|
| `BLADEBUZZ_URL` | The public address, used for the stop link in emails |
| `SMTP_USER`, `SMTP_PASSWORD` | The Gmail address and an [app password](https://support.google.com/accounts/answer/185833) |
| `ADMIN_PASSWORD` | Turns on `/admin`, which shows the competition codes to hand out |
| `BLADEBUZZ_DATA` | Folder for the database, `data` by default |
| `DAILY_EMAILS` | Most emails in 24 hours, 450 by default (Gmail stops at about 500) |
| `TRUST_PROXY` | Set to `1` only behind your own HTTPS proxy |

Never put passwords in this repository.

## Test it

```
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

Replay a finished competition as if it were live, following every skater, and check every email:

```
.venv/bin/python -m bladebuzz fetch 1135
.venv/bin/python -m bladebuzz replay 1135
```

The replay invents when each race started and when each list was posted, because the site does not keep that.
Saved pages hold real names, many of them children's. They stay in `replay/`, which git ignores.

## Good to know

- The results site is [shorttracklive.info](https://shorttracklive.info). It is copyrighted and non-commercial. BladeBuzz reads it about as often as a few open browser tabs would. Ask the owner before real use.
- The site prints times only for blocks of races, so the 15 minute alert is an estimate that follows the latest finished race.
- For countries with several time zones, choose the zone on `/admin`.
