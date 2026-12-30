"""The optional adapter only replaces verified code in the selected Vault."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "deploy/obsidian-bridge/adapt_folder_limit.py"
spec = importlib.util.spec_from_file_location("adapter", SCRIPT)
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.vault = Path(tmp.name)
        self.root = self.vault / ".obsidian"
        self.plugin = self.root / "plugins" / "folder-limit"
        self.plugin.mkdir(parents=True)
        (self.plugin / "manifest.json").write_text(json.dumps({"id": "folder-limit", "version": "1.0.7"}))
        self.script = self.plugin / "main.js"
        self.script.write_bytes(b"customized")
        self.data = self.plugin / "data.json"
        self.data.write_text('{"limit":11}')

    def test_unknown_code_and_symlinks_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "edited"):
            adapter.install(self.vault)
        self.assertEqual(self.script.read_bytes(), b"customized")
        external = self.vault / "external.js"
        self.script.rename(external)
        self.script.symlink_to(external)
        with self.assertRaisesRegex(ValueError, "symlink"):
            adapter.install(self.vault)
        self.assertFalse((self.root / "literature-radar-backups").exists())

    def test_read_only_check_backup_and_repeated_install(self):
        with patch.object(adapter, "adapt", return_value=b"scoped"):
            self.assertEqual(adapter.install(self.vault, check=True)["status"], "SUPPORTED")
            self.assertFalse((self.root / "literature-radar-backups").exists())
            result = adapter.install(self.vault)
            self.assertEqual(Path(result["backup"]).read_bytes(), b"customized")
            self.assertEqual(self.script.read_bytes(), b"scoped")
            self.assertEqual(adapter.install(self.vault)["status"], "ALREADY_SCOPED")
        self.assertEqual(self.data.read_text(), '{"limit":11}')
        self.assertFalse((self.root / "community-plugins.json").exists())
