# ADR-004: A Computer at the School, Reached Through Cloudflare Tunnel

**Status** Approved on 2026-12-28. The computer, the domain, and the tunnel are not set up yet.

**Decision** One computer at the school runs the server, the database, and the scheduled jobs, and is used for nothing else. Families reach it through Cloudflare Tunnel, which needs no fixed address and no open port at the school. systemd, a part of Ubuntu, starts everything again after a power cut. The [deployment guide](../../deploy/README.md) describes the services.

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

**Consequences**

- The site is off when the power or the internet at the school is off. The computer has to start by itself when the power returns, which is a setting of its firmware.
- Someone at the school is responsible for the computer. The assistant cannot be repaired from outside until remote access is agreed on.
- The computer holds the database and its keys, so a thief would have both. It stands in a locked room. Encrypting its disk with a typed password would keep the site off after every power cut. Whether the computer can unlock itself with its security chip is checked when it is chosen.
- What families send and receive passes through Cloudflare. The privacy policy has to say so before real families use the site.
- A theft or fire would take the computer and the backup disk together. The keys are also kept somewhere else, and so should one of the backups be, within its 30 days.
- The only fixed cost is the domain, about 11 USD a year.

[Architecture](../architecture/SYSTEM_OVERVIEW.md) · [Decision log](README.md)
