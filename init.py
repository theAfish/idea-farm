"""Create one independent field outside the source tree."""

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def create(directory, example=None):
    out = Path(directory).resolve()
    if out == ROOT or ROOT in out.parents or out.exists():
        raise ValueError("Choose a new directory outside the repository")
    if any((p / "task.json").exists() for p in out.parents):
        raise ValueError("Do not nest fields")
    if example not in (None, "carbon"):
        raise ValueError(f"Unknown example: {example}")
    out.mkdir(parents=True)
    for subdir in ("engine", "adapters", "lab/ideas", "lab/runs", "data", "references"):
        (out / subdir).mkdir(parents=True)
    for rel in (
        "dispatch.py",
        "mcp_server.py",
        "agent_entry.py",
        "model_proxy.py",
        "harness.py",
        "isolation.py",
        "adapters/__init__.py",
        "adapters/codex.py",
        "adapters/codex.toml",
        "field.ps1",
        "launch.sh",
        "task.json",
        "lab/AGENTS.md",
        "engine/evaluate.py",
        "engine/boundary.py",
        "engine/probe.py",
        "engine/run.py",
        "engine/status.py",
        "engine/submit.py",
    ):
        shutil.copyfile(ROOT / "runtime" / rel, out / rel)
    if example:
        # Copy only the named source files. Never import a local data directory.
        src = ROOT / "examples" / example
        for rel in ("task.json", "lab/AGENTS.md"):
            shutil.copyfile(src / rel, out / rel)
        for folder in ("engine", "lab/ideas"):
            for file in (src / folder).glob("*.py"):
                shutil.copyfile(file, out / folder / file.name)
        (out / "engine/evaluate.py").unlink()
    (out / "lab/ideas/ledger.md").write_text("# Research ledger\n")
    return out


def arguments(parser):
    parser.add_argument("directory", type=Path)
    parser.add_argument("--example", choices=["carbon"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    arguments(p)
    try:
        print(create(**vars(p.parse_args())))
    except (OSError, ValueError) as exc:
        p.error(str(exc))
