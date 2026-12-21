"""Trusted launcher. Never import or evaluate a candidate in this process."""

import ast
import json
import os
import re
import stat
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

root = Path(__file__).resolve().parent
os.chdir(root)
home = Path.home()
task = json.loads((root / "task.json").read_text(encoding="utf8"))
model_flags = [
    "-c",
    "model=" + json.dumps(os.getenv("IDEA_FARM_MODEL", "gpt-6.3-astra")),
    "-c",
    "model_reasoning_effort=" + json.dumps(os.getenv("IDEA_FARM_EFFORT", "xhigh")),
]
research_cli = Path(os.environ.get("IDEA_FARM_CLI", home / ".local/bin/codex"))
python = "/usr/bin/python3"
python_mount = []
if os.environ.get("IDEA_FARM_ENV"):
    env = Path(os.environ["IDEA_FARM_ENV"]).resolve(strict=True)
    if env in (Path("/"), home, Path("/mnt")) or not (env / "bin/python").is_file():
        sys.exit("Use a dedicated Python environment")
    python = "/opt/env/bin/python"
    python_mount = ["--ro-bind", str(env), "/opt/env"]
for d in ("lab", "lab/ideas", "lab/runs", "data", "references", "engine"):
    p = root / d
    if not p.is_dir() or p.is_symlink():
        sys.exit("Expected real project directory: " + d)


def require_ready():
    if task.get("approved") is not True or not task.get("goal", "").strip():
        sys.exit("Draft field. Define your goal and confirm the protocol in task.json.")
    if not isinstance(task.get("metrics"), dict) or not task["metrics"]:
        sys.exit("Define your own metrics in task.json before running experiments.")
    evaluator = root / "engine/evaluate.py"
    if evaluator.exists():
        tree = ast.parse(evaluator.read_text(encoding="utf8"))
        if not any(isinstance(node, ast.FunctionDef) and node.name == "evaluate" for node in tree.body):
            sys.exit("Draft evaluator. Supply evaluate() in engine/evaluate.py.")
        if task.get("stage", {}).get("locked") and not any(
            isinstance(node, ast.FunctionDef) and node.name == "verify" for node in tree.body
        ):
            sys.exit("Locked stages require verify(reference, candidate, output, task)")
    for key in ("max_jobs", "job_seconds"):
        if type(task.get(key)) is not int or task[key] < 1:
            sys.exit("Expected positive integer for " + key)


def ro(src, dst):
    return ["--ro-bind", str(src), dst]


common = [
    "/usr/bin/bwrap",
    "--unshare-all",
    "--die-with-parent",
    "--new-session",
    "--cap-drop",
    "ALL",
    "--clearenv",
    *ro("/usr", "/usr"),
    "--symlink",
    "usr/bin",
    "/bin",
    "--symlink",
    "usr/lib",
    "/lib",
    "--symlink",
    "usr/lib64",
    "/lib64",
    "--proc",
    "/proc",
    "--dev",
    "/dev",
    *ro("/etc/ld.so.cache", "/etc/ld.so.cache"),
    *python_mount,
    "--symlink",
    python,
    "/opt/bin/python",
    "--tmpfs",
    "/tmp",
    "--dir",
    "/tmp/user",
    *ro(root / "engine", "/project/engine"),
    *ro(root / "data", "/project/data"),
    *ro(root / "lab", "/project/lab"),
    *ro(root / "references", "/project/references"),
    *ro(root / "task.json", "/project/task.json"),
    "--setenv",
    "PATH",
    "/opt/bin:/opt/env/bin:/usr/bin:/bin",
    "--setenv",
    "HOME",
    "/tmp/user",
    "--setenv",
    "USER",
    "researcher",
    "--setenv",
    "LANG",
    "C.UTF-8",
    "--setenv",
    "LD_LIBRARY_PATH",
    "/usr/lib/wsl/lib",
    "--setenv",
    "OMP_NUM_THREADS",
    "2",
    "--setenv",
    "OPENBLAS_NUM_THREADS",
    "1",
    "--setenv",
    "PYTHONNOUSERSITE",
    "1",
    "--setenv",
    "PYTHONDONTWRITEBYTECODE",
    "1",
    "--setenv",
    "PYTHONUNBUFFERED",
    "1",
    "--chdir",
    "/project/lab",
]
gpu = common + ["--dev-bind", "/dev/dxg", "/dev/dxg"] if task["gpu"] else common


def worker_command(args):
    if not isinstance(args, list) or not all(isinstance(x, str) and "\x00" not in x for x in args):
        raise ValueError("Expected argument list")
    # Only one validated run name becomes a host path. Everything else is argv inside the offline box.
    if (
        len(args) < 2
        or args[0] != "--name"
        or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", args[1])
    ):
        raise ValueError("Start with --name RUN_ID (alphanumeric, dash, underscore)")
    if any(a.split("=")[0] == "--name" for a in args[2:]):
        raise ValueError("Duplicate run name")
    dest = root / "lab/runs" / args[1]
    dest.mkdir(exist_ok=False)
    return gpu + [
        "--bind",
        str(dest),
        "/project/lab/runs/" + args[1],
        "--",
        python,
        "/project/engine/run.py",
        *args,
    ]


def read_request(p):
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 16384:
            raise ValueError("Expected a short JSON request")
        return json.loads(f.read(16385))


def run_one(q, req, allowed):
    record = None
    try:
        args = read_request(req)
        req.unlink()
        if not allowed:
            raise ValueError("Session job limit reached. Summarize and stop.")
        cmd = worker_command(args)
        path = root / ".farm" / "attempts" / (args[1] + ".json")
        path.parent.mkdir(exist_ok=True, parents=True)
        record = {"stage": task.get("stage", {}).get("id", 1), "start": time.time()}
        path.write_text(json.dumps(record))
        # No inherited input, no evaluation on the host, no output file chosen by caller.
        with tempfile.TemporaryFile() as log:
            code = sp.call(
                cmd, stdin=sp.DEVNULL, stdout=log, stderr=sp.STDOUT, timeout=task["job_seconds"]
            )
            log.seek(max(0, log.tell() - 48000))
            msg = log.read().decode("utf8", errors="replace")
    except (ValueError, OSError, RecursionError, sp.TimeoutExpired) as e:
        code, msg = 2, str(e)
        req.unlink(missing_ok=True)
    if record is not None:
        record.update(code=code, end=time.time(), error=msg[-1500:] if code else "")
        path.write_text(json.dumps(record))
    with tempfile.NamedTemporaryFile(mode="w", dir=q, delete=False) as f:
        json.dump({"exit": code, "output": msg}, f)
    os.replace(f.name, req.with_suffix(".reply"))


def session(mode, args, q):
    if not research_cli.is_file():
        sys.exit("Set IDEA_FARM_CLI to a native Linux Codex executable")
    cli = research_cli.resolve(strict=True)
    with cli.open("rb") as stream:
        native = stream.read(4) == b"\x7fELF"
    if not native:
        sys.exit("Set IDEA_FARM_CLI to the native Linux codex binary")
    remaining = task["max_jobs"]
    tools = ro(cli, "/opt/cli/codex")
    helper = cli.with_name("codex-code-mode-host")
    if helper.is_file():
        tools += ro(helper, "/opt/cli/codex-code-mode-host")
    box = common + [
        *tools,
        "--dir",
        "/session",
        "--symlink",
        "/opt/cli/codex",
        "/opt/bin/codex-linux-sandbox",
        "--symlink",
        "/opt/cli/codex",
        "/opt/bin/apply_patch",
        "--bind",
        str(root / "lab/ideas"),
        "/project/lab/ideas",
        "--bind",
        str(q),
        "/project/exchange",
        *ro(root / "session.toml", "/session/config.toml"),
        "--setenv",
        "CODEX_HOME",
        "/session",
    ]
    test = ["--", "/opt/cli/codex", "sandbox", "-P", "research", "--", python]
    probe_box = box + ro(root / "session.toml", "/session/auth.json")
    if sp.call(probe_box + test + ["/project/engine/probe.py"]):
        sys.exit("Codex sandbox check failed; no model session started.")
    if mode != "check-isolation" and sp.call(gpu + ["--", python, "/project/engine/probe.py", "worker"]):
        sys.exit("Offline worker check failed")
    if mode in ("doctor", "check-isolation"):
        probe = sp.run(
            box + ["--", "/opt/cli/codex", *model_flags, "debug", "prompt-input", "check"],
            capture_output=True,
            check=False,
        )
        if probe.returncode or b"Idea Farm" not in probe.stdout:
            sys.exit(
                "Could not confirm Codex loaded the lab instructions. "
                + probe.stderr.decode(errors="replace")[-500:]
            )
        print("Codex CLI loaded Idea Farm instructions without login or network", flush=True)
        return 0
    if mode == "test-queue":
        client = box + test + ["/project/engine/submit.py", *args]
    else:
        auth = home / ".codex/auth.json"
        if not auth.is_file():
            sys.exit("WSL Codex login required")
        # Only the CLI's outer process needs the login and model connection.
        # The command profile denies auth.json and disables network. No host home or Windows disk is mounted.
        client = box + [
            "--share-net",
            *ro("/etc/ssl/certs", "/etc/ssl/certs"),
            *ro("/etc/resolv.conf", "/etc/resolv.conf"),
            *ro("/etc/hosts", "/etc/hosts"),
            *ro("/etc/nsswitch.conf", "/etc/nsswitch.conf"),
            *ro(auth, "/session/auth.json"),
            "--setenv",
            "TERM",
            os.environ.get("TERM", "xterm-256color"),
            "--",
            "/opt/cli/codex",
            "--strict-config",
            "-a",
            "never",
            *model_flags,
        ]
        if mode == "auto":
            client += ["exec", "--ephemeral", "--skip-git-repo-check", "--ignore-rules"]
        else:
            client += ["--no-daemon"]
        prompt = (
            " ".join(args)
            or "Continue this field according to task.json and the latest ledger. Record evidence and stop within budget."
        )
        client += [f"Read AGENTS.md first. At most {remaining} submissions this session. " + prompt]
    with sp.Popen(client) as process:
        try:
            while process.poll() is None:
                for req in q.glob("*.job"):
                    if re.fullmatch("[0-9a-f]{32}\\.job", req.name):
                        run_one(q, req, remaining > 0)
                        remaining -= 1
                time.sleep(0.2)
        finally:
            if process.poll() is None:
                process.terminate()
        return process.wait()


if __name__ == "__main__":
    if sys.argv[1:] == ["status"]:
        sys.exit(sp.call(common + ["--", python, "/project/engine/status.py"]))
    import fcntl

    with open(root / ".dispatch.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("A dispatcher is already active in this workspace")
        mode = sys.argv[1] if len(sys.argv) > 1 else "doctor"
        args = sys.argv[2:]
        if mode in ("auto", "interactive", "test-queue", "run"):
            require_ready()
        if mode == "run":
            if sp.call(gpu + ["--", python, "/project/engine/probe.py", "worker"]):
                sys.exit("Offline worker check failed")
            sys.exit(sp.call(worker_command(args), timeout=task["job_seconds"]))
        if mode not in (
            "auto",
            "interactive",
            "doctor",
            "check-isolation",
            "test-queue",
            "worker-check",
        ):
            sys.exit(
                "Modes: status | worker-check | doctor | check-isolation | run --name ID ... | auto [instruction] | interactive [instruction] | test-queue --name ID ..."
            )
        if mode == "worker-check":
            sys.exit(sp.call(gpu + ["--", python, "/project/engine/probe.py", "worker"]))
        with tempfile.TemporaryDirectory(prefix="idea-farm-", dir="/tmp") as temp:
            sys.exit(session(mode, args, Path(temp)))
