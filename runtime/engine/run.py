"""Offline entry point. Only the field owner defines evaluation semantics."""

import argparse
import json
import re
import shutil
from pathlib import Path

from boundary import enforce, files

lab = Path("/project/lab")


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", value):
        raise argparse.ArgumentTypeError("Use a short name with letters, digits, - or _")
    return value


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--name", required=True, type=identifier)
    parser.add_argument("--idea", required=True, type=identifier)
    parser.add_argument("--hypothesis", default="")
    args = parser.parse_args()
    task = json.loads(Path("/project/task.json").read_text(encoding="utf8"))
    output = lab / "runs" / args.name
    candidate = output / "candidate"
    source = lab / "ideas" / args.idea
    protocol = {"task": task, **vars(args)}
    (output / "protocol.json").write_text(json.dumps(protocol, indent=2))
    files(source)
    shutil.copytree(source, candidate)
    from evaluate import evaluate

    stage = task.get("stage", {})
    locked = stage.get("locked", False)
    if locked:
        from evaluate import verify

        reference = enforce(lab, candidate, stage)
        if verify(reference, candidate, output, task) is not True:
            raise ValueError("Equivalence check failed")
    result = evaluate(candidate, output, task)
    if locked:
        enforce(lab, candidate, stage)
    if not isinstance(result, dict) or not isinstance(result.get("metrics"), dict):
        raise TypeError("Evaluator must return an object with metrics")
    missing = task["metrics"].keys() - result["metrics"].keys()
    if missing:
        raise ValueError(f"Missing metrics: {sorted(missing)}")
    report = json.dumps(
        {**result, "protocol": protocol, "equivalence_checked": locked}, allow_nan=False, indent=2
    )
    tmp = output / "report.tmp"
    tmp.write_text(report)
    tmp.replace(output / "report.json")
    print(report)


if __name__ == "__main__":
    main()
