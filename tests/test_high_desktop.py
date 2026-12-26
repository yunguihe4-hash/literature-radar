"""Fictional scheduled HIGH alerts, with no live desktop or network access."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from literature_radar.cli import main, _weekly_exit_code
from literature_radar.delivery.notifiers import DesktopNotifier, DesktopUnavailable, desktop_body
from literature_radar.delivery.obsidian import create_dedicated_vault
from literature_radar.topics.manager import initialize
from literature_radar.workflow.state import read_state
from literature_radar.workflow.weekly import activate_weekly
from literature_radar.workflow.weekly_scheduler import run_scheduled
from tests.test_stage37_39_workflow import NOW, RichProvider, intake, record


def response(code=0, stdout="71\n", stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


class HighDesktopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "test.sqlite3"
        self.config = self.root / "config"
        self.providers = {}
        self.enterContext(patch("literature_radar.delivery.notifiers.shutil.which",
                                return_value="notify-send"))
        self.send = self.enterContext(patch("literature_radar.delivery.notifiers.subprocess.run",
                                            return_value=response()))

    def topic(self, name="fictional-alpha", channel="desktop"):
        path = initialize(self.config, dict(intake(name), notification=channel))
        activate_weekly(path, skip_bootstrap=True, reason="fictional test")
        self.providers[name] = {key: RichProvider(key, [[record()]])
                                for key in ("openalex", "crossref")}
        return path

    def scheduled(self, **kwargs):
        return run_scheduled(self.config, self.db, self.root / "output", now=NOW,
                             providers_by_topic=self.providers, provider_names=["openalex", "crossref"],
                             **kwargs)

    def rows(self):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute("SELECT channel,status,attempts,last_error FROM notification_outbox "
                              "ORDER BY channel").fetchall()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux CLI default")
    def test_new_cli_topic_default_and_explicit_opt_out(self):
        for name, expected in (("fictional-auto", "desktop"), ("fictional-off", "none")):
            path = self.root / "intake.json"
            path.write_text(json.dumps(intake(name)))
            options = ["--notification", "none"] if expected == "none" else []
            self.assertEqual(main(["topic", "init", "--config-root", str(self.config),
                                   "--input", str(path), *options]), 0)
            delivery = json.loads((self.config / name / "delivery.json").read_text())
            self.assertEqual(delivery["notification"]["provider"], expected)

    def test_scheduled_per_topic_multiple_sources_and_not_due(self):
        self.topic()
        self.topic("fictional-beta")
        self.topic("fictional-disabled", "none")
        result = self.scheduled()
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.rows(), [("desktop", "SENT", 1, None)] * 2)
        for topic in result["topics"]:
            self.assertEqual(topic["runs"][0]["notification"]["eligible_high_count"], 1)
        command = self.send.call_args.args[0]
        self.assertEqual(command[-2], "Literature Radar | HIGH 新文献")
        for field in ("Fictional Signal Study", record()["title"], "Journal " + record()["journal"]):
            self.assertIn(field, command[-1])
        self.assertNotIn(record()["abstract"], command[-1])
        self.assertTrue(all(t["status"] == "NOT_DUE" for t in self.scheduled()["topics"]))
        self.assertEqual(self.send.call_count, 2)

    def test_partial_checkpoint_and_no_replay(self):
        path = self.topic()
        self.providers[path.name]["crossref"].fail_at = 0
        result = self.scheduled()
        run = result["topics"][0]["runs"][0]
        self.assertEqual(run["status"], "PARTIAL_SUCCESS")
        self.assertEqual(run["notification"]["channels"]["desktop"]["notification_ids"], [71])
        self.assertEqual(self.rows(), [("desktop", "SENT", 1, None)])
        self.scheduled()
        self.assertEqual(self.send.call_count, 1)

    def test_test_command_uses_only_the_fixed_test_message(self):
        self.assertEqual(main(["test-desktop"]), 0)
        self.assertEqual(self.send.call_args.args[0][-2:], [
            "Literature Radar | HIGH 通知测试", "HIGH 文献桌面通知功能验证\n此为测试消息，无需处理"])
        self.assertFalse(self.db.exists())

    def test_preview(self):
        self.topic()
        self.scheduled(notification_preview=True)
        self.assertEqual(self.rows(), [])
        self.send.assert_not_called()

    def test_non_high_and_minimum_fallback(self):
        for mode in ("MEDIUM", "LOW", "fallback"):
            with self.subTest(mode=mode):
                name = "fictional-" + mode.lower()
                self.topic(name)
                with patch("literature_radar.workflow.weekly._weekly_priority",
                           return_value="HIGH" if mode == "fallback" else mode), \
                     patch("literature_radar.workflow.weekly._weekly_scientific_qualification",
                           return_value=(mode != "fallback", "fixture")):
                    self.scheduled()
                report = json.loads((self.root / "output" / name / "weekly-report.json").read_text())
                self.assertEqual(report["recommended"][0]["priority"], "LOW" if mode == "fallback" else mode)
                self.assertEqual(self.rows(), [])
        self.send.assert_not_called()

    def test_outage_does_not_replay_scan_or_inbox(self):
        path = self.topic()
        parent = self.root / "vaults"
        parent.mkdir()
        create_dedicated_vault(parent, config=self.config / "obsidian.json",
                               topic_ids=(path.name,), registered=[])
        self.send.return_value = response(1, "", "org.freedesktop.DBus.Error.ServiceUnknown")
        with patch("literature_radar.delivery.engine.time.sleep") as sleep:
            result = self.scheduled()
        self.assertEqual(self.send.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(result["topics"][0]["status"], "NOTIFICATION_FAILED")
        self.assertEqual(_weekly_exit_code(result, "run-scheduled"), 3)
        self.assertIsNone(read_state(path)["active_weekly_window"])
        self.assertEqual(self.rows()[0][:3], ("desktop", "FAILED", 3))
        self.assertIn("D-Bus", self.rows()[0][3])
        self.assertEqual(self.rows()[1], ("obsidian", "SENT", 1, None))
        self.assertEqual(self.scheduled()["topics"][0]["status"], "NOT_DUE")
        self.assertEqual(self.send.call_count, 3)

    def test_transient_recovery_and_missing_session_address(self):
        self.topic()
        self.send.side_effect = [response(1, "", "Connection refused"), response()]
        with patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": "", "XDG_RUNTIME_DIR": str(self.root)}), \
             patch.object(Path, "is_socket", return_value=True), patch("time.sleep"):
            self.scheduled()
        self.assertEqual(self.rows(), [("desktop", "SENT", 2, None)])
        self.assertEqual(self.send.call_args.kwargs["env"]["DBUS_SESSION_BUS_ADDRESS"],
                         "unix:path=" + str(self.root / "bus"))

    def test_unknown_receipt_is_not_success_or_immediately_retried(self):
        self.topic()
        self.send.return_value = response(stdout="0")
        self.scheduled()
        self.assertEqual(self.rows()[0][:3], ("desktop", "FAILED", 1))
        self.assertIn("receipt unknown", self.rows()[0][3])

    def test_markup_paths_and_non_high_payload(self):
        body = desktop_body({"topic_name": "A & B", "paper": {"title": "<b>" + "x" * 300},
                             "desktop_reason": "NOT_VERIFIED", "journal": str(self.root / "file")})
        self.assertTrue(body.startswith("A &amp; B\n&lt;b&gt;"))
        self.assertTrue(body.endswith("…"))
        self.assertLess(len(body), 140)
        for level in ("MEDIUM", "LOW"):
            with self.assertRaises(DesktopUnavailable):
                DesktopNotifier().send({"priority": level}, "fixture")
        self.send.assert_not_called()
