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
from runtime import harness

CHECKS = ("doctor", "check-isolation")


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


def linux_path(path):
    if os.name != "nt":
        return str(path)
    return (
        subprocess.check_output(
            ["wsl.exe", "-d", "Ubuntu", "--exec", "wslpath", "-u", path.as_posix()],
            stdin=subprocess.DEVNULL,
        )
        .decode()
        .strip()
    )


def dispatcher(args, script="dispatch.py"):
    # Never execute field-provided launch scripts or adapters on the host.
    entry = linux_path(init.ROOT / "runtime" / script)
    prefix = []
    env = os.environ.copy()
    if os.name == "nt":
        prefix = ["wsl.exe", "-d", "Ubuntu", "--exec"]
        for key in os.environ:
            if key.startswith("IDEA_FARM_") and key.endswith(
                ("_KEY", "_URL", "_AGENTS", "_CLI", "_ENV", "_EFFORT", "_MODEL", "_ADAPTER")
            ):
                env["WSLENV"] = ":".join(filter(None, [env.get("WSLENV"), key]))
    if script == "dispatch.py":
        args = ["--field", *args]
    return prefix + ["/usr/bin/python3", "-I", "-B", entry, *args], env


def launch(folder, args, log=None):
    cmd, env = dispatcher(args)
    return subprocess.run(
        cmd,
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        check=False,
    ).returncode


def save_profile(folder, profile):
    harness.validate(profile)
    path = folder / harness.PROFILE
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name(uuid.uuid4().hex)
    tmp.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)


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
    if opts.mode not in CHECKS:
        drafts = [str(f) for f, c in fields.items() if c.get("approved") is not True]
        if drafts:
            raise ValueError("Draft fields cannot run: " + ", ".join(drafts))
    if opts.mode in ("auto", "check-isolation"):
        for f in fields:
            harness.load(f)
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
    cmd, env = dispatcher(["mcp"] + (["--allow-submit"] if writable else []))
    if os.name == "nt":
        return subprocess.call(cmd, cwd=folder, env=env)
    os.chdir(folder)
    os.execve(cmd[0], cmd, env)


def main():
    p = argparse.ArgumentParser(prog="ideafarm", description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    init.arguments(commands.add_parser("new", help="Create an independent draft field"))
    blind = commands.add_parser(
        "blind", help="Evaluate a frozen model and score separately, outside all fields"
    )
    blind.add_argument("snapshot", type=Path)
    blind.add_argument("--inputs", type=Path, required=True)
    blind.add_argument("--judge", type=Path, required=True)
    blind.add_argument("--seconds", type=positive, default=1800)
    blind.add_argument("--gpu", action="store_true", help="Expose the WSL GPU to prediction only")
    agent = commands.add_parser("harness", help="Set or inspect the managed harness for a field")
    agent.add_argument("field", type=Path)
    agent.add_argument("--config", type=Path, help="Owner-reviewed JSON profile")
    agent.add_argument(
        "--check", action="store_true", help="Run an isolation check without calling the model"
    )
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
    run.add_argument("--mode", choices=[*CHECKS, "test-queue", "auto"], default="doctor")
    run.add_argument("--idea", help="Name of a prepared candidate in each field for test-queue")
    opts = p.parse_args()
    try:
        if opts.action == "blind":
            paths = [
                linux_path(p.resolve(strict=True)) for p in (opts.snapshot, opts.inputs, opts.judge)
            ]
            cmd, env = dispatcher(
                [*paths, str(opts.seconds)] + (["--gpu"] if opts.gpu else []), "blind.py"
            )
            return subprocess.call(cmd, env=env, stdin=subprocess.DEVNULL)
        if opts.action == "harness":
            folder = next(iter(read_fields([opts.field])))
            if opts.config:
                save_profile(folder, json.loads(opts.config.read_text(encoding="utf-8-sig")))
            print(json.dumps(harness.summary(harness.load(folder)), ensure_ascii=False), flush=True)
            return launch(folder, ["check-isolation"]) if opts.check else 0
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
