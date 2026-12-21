import json
import tempfile
import unittest
from pathlib import Path

from dashboard import Farm
from runtime import harness


class ManagedProfiles(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.farm = Farm(Path(work.name))
        self.profile = {"kind": "command", "command": ["my-agent", "{prompt}"], "name": "A"}

    def test_saved_defaults_are_copied_outside_the_research_tree(self):
        first = self.farm.new("First")
        self.farm.handle("set-agent", {"profile": self.profile})
        second = self.farm.new("Second")
        self.assertIsNone(self.farm.view(self.farm.field(first))["agent"])
        self.assertEqual(harness.load(self.farm.field(second)), self.profile)
        self.farm.handle("set-agent", {"id": second, "profile": {"kind": "codex", "name": "B"}})
        self.assertEqual(harness.load(self.farm.root), self.profile)
        status = self.farm.view(self.farm.field(second))
        self.assertFalse(status["task"]["approved"])
        self.assertNotIn("command", json.dumps(status))
        self.assertNotIn("agent", status["task"])
        self.assertFalse((self.farm.field(second) / "lab/harness.json").exists())

    def test_profiles_do_not_grant_host_capabilities(self):
        for bad in [
            {"mounts": ["/"]},
            {"env": {"HOME": "/home"}},
            {"provider": "https://host"},
            {"bundle": "../outside"},
            {"network": True},
            {"command": "shell"},
            {"command": ["agent", "--api-key", "value"]},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                harness.validate({**self.profile, **bad})
        with self.assertRaises(ValueError):
            harness.validate({**self.profile, "kind": "codex"})

    def test_active_profile_is_locked_and_unconfigured_auto_fails_closed(self):
        key = self.farm.new("Draft")
        with self.assertRaisesRegex(ValueError, "Agent"):
            self.farm.launch({"ids": [key], "mode": "auto", "parallel": 1, "rounds": 1, "confirm": True})
        self.farm.active[key] = {"state": "running"}
        with self.assertRaises(ValueError):
            self.farm.handle("set-agent", {"id": key, "profile": self.profile})
        self.assertFalse(self.farm.view(self.farm.field(key))["task"]["approved"])
