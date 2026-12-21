"""Only report what the field measured. Never apply a global ranking."""

import json
from pathlib import Path

for run in sorted(Path("runs").iterdir()):
    path = run / "report.json"
    if not path.is_file():
        print(run.name, "no completed report")
        continue
    try:
        report = json.loads(path.read_text())
        print(run.name, json.dumps(report["metrics"], ensure_ascii=False))
    except (OSError, KeyError, ValueError, TypeError):
        print(run.name, "invalid report")
