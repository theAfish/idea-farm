"""Trusted launcher. Never import or evaluate a candidate in this process."""

import ast
import importlib.util
import json
import os
import re
import stat
import subprocess as sp
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

runtime = Path(__file__).resolve().parent
# The repository launcher can also bridge existing field snapshots.
root = Path.cwd() if sys.argv[1:2] == ["mcp"] else runtime
os.chdir(root)
if (root / "task.json").is_symlink():
    sys.exit("Expected a local task.json file")
task = json.loads((root / "task.json").read_text(encoding="utf8"))
python = "/usr/bin/python3"
python_mount = []
if os.environ.get("IDEA_FARM_ENV"):
    env = Path(os.environ["IDEA_FARM_ENV"]).resolve(strict=True)
    if env in (Path("/"), Path.home(), Path("/mnt")) or not (env / "bin/python").is_file():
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
        if json.loads((root / "task.json").read_text(encoding="utf8")) != task:
            raise ValueError("Field configuration has changed. Reconnect before submitting.")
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


def adapter_command(mode, args, box, remaining):
    name = os.getenv("IDEA_FARM_ADAPTER", "codex")
    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]*", name):
        sys.exit("Invalid adapter name")
    source = runtime / "adapters" / (name + ".py")
    if not source.is_file():
        sys.exit(f"Missing local adapter: {name}")
    spec = importlib.util.spec_from_file_location("field_adapter", source)
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    prompt = (
        " ".join(args)
        or "Continue this field according to task.json and the latest ledger. Record evidence and stop within budget."
    )
    prompt = f"Read AGENTS.md first. At most {remaining} submissions this session. " + prompt
    client = adapter.command(mode, prompt, box.copy(), python, root)
    if mode == "check-isolation":
        return None
    if not client or client[: len(box)] != box:
        sys.exit("Adapter must use the supplied sandbox")
    return client


def session(mode, args, q):
    remaining = task["max_jobs"]
    box = common + ["--bind", str(q), "/project/exchange"]
    if mode == "test-queue":
        client = box + ["--", python, "/project/engine/submit.py", *args]
    else:
        box += ["--bind", str(root / "lab/ideas"), "/project/lab/ideas"]
        if mode == "mcp":
            client = box + bridge_command(args)
        else:
            client = adapter_command(mode, args, box, remaining)
            if mode == "check-isolation":
                return 0
    with sp.Popen(client) as process:
        try:
            while True:
                # Drain the last atomic submission even if the client has just disconnected.
                disconnected = process.poll() is not None
                for req in q.glob("*.job"):
                    if re.fullmatch("[0-9a-f]{32}\\.job", req.name):
                        run_one(q, req, remaining > 0)
                        remaining -= 1
                if disconnected:
                    break
                time.sleep(0.2)
        finally:
            if process.poll() is None:
                process.terminate()
        return process.wait()


def bridge_command(args):
    return ro(runtime / "mcp_server.py", "/opt/field_mcp.py") + [
        "--",
        "/usr/bin/python3",
        "-I",
        "-B",
        "/opt/field_mcp.py",
        *args,
    ]


def probe(box):
    code = sp.call(
        box + ["--", python, "/project/engine/probe.py", "worker"], stdin=sp.DEVNULL, stdout=sys.stderr
    )
    if code:
        sys.exit("Offline worker check failed")


@contextmanager
def dashboard_connection():
    # Windows cannot inspect the WSL flock. Advertise the writer to the UI
    # while the dispatcher holds it, with expiry if a process is killed.
    marker = root / ".farm/mcp.active"
    if not (root / ".farm/managed").is_file():
        yield
        return
    stop = threading.Event()

    def heartbeat():
        while not stop.wait(3):
            marker.touch()

    marker.touch()
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        marker.unlink(missing_ok=True)


if __name__ == "__main__":
    import fcntl

    mode = sys.argv[1] if len(sys.argv) > 1 else "doctor"
    args = sys.argv[2:]
    if mode == "status":
        sys.exit(sp.call(common + ["--", python, "/project/engine/status.py"]))
    if mode in ("doctor", "worker-check"):
        probe(gpu)
        sys.exit(0)
    if mode == "mcp":
        if not args:
            # A read-only connection never reserves the experiment queue.
            sys.exit(sp.call(common + bridge_command([])))
        if not (root / "engine/evaluate.py").is_file():
            sys.exit("MCP submissions require the standard directory-based evaluator")
        if args != ["--allow-submit"]:
            sys.exit("Usage: mcp [--allow-submit]")
    if mode not in ("mcp", "auto", "interactive", "test-queue", "run", "check-isolation"):
        sys.exit(
            "Modes: status | doctor | check-isolation | run | auto | interactive | test-queue | mcp"
        )
    with open(root / ".dispatch.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("A dispatcher is already active in this workspace")
        if mode != "check-isolation":
            require_ready()
            probe(gpu)
        if mode == "run":
            sys.exit(sp.call(worker_command(args), timeout=task["job_seconds"]))
        indicator = dashboard_connection() if mode == "mcp" else nullcontext()
        with indicator, tempfile.TemporaryDirectory(prefix="idea-farm-", dir="/tmp") as temp:
            sys.exit(session(mode, args, Path(temp)))
