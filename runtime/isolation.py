"""Minimal offline mount set shared by the field, prediction and scoring processes."""

import os
import sys
from pathlib import Path


def ro(src, dst):
    return ["--ro-bind", str(src), dst]


def system_box():
    python = "/usr/bin/python3"
    python_mount = []
    if os.environ.get("IDEA_FARM_ENV"):
        env = Path(os.environ["IDEA_FARM_ENV"]).resolve(strict=True)
        if env in (Path("/"), Path.home(), Path("/mnt")) or not (env / "bin/python").is_file():
            sys.exit("Use a dedicated Python environment")
        python = "/opt/env/bin/python"
        python_mount = ["--ro-bind", str(env), "/opt/env"]
    return [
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
    ], python
