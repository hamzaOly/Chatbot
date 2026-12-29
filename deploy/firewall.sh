#!/usr/bin/env bash
# Refuse connections from the network to this computer. Run it with sudo, from any folder:
#
#   sudo bash deploy/firewall.sh
#
# The site needs no open port. Only this computer reaches it, and the tunnel connects from the inside.
# Running the script again changes nothing. "sudo ufw disable" turns the firewall off.
set -euo pipefail

fail() { echo "Stopped: $*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || fail "run this with sudo."
command -v ufw > /dev/null || fail "ufw is missing. It is part of Ubuntu."

ufw default deny incoming
ufw default allow outgoing
# The owner's remote desktop, only from the owner's own devices in Tailscale. The school's network cannot reach it.
ufw allow in on tailscale0 to any port 3389 proto tcp comment 'Remote desktop through Tailscale'
# It asks a question only about SSH, which this computer does not have.
ufw --force enable
ufw status verbose
