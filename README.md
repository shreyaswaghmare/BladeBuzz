# BladeBuzz

Short track heat and lane alerts by email.

Pick a competition, type a bib number, check the name and verify your email address. Anyone can follow any number
of athletes. For each athlete you get an email:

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
| `ADMIN_PASSWORD` | Turns on `/admin`, to set time zones and see how many emails were sent |
| `BLADEBUZZ_DATA` | Folder for the database, `data` by default |
| `DAILY_EMAILS` | Most emails in 24 hours, 450 by default (Gmail stops at about 500) |
| `TRUST_PROXY` | Set to `1` only behind your own HTTPS proxy |

Never put passwords in this repository.

## Put it on a server

For an Ubuntu 24.04 server, such as Oracle Cloud's Always Free one:

1. In the cloud console, allow visitors on TCP ports 80 and 443.
2. Turn on 2-Step Verification for the Gmail account that sends the emails and make an [app password](https://myaccount.google.com/apppasswords).
3. On the server, run:

```
git clone https://github.com/shreyaswaghmare/BladeBuzz
sudo bash BladeBuzz/deploy/install.sh
```

It asks for the Gmail address and its app password, sets up HTTPS and restarts BladeBuzz if it stops. Without a web address of your own, it
uses a free one made from the server's IP address. To use your own, add it at the end of the last command.

To update, run `git -C BladeBuzz pull` and the last command again. Settings and data are kept.
To send from another Gmail account, run `sudo bash BladeBuzz/deploy/install.sh --mailbox`.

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
- The site prints times only for blocks of races, so the 15 minute alert is an estimate that follows the latest finished race.
- For countries with several time zones, choose the zone on `/admin`.

## Test bed

`python testbed/build.py` records every screen and email from the app, with invented names, into `testbed/out/`. Serve
that folder to click through the sign-up of an adult, an athlete under 18, a parent, a coach and a follower on a
phone, tablet and desktop. Run it again after changing a screen or an email.
