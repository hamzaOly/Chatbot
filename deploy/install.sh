#!/usr/bin/env bash
# Install or update the assistant on this computer. Run it with sudo, from any folder:
#
#   sudo bash deploy/install.sh
#
# It creates the account, the database, the keys, and the settings if they are missing, and never replaces them.
# It then installs the app and the service files, and starts only the site. The reads and the backups stay as
# they are, because they need the reader accounts, a backup disk, and the owner's approval.
set -euo pipefail
umask 022

fail() { echo "Stopped: $*" >&2; exit 1; }
step() { echo "- $*"; }

[[ $EUID -eq 0 ]] || fail "run this with sudo."
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
owner="${SUDO_USER:-}"
[[ -n $owner && $owner != root ]] || fail "run this with sudo from your own account, because it reads your sign-in client ID."
owner_home="$(getent passwd "$owner" | cut -d: -f6)"
# The commands below run as other accounts, which cannot enter the owner's folders.
cd /

root=/opt/al-safwa
settings=/etc/al-safwa/server.env
keys=/etc/al-safwa/keys
site=http://localhost:8000

# Check everything that can be missing before anything changes.
[[ -f $repo/apps/client/dist/index.html ]] || fail "the web client is not built. Run npm run build in apps/client first."
[[ -x $repo/.venv/bin/python ]] || fail "the project's virtual environment is missing. The tested package versions come from it."
systemctl is-active --quiet postgresql || fail "PostgreSQL is not running."
if ! systemctl is-active --quiet al-safwa-web && [[ -n $(ss -ltnH 'sport = :8000') ]]; then
  fail "another program uses port 8000. Close the local server first."
fi
if [[ ! -f $settings ]]; then
  client_id="$(tr -d '[:space:]' < "$owner_home/.config/al-safwa/signin-client-id")" || fail "the sign-in client ID is missing."
  [[ $client_id =~ ^[0-9a-z-]+\.apps\.googleusercontent\.com$ ]] || fail "the sign-in client ID is not valid."
fi

postgres() { runuser -u postgres -- psql -d postgres -AtqX -v ON_ERROR_STOP=1 -c "$1"; }

# Run a command of the new code with the account and the settings of the services.
# Without /dev/null it would take what is typed in the terminal for the next command.
as_service() {
  systemd-run --quiet --pipe --wait --collect --uid=alsafwa --working-directory="$root/app.new/apps/api" \
    --property=EnvironmentFile="$settings" "$root/venv/bin/python" "$@" < /dev/null
}

step "Account"
getent passwd alsafwa > /dev/null \
  || useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin alsafwa

step "App and packages (needs the internet)"
rm -rf "$root/app.new"
install -d "$root" "$root/app.new/apps/api" "$root/app.new/apps/client"
cp -r "$repo/apps/api/app" "$repo/apps/api/alembic" "$repo/apps/api/alembic.ini" "$repo/apps/api/requirements.txt" "$root/app.new/apps/api/"
cp -r "$repo/apps/client/dist" "$root/app.new/apps/client/"
find "$root/app.new" -name __pycache__ -prune -exec rm -rf {} +
chown -R root:root "$root/app.new"
chmod -R u=rwX,go=rX "$root/app.new"
[[ -x $root/venv/bin/python ]] || python3 -m venv "$root/venv"
# The same versions that the tests ran with.
runuser -u "$owner" -- "$repo/.venv/bin/python" -m pip freeze > "$root/tested-versions.txt"
"$root/venv/bin/python" -m pip install --quiet --disable-pip-version-check --only-binary=:all: \
  -r "$root/app.new/apps/api/requirements.txt" -c "$root/tested-versions.txt"

step "Settings and keys"
install -d -o root -g alsafwa -m 750 /etc/al-safwa
install -d -o alsafwa -g alsafwa -m 700 "$keys"
if [[ ! -f $settings ]]; then
  # The address of this computer only, until the domain and the tunnel are set up.
  sed -e "s|^PUBLIC_URL=.*|PUBLIC_URL=$site|" -e "s|^SIGNIN_ORIGINS=.*|SIGNIN_ORIGINS=$site|" \
    -e "s|^SIGNIN_CLIENT_ID=.*|SIGNIN_CLIENT_ID=$client_id|" "$repo/deploy/server.env.example" > "$settings.new"
  chown root:alsafwa "$settings.new"
  chmod 640 "$settings.new"
  mv "$settings.new" "$settings"
fi
database="$(postgres "SELECT 1 FROM pg_database WHERE datname = 'al_safwa'")"
for name in reader-token name-lookup backup; do
  [[ -e $keys/$name.key ]] && continue
  # A new key cannot open the names and messages that are already stored.
  [[ -z $database ]] || fail "the key $name.key is missing, but the database exists. Put the key back from its copy."
  as_service -m app.crypto generate-key --path "$keys/$name.key" > /dev/null
done

step "Database"
[[ -n $(postgres "SELECT 1 FROM pg_roles WHERE rolname = 'alsafwa'") ]] || postgres "CREATE ROLE alsafwa LOGIN"
[[ -n $database ]] || postgres "CREATE DATABASE al_safwa OWNER alsafwa"
as_service -m alembic upgrade head

step "Services"
if systemctl is-active --quiet al-safwa-web; then
  systemctl stop al-safwa-web
fi
# The site is stopped, so nobody gets the old code together with the new page.
rm -rf "$root/app.old"
[[ ! -d $root/app ]] || mv "$root/app" "$root/app.old"
mv "$root/app.new" "$root/app"
cp -r "$repo/deploy/systemd/." /etc/systemd/system/
systemctl daemon-reload
systemctl enable --quiet --now al-safwa-web.service

for _ in {1..60}; do
  if curl --silent --fail --output /dev/null "$site/client-config"; then
    echo "The site is running at $site"
    exit 0
  fi
  sleep 0.5
done
journalctl -u al-safwa-web -n 20 --no-pager >&2
fail "the site does not answer. The version before this one is in $root/app.old."
