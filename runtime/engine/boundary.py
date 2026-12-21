"""Source boundary enforced by the offline worker, before and after evaluation."""

import filecmp
import os
import re
import stat
from pathlib import Path


def files(folder):
    root = Path(folder)
    if not root.is_dir() or root.is_symlink():
        raise ValueError("Missing candidate directory")
    names = set()
    for directory, subs, items in os.walk(root, followlinks=False):
        for name in subs + items:
            path = Path(directory) / name
            mode = path.lstat().st_mode
            if stat.S_ISREG(mode):
                names.add(path.relative_to(root).as_posix())
            elif not stat.S_ISDIR(mode):
                raise ValueError("Candidate has a link or a special file")
    return names


def enforce(lab, candidate, stage):
    name = stage["base"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", name):
        raise ValueError("Invalid source run")
    run = lab / "runs" / name
    reference = run / "candidate"
    if run.is_symlink() or not (run / "report.json").is_file():
        raise ValueError("A completed run is required")
    original = files(reference)
    editable = set(stage.get("editable", []))
    if not editable or not editable < original:
        raise ValueError("Select editable files and keep at least one fixed file")
    if original != files(candidate):
        raise ValueError("File set changed")
    filecmp.clear_cache()
    for key in sorted(original - editable):
        if not filecmp.cmp(reference / key, candidate / key, shallow=False):
            raise ValueError(f"Frozen file changed: {key}")
    return reference
