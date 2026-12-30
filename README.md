# BladeBuzz

Short track heat and lane alerts by email.

An athlete picks a competition, types a bib number and signs in with an email code. They get an athlete code for
that competition, on their profile page and in every email. A parent or coach needs that code to follow them.
At most 3 email addresses get one athlete's alerts, including the athlete's own.

Everyone gets an email:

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
| `ADMIN_PASSWORD` | Turns on `/admin`, to set a time zone or reset an athlete |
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

- The results sites are [shorttracklive.info](https://shorttracklive.info) and [shorttrackonline.info](https://shorttrackonline.info). BladeBuzz reads them about as often as a few open browser tabs would. Ask the owners before real use.
- shorttrackonline.info shows no ages, so the athlete's birth year is asked there. It is not stored.
- Relay teams get no alerts yet.
- Athlete codes are created automatically and nobody checks who signs in. Later they are to be validated with the state or national association.
- The site prints times only for blocks of races, so the 15 minute alert is an estimate that follows the latest finished race.
- For countries with several time zones, choose the zone on `/admin`.
