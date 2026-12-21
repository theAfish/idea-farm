import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

import ideafarm
from init import create


class Fields(unittest.TestCase):
    def test_blank_is_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = create(root / "a")
            b = create(root / "b", "carbon")
            self.assertTrue((b / "lab/ideas/bridge.py").exists())
            c = json.loads((a / "task.json").read_text())
            self.assertEqual(
                [c["goal"], c["metrics"], c["constraints"], c["approved"]], ["", {}, [], False]
            )
            self.assertEqual([p.name for p in (a / "lab/ideas").iterdir()], ["ledger.md"])
            for p in a.rglob("*"):
                if p.is_file():
                    self.assertNotRegex(p.read_text(encoding="utf8").lower(), r"carbon|dpa4|bridge\.py")
            with self.assertRaises(ValueError):
                create(a)
            with self.assertRaises(ValueError):
                create(a / "data/nested")
            with self.assertRaises(ValueError):
                ideafarm.read_fields([a, a])

    def test_rounds_and_resources(self):
        # A failing CPU field frees its slot and never enters the next round.
        fields = {"a": {"gpu": True}, "b": {"gpu": True}, "c": {"gpu": False}}
        lock = threading.Lock()
        rendezvous = threading.Barrier(2, timeout=5)
        events = []

        def execute(name, number):
            with lock:
                events.append(("start", name, number))
            if number == 1 and name in ("a", "c"):
                rendezvous.wait()
            time.sleep(0.01)
            with lock:
                events.append(("end", name, number))
            return int(name == "c")

        self.assertEqual(ideafarm.schedule(fields, 2, 2, execute), {"c"})
        self.assertEqual([e[2] for e in events], [1] * 6 + [2] * 4)
        self.assertNotIn(("start", "c", 2), events)
        for number in (1, 2):
            self.assertLess(events.index(("end", "a", number)), events.index(("start", "b", number)))
