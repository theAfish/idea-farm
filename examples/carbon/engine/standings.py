"""Read-only comparison for the lab and the host. Never import a candidate."""

import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
measurements = json.loads((root / "engine/benchmarks.json").read_text(encoding="utf8"))
workloads = ("dev20", "cell512")
reference = json.loads((root / "engine/official-reference.json").read_text(encoding="utf8"))
training_defaults = {
    "loss": "mse",
    "energy_weight": 1.0,
    "end_lr_fraction": 0.05,
    "warmup": 0,
    "init_from": None,
}
error_goal = 0.80
speed_goal = 2.0


def timing_for(report):
    name = report["protocol"]["name"]
    return report.get("benchmark", measurements.get(name))


def speedups(old, new):
    if not old or not new or (old["protocol"], old["device"]) != (new["protocol"], new["device"]):
        return {}
    return {key: old[key]["ms_frame"] / new[key]["ms_frame"] for key in workloads}


def cohort(row):
    return tuple(
        row["protocol"][k]
        for k in ("steps", "seed", "batch", "lr", "virial_weight", "precision", "hardware", "per_family")
    ) + tuple(row["protocol"].get(k, v) for k, v in training_defaults.items())


def official_screen(row):
    """One checkpoint must clear every condition on the same development split."""
    if row["scope"] != "full-dev" or row["frames"] != reference["frames"]:
        return None
    ratios = speedups(measurements[reference["model"]], timing_for(row))
    if not ratios:
        return None
    keys = ("E_mae", "F_mae", "F_frame_p95")
    macro = {k: row["family_mean"][k] / reference["family_mean"][k] for k in keys}
    families = {
        name: {k: row["families"][name][k] / base[k] for k in keys}
        for name, base in reference["families"].items()
    }
    failed = [k for k in keys[:2] if not macro[k] <= error_goal]
    failed += [w for w in workloads if not ratios[w] >= speed_goal]
    failed += [
        f"{name}.{k}"
        for name, errors in families.items()
        for k, ratio in errors.items()
        if not ratio <= 1.0
    ]
    if not row.get("physics_max_abs"):
        failed.append("missing physics checks")
    return {
        "macro_ratio": macro,
        "family_ratio": families,
        "speedup": ratios,
        "error_goal": error_goal,
        "speed_goal": speed_goal,
        "failed": failed,
        "passed": not failed,
    }


def costs(row):
    timing = timing_for(row)
    return (
        row["family_mean"]["E_mae"],
        row["family_mean"]["F_mae"],
        *(timing[k]["ms_frame"] for k in workloads),
    )


def dominated(row, group):
    values = costs(row)
    for other in group:
        if cohort(row) != cohort(other) or not speedups(timing_for(other), timing_for(row)):
            continue
        alternative = costs(other)
        if alternative != values and all(a <= b for a, b in zip(alternative, values)):
            return True
    return False


def efficiency_screen(base, row):
    """Report the bottleneck speedup plus the largest relative accuracy regression."""
    ratios = speedups(timing_for(base), timing_for(row))
    if not ratios or cohort(base) != cohort(row):
        return None
    errors = {k: row["family_mean"][k] / base["family_mean"][k] for k in ("E_mae", "F_mae")}
    for name, old in base["families"].items():
        errors[name + ".F"] = row["families"][name]["F_mae"] / old["F_mae"]
    limiting = max(errors, key=errors.get)
    return min(ratios.values()), limiting, errors[limiting]


def main():
    ref = reference
    official = measurements[ref["model"]]
    rows = []
    for folder in sorted((root / "lab/runs").glob("b[0-9][0-9]-*")):
        path = folder / "report.json"
        if path.is_symlink() or folder.is_symlink():
            continue
        if not path.is_file():
            curve = folder / "curve.json"
            config = folder / "protocol.json"
            progress = ""
            if (
                curve.is_file()
                and config.is_file()
                and not curve.is_symlink()
                and not config.is_symlink()
            ):
                last = json.loads(curve.read_text(encoding="utf8"))[-1]["step"]
                steps = json.loads(config.read_text(encoding="utf8"))["steps"]
                progress = f" | last recorded step {last}/{steps}"
            print("No completed report for", folder.name + progress)
            continue
        row = json.loads(path.read_text(encoding="utf8"))
        if row["scope"] == "full-dev" and row["frames"] == ref["frames"] and timing_for(row):
            rows.append(row)
    print("Full dev | E meV/atom | F meV/A | single-frame ms | x = DPA4C time / model time")
    print(
        f"{'Model':<25} {'Steps':>7} {'E':>7} {'F':>7} {'GraphF':>7} {'DiamF':>7} {'WorstF':>7} {'Dev20':>7} {'x':>5} {'512':>7} {'x':>5} {'Front':>6}"
    )

    def total_steps(r):
        p = r.get("protocol", r)
        return p.get("total_steps", p["steps"])

    def output(name, r, perf, flag):
        mean = r["family_mean"]
        f = r["families"]
        worst = max(v["F_mae"] for v in f.values())
        ratios = speedups(official, perf)
        times = " ".join(
            f"{perf[w]['ms_frame']:7.2f} {ratios[w]:5.2f}"
            if ratios
            else f"{perf[w]['ms_frame']:7.2f}     -"
            for w in workloads
        )
        print(
            f"{name:<25} {total_steps(r):7d} {mean['E_mae']:7.2f} {mean['F_mae']:7.2f} {f['graphite']['F_mae']:7.2f} "
            f"{f['diamond']['F_mae']:7.2f} {worst:7.2f} {times} {flag:>6}"
        )

    output(ref["model"], ref, official, "-")
    for row in sorted(rows, key=lambda r: (total_steps(r), r["family_mean"]["F_mae"])):
        group = [
            r for r in rows if cohort(r) == cohort(row) and speedups(timing_for(r), timing_for(row))
        ]
        front = "-" if len(group) < 2 else ("no" if dominated(row, group) else "yes")
        output(row["protocol"]["name"], row, timing_for(row), front)
    print(
        "Front uses E, F and both times within matched training runs only. Check each family separately."
    )
    print(
        f"Official screen | E and F <= {error_goal:.2f}x | both speeds >= {speed_goal:.1f}x | no family E, F or force p95 regression"
    )
    print(f"{'Model':<25} {'E/ref':>7} {'F/ref':>7} {'Min x':>7} {'Worst ratio':>26} {'Result':>9}")
    for row in sorted(rows, key=lambda r: r["family_mean"]["F_mae"]):
        test = official_screen(row)
        if not test:
            continue
        ratio, family, key = max(
            (v, family, k) for family, errs in test["family_ratio"].items() for k, v in errs.items()
        )
        mean = test["macro_ratio"]
        print(
            f"{row['protocol']['name']:<25} {mean['E_mae']:7.3f} {mean['F_mae']:7.3f} "
            f"{min(test['speedup'].values()):7.2f} {family + '.' + key:>19} {ratio:6.2f} "
            f"{'screen OK' if test['passed'] else 'miss':>9}"
        )
    print(
        "Historical speed screen vs matched Hybrid | min speedup | max ratio across mean E/F and each family F"
    )
    anchors = [r for r in rows if r["protocol"]["name"].startswith("b01-hybrid-")]
    for base in sorted(anchors, key=cohort):
        comparable = []
        for row in rows:
            if row is base or not row["protocol"]["name"].startswith(("b01-", "b02-")):
                continue
            screen = efficiency_screen(base, row)
            if screen:
                speed, key, ratio = screen
                flag = (
                    "accuracy loss"
                    if ratio > 1.1
                    else "check repeat times"
                    if speed > 1
                    else "no speed gain"
                )
                comparable.append((speed, row["protocol"]["name"], key, ratio, flag))
        for speed, name, key, ratio, flag in sorted(comparable, reverse=True):
            print(f"{name:<25} {speed:5.2f}x   {key:>18} {ratio:5.2f}x   {flag}")


if __name__ == "__main__":
    main()
