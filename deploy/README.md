# Running the Assistant on the School's Computer

[Hosting decision](../docs/decisions/ADR-004-hosting.md) · [API guide](../apps/api/README.md) · [Verification](../docs/testing/VERIFICATION.md)

**Status:** Rehearsed on the development computer with invented data on 2026-12-28. The [school's computer](../docs/decisions/ADR-004-hosting.md) is the development computer itself. The site has been installed on it since 2026-12-29, with invented data. The read and the backup are off. The firewall is on. The backup disk, the domain, the tunnel, and the monitoring service are not set up, and each needs the owner's approval.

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
- It stays on day and night, and sleep is off. Lock the screen instead of switching it off.
- Someone types the disk password after every start. Nobody has to sign in after that.
- The [firewall](#firewall) is on before the site is public.
- An account `alsafwa` that nobody signs in with, and a PostgreSQL role of the same name that owns the database `al_safwa`. [install.sh](install.sh) creates both.
- The backup disk is mounted at `/mnt/al-safwa-backup` with the option `nofail`, so the computer also starts without it. Create the folder `backups` on the disk while it is mounted. Without the disk the folder is missing, and the backup fails instead of filling the computer's own disk.

| Place | Contents | Who can read it |
|---|---|---|
| `/opt/al-safwa/app` | `apps/api`, and the built page in `apps/client/dist` | Everyone. Only `root` changes it. |
| `/opt/al-safwa/venv` | The Python packages of `apps/api/requirements.txt` | Everyone. Only `root` changes it. |
| `/etc/al-safwa/server.env` | The settings, from [server.env.example](server.env.example) | `root` and the group `alsafwa` |
| `/etc/al-safwa/keys/` | The reader client file and the three keys | Only `alsafwa` |
| `/etc/systemd/system/` | The contents of `deploy/systemd` | Everyone. Only `root` changes it. |

[install.sh](install.sh) creates the three keys and never replaces them. Keep a copy of the `keys` folder away from the computer, in a safe place. Without `backup.key` no backup can be opened, and without the other two the names and messages inside it stay unreadable.

## Install or Update the Services

Build the web client first, and close a local server that uses port 8000. Then run this from the repository:

```bash
sudo bash deploy/install.sh
```

[install.sh](install.sh) creates what is missing: the account, the settings, the keys, and the database. It never replaces them. It then installs the code with the package versions of the project's virtual environment, applies the migrations, and starts the site at <http://localhost:8000>. Run it again after new code. The site is off for a few seconds, and the earlier version stays in `/opt/al-safwa/app.old`.

The settings start with the address of this computer only. For the public address, change `PUBLIC_URL` and `SIGNIN_ORIGINS` in `/etc/al-safwa/server.env`, and restart the site with `sudo systemctl restart al-safwa-web`.

The script does not start the jobs. Start the backup when its disk is connected, and the read when the reader accounts are linked and the owner approved keeping real posts. The read timer also starts a read at once:

```bash
sudo systemctl enable --now al-safwa-backup.timer
sudo systemctl enable --now al-safwa-read.timer
```

Invented records must not stay beside real ones. Before the first real record, delete the trial's database, and let the script create an empty one:

```bash
sudo systemctl stop al-safwa-web
sudo -u postgres dropdb al_safwa
sudo bash deploy/install.sh
```

## Firewall

```bash
sudo bash deploy/firewall.sh
```

[firewall.sh](firewall.sh) turns on Ubuntu's own firewall, also for later starts. It refuses every connection that comes from the network, and leaves the connections that this computer opens, such as the tunnel, the reads, and printing. The one exception is the owner's remote desktop on port 3389, and only through Tailscale. AnyDesk then works through its own servers and no longer directly inside the school's network.

`sudo ufw status verbose` shows the rules, and `journalctl -k --grep 'UFW BLOCK'` shows what was refused. Answers of devices that a program searches for in the network, such as a television for casting, can be refused too.

## Memory

Daily work on the same computer can fill its memory. Linux then closes a program, and `OOMScoreAdjust` in [systemd/al-safwa-web.service](systemd/al-safwa-web.service) makes it choose the site last. PostgreSQL already has the same setting. The site may use 1 GB at most, so a fault in it does not take the memory from everything else. The jobs have no such protection, because a job that is stopped runs again.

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
