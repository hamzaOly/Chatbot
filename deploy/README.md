# Running the Assistant on the School's Computer

[Hosting decision](../docs/decisions/ADR-004-hosting.md) · [API guide](../apps/api/README.md) · [Verification](../docs/testing/VERIFICATION.md)

**Status:** Rehearsed on the development computer with invented data on 2026-12-28. Nothing runs on the school's computer yet, and the domain, the tunnel, and the monitoring service are not set up. Each of these steps needs the owner's approval.

## What Runs

The files are in [systemd/](systemd/). Times are in `Asia/Amman`.

| Service | When | Work | After a failure |
|---|---|---|---|
| `al-safwa-web` | Always | Serves the site, only to the computer itself. | Starts again after 5 seconds, without a limit. |
| `al-safwa-read` | 08:30, 14:30, and 18:05, and 2 minutes after every start of the computer | Reads the Classroom posts. | Tries again after 5 minutes, then more and more slowly, up to every 30 minutes. |
| `al-safwa-backup` | 02:00, or at the next start if the computer was off | Deletes the backups that are 30 days old, and saves a new encrypted one on the backup disk. | Tries again after 5 minutes, then more and more slowly, up to every hour. |
| `al-safwa-cleanup` | After every successful backup | Deletes the records whose [period is over](../apps/api/README.md#delete-records-after-their-retention-period). | Waits for the next backup. |
| `al-safwa-notice@` | After each of the last three | Tells the monitoring service whether the job succeeded. | Nothing. The service notices that the report is missing. |

[systemd/al-safwa-.service.d/common.conf](systemd/al-safwa-.service.d/common.conf) applies to all of them. It sets the account, the settings file, and the protection: a service can change nothing on the disk, except the backup on its own disk.

A read in which some classes cannot be read at all, such as an archived one, is not a failure. The dashboard shows it.

## What the Computer Needs

- Ubuntu 26.04 with its packages for PostgreSQL 18, Python 3.14 with `venv`, and `curl`. `cloudflared` comes from Cloudflare.
- It stands in a locked room, because it holds the records and their keys.
- The firmware starts the computer when the power returns. Sleep is off, and a laptop ignores its closed lid.
- An account `alsafwa` that nobody signs in with, and a PostgreSQL role of the same name that owns the database `al_safwa`.
- The backup disk is mounted at `/mnt/al-safwa-backup` with the option `nofail`, so the computer also starts without it. Create the folder `backups` on the disk while it is mounted. Without the disk the folder is missing, and the backup fails instead of filling the computer's own disk.

| Place | Contents | Who can read it |
|---|---|---|
| `/opt/al-safwa/app` | `apps/api`, and the built page in `apps/client/dist` | Everyone. Only `root` changes it. |
| `/opt/al-safwa/venv` | The Python packages of `apps/api/requirements.txt` | Everyone. Only `root` changes it. |
| `/etc/al-safwa/server.env` | The settings, from [server.env.example](server.env.example) | `root` and the group `alsafwa` |
| `/etc/al-safwa/keys/` | The reader client file and the three keys | Only `alsafwa` |
| `/etc/systemd/system/` | The contents of `deploy/systemd` | Everyone. Only `root` changes it. |

Create each key once with `python -m app.crypto generate-key --path FILE`. Keep a copy of the `keys` folder away from the computer, in a safe place. Without `backup.key` no backup can be opened, and without the other two the names and messages inside it stay unreadable.

## Install or Update the Services

```bash
sudo cp -r deploy/systemd/. /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now al-safwa-web.service al-safwa-read.timer al-safwa-backup.timer
```

The read timer also starts a read at once. Leave it out until the reader accounts are linked and the owner approved keeping real posts.

After new code, apply the database migrations first, and then restart the site with `sudo systemctl restart al-safwa-web`. Replace the page in the [safe order](../docs/decisions/README.md#an-open-page-offers-a-newer-version): first the server, then the new files, and `index.html` last.

## Look at the State

```bash
systemctl status 'al-safwa-*'
systemctl list-timers 'al-safwa-*'
journalctl -u al-safwa-read -n 30
sudo systemctl start --no-block al-safwa-read
```

The last command reads the posts now. The logs hold counts and times, and no names or titles.

To run any other command of the [API guide](../apps/api/README.md) with the same account and settings:

```bash
sudo systemd-run --quiet --pipe --wait --collect --uid=alsafwa --working-directory=/opt/al-safwa/app/apps/api \
  --property=EnvironmentFile=/etc/al-safwa/server.env /opt/al-safwa/venv/bin/python -m app.users list
```

## Restore a Backup

A backup holds the whole database. Restoring one loses everything that was saved after it.

1. Stop the services, so nothing writes while you work:

   ```bash
   sudo systemctl stop al-safwa-web al-safwa-read.timer al-safwa-backup.timer al-safwa-read al-safwa-backup
   ```

2. Keep the current database under another name, and create an empty one:

   ```bash
   sudo -u postgres psql -c 'ALTER DATABASE al_safwa RENAME TO al_safwa_before_restore'
   sudo -u postgres createdb --owner=alsafwa al_safwa
   ```

3. Run `app.backup restore /mnt/al-safwa-backup/backups/FILE` with the command above. It fills only an empty database, and a damaged file or a wrong key changes nothing.
4. Start the services with `sudo systemctl start al-safwa-web al-safwa-read.timer al-safwa-backup.timer`, and look at the site.
5. Delete the old database when it is no longer needed, because it holds the same personal records.

On a new computer, put back the `keys` folder and the settings first.

## Reports to a Monitoring Service

A computer without power or internet cannot report its own failure. An outside service therefore expects the reports and writes to the owner when one says `fail` or does not arrive. `NOTICE_URL` holds its address. A success calls `NOTICE_URL/read`, `/backup`, or `/cleanup`, and a failure adds `/fail`. This is the format of [healthchecks.io](https://healthchecks.io/docs/http_api/) with a ping key. The report has no other content. Without an address nothing is sent.

## Rules for the Public Address

- The tunnel forwards only to port 8000, where `app.client_demo` runs. Never put `app.main` behind it, because it also has the routes that link the reader accounts. Stop the tunnel while accounts are linked.
- `PUBLIC_URL` and `SIGNIN_ORIGINS` hold the public address. The sign-in client in Google needs the same address in its list of origins.
