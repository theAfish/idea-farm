"""Read only the explicitly selected local development archive."""

import re
from pathlib import Path

LABELS = {"E_mae": "能量 MAE", "F_mae": "力 MAE", "F_frame_p95": "力 P95", "V_mae": "维里 MAE"}
units = ["meV/atom", "meV/Å", "meV/Å", "meV/atom"]


def extract(row):
    return {label: row[key] for key, label in LABELS.items() if key in row}


def snapshot(root, highlight, read):
    root = Path(root).resolve(strict=True)
    ref = read(root / "official-reference.json")
    times = read(root / "engine/benchmarks.json", {})
    base = times[ref["model"]]
    runs = []
    for d in (root / "lab/runs").iterdir():
        if not re.fullmatch(r"b0[1-4]-[a-zA-Z0-9_-]+", d.name) or d.is_symlink():
            continue
        path = d / "report.json"
        report = read(path, {})
        protocol = report.get("protocol") or read(d / "protocol.json", {})
        stats = extract(report.get("family_mean", {}))
        bench = report.get("benchmark") or times.get(d.name)
        if bench and all(bench.get(k) == base.get(k) for k in ("protocol", "device")):
            for k in ("dev20", "cell512"):
                stats[k] = base[k]["ms_frame"] / bench[k]["ms_frame"]
        screen = report.get("official_screen") or {}
        runs.append(
            {
                "id": d.name,
                "stage": int(d.name[1:3]),
                "time": (path if report else d).stat().st_mtime,
                "status": "done" if report else "incomplete",
                "metrics": stats,
                "hypothesis": protocol.get("hypothesis", ""),
                "idea": protocol.get("idea"),
                "steps": protocol.get("total_steps", protocol.get("steps")),
                "base": protocol.get("init_from") or protocol.get("evaluate"),
                "passed": screen.get("passed"),
                "failed": screen.get("failed", []),
                "families": {k: extract(v) for k, v in report.get("families", {}).items()},
            }
        )
    runs.sort(key=lambda r: r["time"])
    metrics = dict(zip(LABELS.values(), units))
    metrics.update(dev20="小体系加速比", cell512="512 原子加速比")
    goal = "碳同素异形体蒸馏力场的精度、推理效率与物理一致性"
    stage = [{"id": i, "title": f"第 {i} 批", "goal": goal, "metrics": metrics} for i in range(1, 5)]
    return {
        "id": "history",
        "name": "Carbon RSI",
        "archive": True,
        "stages": stage,
        "runs": runs,
        "task": {"goal": goal, "metrics": metrics, "stage": stage[-1]},
        "highlight": highlight,
        "reference": {
            "name": ref["model"],
            "frames": ref["frames"],
            "metrics": extract(ref["family_mean"]),
            "families": {k: extract(v) for k, v in ref["families"].items()},
        },
        "jobs": [],
        "files": [],
    }
