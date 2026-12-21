"""Create fields and run bounded rounds on one host, with no shared research context."""

import argparse
import json
import os
import subprocess
import sys
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import init


def positive(text):
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("Expected a positive count")
    return n


def read_fields(paths):
    fields = {}
    for raw in paths:
        folder = raw.resolve(strict=True)
        if any(p == folder or folder in p.parents or p in folder.parents for p in fields):
            raise ValueError(f"Duplicate or nested field: {folder}")
        if not (folder / "launch.sh").is_file():
            raise ValueError(f"Not a field: {folder}")
        config = json.loads((folder / "task.json").read_text(encoding="utf8"))
        if type(config.get("gpu")) is not bool:
            raise ValueError(f"Invalid gpu setting: {folder}")
        fields[folder] = config
    return fields


def launch(folder, args, log=None):
    cmd = ["bash", "./launch.sh", *args]
    if os.name == "nt":
        cmd = ["wsl.exe", "-d", "Ubuntu", "--", *cmd]
    return subprocess.run(
        cmd, cwd=folder, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, check=False
    ).returncode


def schedule(fields, rounds, parallel, execute):
    """Barrier between rounds. A failed field sits out the remaining rounds."""
    failed = set()
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        for number in range(1, rounds + 1):
            pending = [f for f in fields if f not in failed]
            active = {}
            while pending or active:
                gpu_busy = any(fields[f]["gpu"] for f in active.values())
                for folder in pending.copy():
                    if len(active) >= parallel:
                        break
                    if gpu_busy and fields[folder]["gpu"]:
                        continue
                    pending.remove(folder)
                    gpu_busy |= fields[folder]["gpu"]
                    active[pool.submit(execute, folder, number)] = folder
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for job in done:
                    folder = active.pop(job)
                    try:
                        code = job.result()
                    except OSError as exc:
                        print(folder, exc, file=sys.stderr)
                        code = 1
                    if code:
                        failed.add(folder)
    return failed


def batch(opts, fields):
    batch_id = uuid.uuid4().hex[:12]
    if opts.mode != "doctor":
        drafts = [str(f) for f, c in fields.items() if c.get("approved") is not True]
        if drafts:
            raise ValueError("Draft fields cannot run: " + ", ".join(drafts))
    if (opts.mode == "test-queue") != bool(opts.idea):
        raise ValueError("Use --idea NAME exactly with --mode test-queue")

    def execute(folder, number):
        label = f"b{number:02d}-{batch_id}"
        path = folder / ".farm" / (label + ".log")
        path.parent.mkdir(exist_ok=True)
        args = [opts.mode]
        if opts.mode == "test-queue":
            args += ["--name", label, "--idea", opts.idea]
        if opts.mode == "auto":
            args += [
                (
                    f"Round {number}/{opts.rounds}. Read the field protocol and prior evidence. "
                    f"Use unique run names starting with {label}-. Update ideas/ledger.md before stopping."
                )
            ]
        print(f"[{number}/{opts.rounds}] start {folder} -> {path}", flush=True)
        with path.open("xb") as log:
            code = launch(folder, args, log)
        print(f"[{number}/{opts.rounds}] exit={code} {folder}", flush=True)
        return code

    failed = schedule(fields, opts.rounds, opts.parallel, execute)
    if failed:
        print("Stopped fields:", *sorted(failed), file=sys.stderr)
    return int(bool(failed))


def serve(folder, writable):
    # Keep stdin/stdout dedicated to MCP. The trusted broker runs from the
    # installed checkout, so fields created before MCP can use their old engine.
    folder = folder.resolve(strict=True)
    if not (folder / "task.json").is_file():
        raise ValueError(f"Not a field: {folder}")
    entry = str(init.ROOT / "runtime/dispatch.py")
    args = ["mcp"] + (["--allow-submit"] if writable else [])
    python = ["/usr/bin/python3", "-I", "-B"]
    if os.name == "nt":
        wsl = ["wsl.exe", "-d", "Ubuntu", "--exec"]
        entry = (
            subprocess.check_output(
                wsl + ["wslpath", "-u", Path(entry).as_posix()], stdin=subprocess.DEVNULL
            )
            .decode()
            .strip()
        )
        return subprocess.call(wsl + python + [entry, *args], cwd=folder)
    os.chdir(folder)
    os.execv(python[0], python + [entry, *args])


def main():
    p = argparse.ArgumentParser(prog="ideafarm", description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    init.arguments(commands.add_parser("new", help="Create an independent draft field"))
    mcp = commands.add_parser("mcp", help="Serve one field to a local MCP client over stdio")
    mcp.add_argument("field", type=Path)
    mcp.add_argument(
        "--allow-submit",
        action="store_true",
        help="Enable proposals, submissions and notes in an approved field",
    )
    status = commands.add_parser("status", help="Show field state and completed reports")
    status.add_argument("fields", nargs="+", type=Path)
    run = commands.add_parser("batch", help="Run one or more fields in rounds")
    run.add_argument("fields", nargs="+", type=Path)
    run.add_argument("--rounds", type=positive, default=1)
    run.add_argument("--parallel", type=positive, default=1)
    run.add_argument("--mode", choices=["doctor", "test-queue", "auto"], default="doctor")
    run.add_argument("--idea", help="Name of a prepared candidate in each field for test-queue")
    opts = p.parse_args()
    try:
        if opts.action == "mcp":
            return serve(opts.field, opts.allow_submit)
        if opts.action == "new":
            print(init.create(opts.directory, opts.example))
            return 0
        fields = read_fields(opts.fields)
        if opts.action == "status":
            code = 0
            for folder, config in fields.items():
                print(folder, "approved" if config.get("approved") is True else "draft", flush=True)
                if launch(folder, ["status"]):
                    code = 1
            return code
        return batch(opts, fields)
    except (ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
