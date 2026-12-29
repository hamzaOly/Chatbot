import os
import re
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from unittest import TestCase

from app.posts import READ_TIMES
from app.sync import exit_code

DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
UNITS = DEPLOY / "systemd"


def values(path, key):
    return [line.partition("=")[2] for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(f"{key}=")]


class ServiceFileTests(TestCase):
    """The service files must agree with the app that they start."""

    def test_the_posts_are_read_at_the_times_that_the_answers_expect(self):
        self.assertEqual(values(UNITS / "al-safwa-read.timer", "OnCalendar"),
                         [f"*-*-* {at:%H:%M} Asia/Amman" for at in READ_TIMES])

    def test_the_site_is_the_web_app_and_only_this_computer_reaches_it(self):
        command, = values(UNITS / "al-safwa-web.service", "ExecStart")
        self.assertIn(" uvicorn app.client_demo:app_from_environment --factory --host 127.0.0.1 ", command)

    def test_the_site_starts_without_the_file_of_the_reader_accounts(self):
        result = subprocess.run(
            [sys.executable, "-c", "import app.client_demo"], cwd=DEPLOY.parent / "apps" / "api", capture_output=True,
            env={**os.environ, "SIGNIN_CLIENT_ID": "fake-client-id", "READER_OAUTH_CLIENT_FILE": "/missing.json"},
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode()[-300:])

    def test_every_job_starts_an_existing_command_and_reports_its_result(self):
        for job, module in (("read", "app.sync"), ("backup", "app.backup"), ("cleanup", "app.retention")):
            with self.subTest(job=job):
                unit = UNITS / f"al-safwa-{job}.service"
                self.assertRegex(values(unit, "ExecStart")[0], rf" -m {re.escape(module)}( |$)")
                self.assertIsNotNone(find_spec(module))
                self.assertIn(f"al-safwa-notice@{job}.service", values(unit, "OnSuccess")[0].split())
                self.assertEqual(values(unit, "OnFailure"), [f"al-safwa-notice@{job}-fail.service"])

    def test_a_class_that_cannot_be_read_at_all_is_not_a_failure(self):
        archived = exit_code("partial", {"accounts": {}, "classes": {"read": 1, "unread_by_reason": {"not_found": 1}}})
        self.assertEqual(values(UNITS / "al-safwa-read.service", "SuccessExitStatus"), [str(archived)])

    def test_old_records_are_deleted_only_after_a_backup(self):
        starters = [path for path in UNITS.iterdir() if path.is_file() and "al-safwa-cleanup." in path.read_text("utf-8")]
        self.assertEqual([path.name for path in starters], ["al-safwa-backup.service"])
        self.assertIn("al-safwa-cleanup.service", values(starters[0], "OnSuccess")[0].split())

    def test_every_service_gets_the_shared_account_and_protection(self):
        shared = UNITS / "al-safwa-.service.d" / "common.conf"
        self.assertEqual((values(shared, "User"), values(shared, "ProtectSystem")), (["alsafwa"], ["strict"]))
        for path in UNITS.glob("*.service"):
            self.assertTrue(path.name.startswith("al-safwa-"), path.name)
            self.assertEqual(values(path, "User"), [])

    def test_a_full_memory_closes_other_programs_before_the_site(self):
        site = UNITS / "al-safwa-web.service"
        self.assertEqual((values(site, "OOMScoreAdjust"), values(site, "MemoryMax")), (["-900"], ["1G"]))
        for path in UNITS.rglob("*"):
            if path.is_file() and path != site:
                self.assertEqual(values(path, "OOMScoreAdjust"), [], path.name)

    def test_the_example_settings_hold_no_key(self):
        settings = dict(re.findall(r"^(\w+)=(.*)$", (DEPLOY / "server.env.example").read_text(encoding="utf-8"), re.M))
        for name in ("READER_TOKEN_KEY", "NAME_LOOKUP_KEY", "BACKUP_KEY"):
            self.assertNotIn(name, settings)
            self.assertTrue(settings[f"{name}_FILE"].startswith("/etc/al-safwa/keys/"))
        self.assertEqual((settings["SIGNIN_CLIENT_ID"], settings["NOTICE_URL"]), ("", ""))


class InstallScriptTests(TestCase):
    """The script changes the computer, so only its text is checked here."""

    script = (DEPLOY / "install.sh").read_text(encoding="utf-8")

    def test_the_script_is_valid_and_refuses_to_run_without_sudo(self):
        checked = subprocess.run(["bash", "-n", DEPLOY / "install.sh"], capture_output=True)
        self.assertEqual((checked.returncode, checked.stderr), (0, b""))
        self.assertLess(self.script.index("$EUID -eq 0"), self.script.index("useradd"))

    def test_only_the_site_is_started(self):
        started = re.findall(r"^\s*systemctl (?:enable|start|restart)\b.*$", self.script, re.M)
        self.assertEqual(started, ["systemctl enable --quiet --now al-safwa-web.service"])

    def test_the_script_creates_the_keys_that_the_settings_name(self):
        named = re.findall(r"^\w+_KEY_FILE=/etc/al-safwa/keys/([\w-]+)\.key$",
                           (DEPLOY / "server.env.example").read_text(encoding="utf-8"), re.M)
        created, = re.findall(r"^for name in (.+); do$", self.script, re.M)
        self.assertEqual((sorted(created.split()), len(named)), (sorted(named), 3))


class FirewallScriptTests(TestCase):
    """The script changes the computer, so only its text is checked here."""

    script = (DEPLOY / "firewall.sh").read_text(encoding="utf-8")

    def test_the_script_is_valid_and_refuses_to_run_without_sudo(self):
        checked = subprocess.run(["bash", "-n", DEPLOY / "firewall.sh"], capture_output=True)
        self.assertEqual((checked.returncode, checked.stderr), (0, b""))
        self.assertLess(self.script.index("$EUID -eq 0"), self.script.index("ufw default"))

    def test_only_the_remote_desktop_through_tailscale_is_allowed(self):
        self.assertIn("\nufw default deny incoming\n", self.script)
        allowed = re.findall(r"^ufw (?:allow|limit|route)\b.*$", self.script, re.M)
        self.assertEqual([rule.partition(" comment ")[0] for rule in allowed],
                         ["ufw allow in on tailscale0 to any port 3389 proto tcp"])
