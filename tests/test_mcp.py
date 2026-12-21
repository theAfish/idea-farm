import json
import tempfile
import unittest
from pathlib import Path

from dashboard import Farm
from runtime.mcp_server import Field, rpc


class MCP(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.farm = Farm(Path(work.name))
        self.id = self.farm.new("MCP test")
        self.root = self.farm.field(self.id)
        self.config = {"id": self.id, "stage": 1}

    def approve(self):
        self.farm.save(
            self.root,
            {
                **self.config,
                "goal": "Test",
                "title": "One",
                "metrics": [["size", "Count"]],
                "constraints": [],
                "gpu": False,
                "max_jobs": 2,
                "job_seconds": 20,
                "code": "def evaluate(candidate, output, task): return {'metrics':{'size': 1}}",
            },
        )
        with self.assertRaises(ValueError):
            self.farm.handle("mcp", {**self.config, "submit": True})
        config = self.farm.handle("mcp", {**self.config, "submit": True, "confirm": True})
        self.assertEqual(next(iter(config["mcpServers"].values()))["args"][-1], "--allow-submit")
        self.assertFalse(self.farm.active)

    def test_read_only_handshake(self):
        config = self.farm.handle("mcp", self.config)
        self.assertEqual(next(iter(config["mcpServers"].values()))["args"][1:], ["mcp", str(self.root)])
        with self.assertRaises(ValueError):
            Field(self.root, True)
        field = Field(self.root, False)

        def request(method, **params):
            return rpc(field, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})

        self.assertIn("error", request("tools/list"))
        self.assertEqual(
            request("initialize", protocolVersion="2025-06-18")["result"]["protocolVersion"],
            "2025-06-18",
        )
        self.assertIsNone(rpc(field, {"jsonrpc": "2.0", "method": "notifications/initialized"}))
        names = {t["name"] for t in request("tools/list")["result"]["tools"]}
        self.assertEqual(names, {"field_context", "list_runs", "list_files", "read_text"})
        self.assertIn("error", request("tools/call", name="submit_experiment"))
        ctx = request("tools/call", name="field_context")["result"]["structuredContent"]
        self.assertFalse(ctx["task"]["approved"])
        self.assertEqual(ctx["remaining_submissions"], 0)
        for path in [
            "data/../../etc/hosts",
            "/etc/hosts",
            "lab/ideas/../AGENTS.md",
            ".farm/managed",
            "adapters/codex.py",
        ]:
            self.assertTrue(
                request("tools/call", name="read_text", arguments={"path": path})["result"]["isError"]
            )

    def test_submissions_are_serial_and_bounded(self):
        self.approve()
        field = Field(self.root, True)
        field.queue.mkdir()
        with self.assertRaises(ValueError):
            field.call("create_idea", {"idea": "bad", "files": {"../other": "x"}})
        self.assertFalse((field.ideas / "bad").exists())
        args = {"idea": "a", "files": {"src/plan.txt": "test"}}
        field.call("create_idea", args)
        with self.assertRaises(ValueError):
            field.call("create_idea", args)
        self.assertEqual(field.call("submit_experiment", {"run": "r1", "idea": "a"})["state"], "queued")
        self.assertEqual(field.experiment_status("r1")["state"], "pending")
        with self.assertRaises(ValueError):
            field.submit_experiment("r2", "a")
        job = next(field.queue.glob("*.job"))
        self.assertEqual(json.loads(job.read_text())[:4], ["--name", "r1", "--idea", "a"])
        job.with_suffix(".reply").write_text('{"exit":2,"output":"failed"}')
        self.assertEqual(field.experiment_status("r1")["state"], "failed")
        self.assertEqual(field.submit_experiment("r2", "a")["remaining_submissions"], 0)
        with self.assertRaisesRegex(ValueError, "limit"):
            field.submit_experiment("r3", "a")

    def test_stage_boundary_and_live_connection(self):
        self.approve()
        base = self.root / "lab/runs/original"
        candidate = base / "candidate"
        candidate.mkdir(parents=True)
        (base / "report.json").write_text('{"metrics":{"size":1}}')
        (candidate / "fixed").write_bytes(b"original")
        (candidate / "editable").write_text("before")
        stage = {
            "stage": 1,
            "title": "Next",
            "base": "original",
            "locked": True,
            "editable": ["editable"],
            "inherit": True,
        }
        marker = self.root / ".farm/mcp.active"
        marker.touch()
        with self.assertRaisesRegex(ValueError, "MCP"):
            self.farm.advance(self.root, stage)
        marker.unlink()
        self.farm.advance(self.root, stage)
        task = self.root / "task.json"
        task.write_text(json.dumps({**json.loads(task.read_text()), "approved": True}))
        field = Field(self.root, True)
        with self.assertRaises(ValueError):
            field.create_idea("a", {"fixed": "change"})
        field.create_idea("a", {"editable": "after"})
        self.assertEqual((field.ideas / "a/fixed").read_bytes(), b"original")
        self.assertEqual((field.ideas / "a/editable").read_text(), "after")
        self.assertEqual((candidate / "editable").read_text(), "before")
