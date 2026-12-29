# ADR-004: A Computer at the School, Reached Through Cloudflare Tunnel

**Status** Approved on 2026-12-28. On 2026-12-29 the owner chose the computer: the one that is also used for development and daily work. The site was installed on it the same day, with invented data. The backup disk, the domain, and the tunnel are not set up yet.

**Decision** One computer at the school runs the server, the database, and the scheduled jobs. It is also used for daily work. Families reach it through Cloudflare Tunnel, which needs no fixed address and no open port at the school. systemd, a part of Ubuntu, starts everything again after a power cut. The [deployment guide](../../deploy/README.md) describes the services.

**Context** Families need a public address, the posts are read three times a day, and records are kept for fixed periods. The published privacy policy says that Classroom content is stored on the school's server. The server needs about 120 MB of memory, and the database with every post of a term took 70 MB on the disk.

**Alternatives** Prices were checked on 2026-12-28.

| Option | Price | Finding |
|---|---|---|
| Render, Frankfurt | About 15.30 USD a month | Managed, but the database can be restored only for the last 3 days. |
| DigitalOcean, Frankfurt | 7.80 USD a month for 1 GB of memory with daily backups | The same maintenance as the school's computer, with a reliable connection. |
| A provider in Jordan (ISTQ JO) | About 12.60 JOD a month with backups and tax | Every plan was out of stock. |
| Oracle Cloud, always free | 0 | An idle server may be taken back. |
| A fixed address from the school's internet provider, without Cloudflare | Not asked | No other company sees the traffic, but the school has to open and protect a port of its network. |

A server abroad also needs a legal check, because the records name children.

A separate computer with a security chip was recommended for the service, because it could start without a typed password and daily work could not disturb it. The owner decided against it.

**Consequences**

- The site is off when the power or the internet at the school is off. The computer therefore stays on day and night, also after school, when most families ask. Its screen is locked instead. In the 33 days before 2026-12-29 it was switched off after school four times, and stopped suddenly six times for an unknown reason.
- Someone at the school is responsible for the computer. The assistant cannot be repaired from outside until remote access is agreed on.
- The computer holds the database and its keys, so a thief would have both. Its disk is encrypted, and the password is typed at every start, because the computer has no security chip. After a power cut the site stays off until someone types it. A battery (UPS) would bridge short cuts. Leaving the password on a USB stick in the computer was rejected, because a thief would take both.
- Daily work can fill the memory, which happened on three days in 30 days. Linux then closes other programs before the site.
- Whoever uses the computer with administrator rights can read the records and their keys. The firewall refuses every connection from the school's network. The owner's remote desktop works only from the owner's own devices, through Tailscale.
- What families send and receive passes through Cloudflare. The privacy policy has to say so before real families use the site.
- A theft or fire would take the computer and the backup disk together. The keys are also kept somewhere else, and so should one of the backups be, within its 30 days.
- The only fixed cost is the domain, about 11 USD a year.

[Architecture](../architecture/SYSTEM_OVERVIEW.md) · [Decision log](README.md)
