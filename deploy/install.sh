#!/usr/bin/env bash
# Installs or updates BladeBuzz on an Ubuntu 24.04 server. Run it again to update; settings and data are kept.
#   sudo bash deploy/install.sh [--mailbox] [web address]
# --mailbox asks for the Gmail address and app password again, to send from another account.
# Without an address, a free one is made from the server's IP address (sslip.io).
set -euo pipefail

APP=/opt/bladebuzz
CONF=/etc/bladebuzz.env
SRC="$(cd "$(dirname "$0")/.." && pwd)"

[ "$(id -u)" = 0 ] || { echo "Please run this with sudo."; exit 1; }

change_mailbox=no
if [ "${1:-}" = --mailbox ]; then change_mailbox=yes; shift; fi

echo "Installing programs. This takes a few minutes."
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
apt-get update -q
apt-get install -yq python3-venv caddy curl openssl

id bladebuzz >/dev/null 2>&1 || useradd --system --home-dir /var/lib/bladebuzz --shell /usr/sbin/nologin bladebuzz
mkdir -p "$APP"
rm -rf "$APP/bladebuzz"
cp -R "$SRC/bladebuzz" "$SRC/requirements.txt" "$APP/"
[ -x "$APP/venv/bin/python" ] || python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install -q -r "$APP/requirements.txt"

# Settings. Only root can read this file.
umask 077
touch "$CONF"
setting() { sed -n "s/^$1=//p" "$CONF" | tail -n 1; }
save() {
  local rest
  rest="$(grep -v "^$1=" "$CONF" || true)"
  printf '%s\n%s=%s\n' "$rest" "$1" "$2" | sed '/^$/d' > "$CONF.new"
  mv "$CONF.new" "$CONF"
}

address="${1:-}"
[ -n "$address" ] || address="$(setting BLADEBUZZ_URL | sed 's,^https://,,')"
if [ -z "$address" ]; then
  ip="$(curl -4fsS --max-time 20 https://checkip.amazonaws.com | tr -d '[:space:]')"
  address="${ip//./-}.sslip.io"
fi
[[ "$address" =~ ^[A-Za-z0-9.-]+$ ]] || { echo "This is not a web address: $address"; exit 1; }
save BLADEBUZZ_URL "https://$address"
save BLADEBUZZ_DATA /var/lib/bladebuzz
save TRUST_PROXY 1
[ -n "$(setting ADMIN_PASSWORD)" ] || save ADMIN_PASSWORD "$(openssl rand -hex 10)"

sender="$(setting SMTP_USER)"
sender="${sender:-bladebuzz.alerts@gmail.com}"
[ "$change_mailbox" = no ] || save SMTP_PASSWORD ""
if [ -z "$(setting SMTP_PASSWORD)" ]; then
  echo
  read -rp "Gmail address to send from (press Enter for $sender): " typed || typed=""
  typed="${typed//[[:space:]]/}"
  sender="${typed:-$sender}"
  [[ "$sender" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || { echo "This is not an email address: $sender"; exit 1; }
fi
save SMTP_USER "$sender"

# Asks Google whether the password works. No email is sent.
check_password() {
  SMTP_USER="$sender" SMTP_PASSWORD="$1" "$APP/venv/bin/python" - <<'PY'
import os, smtplib, sys
try:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as s:
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
except smtplib.SMTPAuthenticationError:
    sys.exit(2)
except (OSError, smtplib.SMTPException):
    sys.exit(3)
PY
}
while [ -z "$(setting SMTP_PASSWORD)" ]; do
  echo
  echo "Paste the 16-letter Google app password for $sender (nothing shows while you paste)."
  echo "Or just press Enter to skip. Emails are then kept on the server and not sent."
  read -rsp "App password: " password || password=""
  echo
  password="${password//[[:space:]]/}"
  [ -n "$password" ] || break
  result=0
  check_password "$password" || result=$?
  case $result in
    0) save SMTP_PASSWORD "$password"; echo "Google accepted the password." ;;
    2) echo "Google did not accept that password. Please try again." ;;
    *) echo "This server could not reach Gmail. The password was not saved."; break ;;
  esac
done
umask 022

install -m 644 "$SRC/deploy/bladebuzz.service" /etc/systemd/system/bladebuzz.service
if [ -s /etc/caddy/Caddyfile ] && [ ! -e /etc/caddy/Caddyfile.before-bladebuzz ]; then
  cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-bladebuzz
fi
printf '%s {\n\tencode gzip\n\treverse_proxy 127.0.0.1:8080\n}\n' "$address" > /etc/caddy/Caddyfile

# Oracle's Ubuntu servers block web visitors with their own firewall rules.
if [ -f /etc/iptables/rules.v4 ] && command -v iptables >/dev/null; then
  for port in 80 443; do
    iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p tcp --dport "$port" -j ACCEPT
  done
  netfilter-persistent save
fi

systemctl daemon-reload
systemctl enable -q bladebuzz caddy
systemctl restart bladebuzz caddy
for _ in $(seq 20); do
  curl -fs -o /dev/null http://127.0.0.1:8080/terms && break
  sleep 1
done
curl -fs -o /dev/null http://127.0.0.1:8080/terms || {
  echo "BladeBuzz did not start. See: sudo journalctl -u bladebuzz -n 50"; exit 1; }

echo
echo "BladeBuzz is running on this server."
echo "Website: https://$address (the first visit can take a minute)"
echo "Admin page: https://$address/admin"
echo "To see the admin password: sudo grep ADMIN_PASSWORD $CONF"
[ -n "$(setting SMTP_PASSWORD)" ] || echo "Emails are NOT being sent yet. Run this again to enter the app password."
