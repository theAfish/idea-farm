import io
import json
import tempfile
import unittest
from pathlib import Path

from dashboard import Farm, ready
from runtime.engine.boundary import enforce


class Stages(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.farm = Farm(Path(work.name))
        self.key = self.farm.new("Research")
        self.field = self.farm.field(self.key)

    def test_inputs_and_protocol_are_field_scoped(self):
        data = b"test"
        for kind in ("data", "references"):
            self.farm.upload(self.key, kind, "note", 1, io.BytesIO(data), len(data))
            with self.assertRaises(ValueError):
                self.farm.upload(self.key, kind, "note", 1, io.BytesIO(data), len(data))
            with self.assertRaises(ValueError):
                self.farm.attachment(self.field, kind, "../outside")
        self.assertEqual(len(self.farm.snapshot()["fields"][0]["files"]), 2)
        with self.assertRaises(ValueError):
            self.farm.field("history")
        with self.assertRaises(ValueError):
            self.farm.launch(
                {"ids": [self.key], "mode": "auto", "rounds": 1, "parallel": 1, "confirm": True}
            )

    def test_pinned_source_and_stage_history(self):
        config = self.field / "task.json"
        original = json.loads(config.read_text(encoding="utf8"))
        original.update(goal="Initial", metrics={"score": "defined by field"}, approved=True)
        config.write_text(json.dumps(original))
        lab = self.field / "lab"
        base = lab / "runs/base/candidate"
        base.mkdir(parents=True)
        for name in ("fixed", "editable"):
            (base / name).write_text("v1")
        (base.parent / "report.json").write_text('{"metrics":{"score":1}}')
        self.farm.advance(
            self.field,
            {
                "stage": 1,
                "title": "Next",
                "goal": "Updated",
                "base": "base",
                "editable": ["editable"],
                "locked": True,
                "inherit": True,
            },
        )
        task = json.loads(config.read_text(encoding="utf8"))
        self.assertFalse(task["approved"])
        self.assertEqual(self.farm.view(self.field)["stages"][0]["goal"], "Initial")
        with self.assertRaises(ValueError):
            ready(task, "def evaluate(*args): pass")
        attempt = lab / "ideas/trial"
        attempt.mkdir()
        (attempt / "fixed").write_text("v1")
        (attempt / "editable").write_text("v2")
        self.assertEqual(enforce(lab, attempt, task["stage"]), base)
        (attempt / "fixed").write_text("v2")
        with self.assertRaisesRegex(ValueError, "Frozen file"):
            enforce(lab, attempt, task["stage"])
        (attempt / "additional").write_text("v3")
        with self.assertRaisesRegex(ValueError, "File set"):
            enforce(lab, attempt, task["stage"])
