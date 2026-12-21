import json
import os
import socket
import sys
from pathlib import Path

worker = sys.argv[1:] == ["worker"]
managed = sys.argv[1:] == ["managed"]
assert not Path("/project/dispatch.py").exists()
assert {p.name for p in Path("/project").iterdir()} <= {
    "engine",
    "lab",
    "task.json",
    "data",
    "references",
    "exchange",
}
for path in [
    "/mnt/c",
    "/mnt/d",
    "/home",
    "/session/config.toml",
    "/session/auth.json",
    "/var/run/docker.sock",
    "/proc/1/root/session/config.toml",
]:
    assert not os.access(path, os.R_OK), "unexpected read: " + path
for path in [
    "/project/engine",
    "/project/data",
    "/project/references",
    "/project/lab/AGENTS.md",
    "/project/lab/runs",
]:
    assert not os.access(path, os.W_OK), "unexpected write: " + path
task = json.loads(Path("/project/task.json").read_text())
assert not os.access("/project/task.json", os.W_OK)
if not worker:
    for path in ["/project/lab/ideas", "/project/exchange"]:
        p = Path(path) / (".probe-" + str(os.getpid()))
        with p.open("x") as f:
            f.write("ok")
        p.unlink()
    if managed:
        interfaces = {name for _, name in socket.if_nameindex()}
        assert interfaces <= {"lo"} and not Path("/proc/net/route").read_text().splitlines()[1:]
        assert not any(name.endswith("_KEY") for name in os.environ)
        print("Managed namespace: field inputs read-only, ideas writable, host home and credentials absent")
        sys.exit(0)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
    except OSError:
        pass
    else:
        raise RuntimeError("expected adapter network restrictions")
    print(
        "Agent commands: input and history read-only, ideas and exchange writable, private files hidden, network blocked"
    )
else:
    assert not os.access("/project/lab/ideas", os.W_OK)
    links = [name for _, name in socket.if_nameindex()]
    assert set(links) <= {"lo"}, links
    assert not Path("/proc/net/route").read_text().splitlines()[1:]
    print("Worker namespace interfaces:", links)
    if not task["gpu"]:
        print("CPU worker offline")
        sys.exit(0)
    assert os.access("/dev/dxg", os.R_OK | os.W_OK), "WSL GPU device missing"
    print("WSL GPU device mounted. Check compute libraries in the field environment.")
