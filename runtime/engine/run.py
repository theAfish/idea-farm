"""Offline entry point. Only the field owner defines evaluation semantics."""

import argparse
import json
import re
import shutil
from pathlib import Path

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
    if source.is_symlink() or not source.is_dir() or any(f.is_symlink() for f in source.rglob("*")):
        parser.error("Expected a candidate directory without symlinks")
    shutil.copytree(source, candidate)
    protocol = {"task": task, **vars(args)}
    (output / "protocol.json").write_text(json.dumps(protocol, indent=2))
    from evaluate import evaluate

    result = evaluate(candidate, output, task)
    if not isinstance(result, dict) or not isinstance(result.get("metrics"), dict):
        raise TypeError("Evaluator must return an object with metrics")
    missing = task["metrics"].keys() - result["metrics"].keys()
    if missing:
        raise ValueError(f"Missing metrics: {sorted(missing)}")
    report = json.dumps({**result, "protocol": protocol}, allow_nan=False, indent=2)
    tmp = output / "report.tmp"
    tmp.write_text(report)
    tmp.replace(output / "report.json")
    print(report)


if __name__ == "__main__":
    main()
