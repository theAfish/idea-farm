"""Report the full distribution across families. No single weighted score."""

import time

import numpy as np
import torch
from frames import FAMILIES, observable
from standings import speedups, timing_for, training_defaults


def sync(device):
    if device.type == "cuda":
        torch.cuda.synchronize()


def evaluate(net, data, batch_size, per_family, device, dtype):
    per = {k: [] for k in FAMILIES}
    net.eval()
    frames = data.evaluation(per_family)
    for _ in range(3):
        geo, _ = data.batch(frames[:batch_size], net.cutoff, device, dtype)
        observable(net, geo)
    sync(device)
    times = []
    atoms = 0
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats()
    start = time.perf_counter()
    for begin in range(0, len(frames), batch_size):
        ids = frames[begin : begin + batch_size]
        geo, truth = data.batch(ids, net.cutoff, device, dtype)
        sync(device)
        tick = time.perf_counter()
        e, f, v = observable(net, geo)
        sync(device)
        times.append(time.perf_counter() - tick)
        re, rf, rv, n = truth
        # Equal frames for E/V, all Cartesian components within each family for F.
        with torch.no_grad():
            de = ((e - re) / n * 1000).cpu().double().numpy()
            df = ((f - rf) * 1000).cpu().double().numpy()
            dv = ((v - rv) / n[:, None, None] * 1000).cpu().double().numpy()
        local = 0
        for k, idx in enumerate(ids):
            num = int(data.n[idx])
            err = df[local : local + num]
            per[FAMILIES[data.family[idx]]].append(
                [
                    de[k],
                    np.abs(err).sum(),
                    np.square(err).sum(),
                    3 * num,
                    np.abs(dv[k]).mean(),
                    np.square(dv[k]).mean(),
                ]
            )
            local += num
        atoms += local
    elapsed = time.perf_counter() - start
    families = {}
    for family, rows in per.items():
        e, af, sf, n, av, sv = np.array(rows).T
        families[family] = {
            "frames": len(rows),
            "E_mae": float(np.abs(e).mean()),
            "E_rmse": float(np.sqrt(np.mean(e * e))),
            "F_mae": float(af.sum() / n.sum()),
            "F_rmse": float(np.sqrt(sf.sum() / n.sum())),
            "F_frame_p95": float(np.percentile(af / n, 95)),
            "V_mae": float(av.mean()),
            "V_rmse": float(np.sqrt(sv.mean())),
        }
    metrics = [k for k in next(iter(families.values())) if k != "frames"]
    macro = {m: float(np.mean([v[m] for v in families.values()])) for m in metrics}
    worst = {m: max(families, key=lambda family: families[family][m]) for m in metrics}
    timing = {
        "eval_seconds": elapsed,
        "eval_atoms_s": atoms / elapsed,
        "model_us_atom": 1.0e6 * sum(times) / atoms,
        "model_ms_batch_median": 1.0e3 * float(np.median(times)),
        "atoms": atoms,
        "eval_peak_allocated_MiB": torch.cuda.max_memory_allocated() / 2**20
        if device.type == "cuda"
        else None,
    }
    return {
        "scope": "full-dev" if not per_family else "screen",
        "frames": len(frames),
        "families": families,
        "family_mean": macro,
        "worst_family": worst,
        "timing": timing,
    }


def compare(old, new):
    for k in (
        "seed",
        "steps",
        "batch",
        "per_family",
        "precision",
        "device",
        "hardware",
        "lr",
        "virial_weight",
    ):
        if old["protocol"][k] != new["protocol"][k]:
            raise ValueError(f"Unmatched comparison: {k}")
    for k, default in training_defaults.items():
        if old["protocol"].get(k, default) != new["protocol"].get(k, default):
            raise ValueError(f"Unmatched comparison: {k}")
    delta = {
        k: {m: row[m] - old["families"][k][m] for m in ("E_mae", "F_mae", "V_mae")}
        for k, row in new["families"].items()
    }
    # Preserve unrounded deltas; use displayed precision only for the warning list.
    return {
        "delta": delta,
        "host_speedup": speedups(timing_for(old), timing_for(new)),
        "force_regressions": [k for k, d in delta.items() if round(d["F_mae"], 2) > 0],
        "energy_regressions": [k for k, d in delta.items() if round(d["E_mae"], 2) > 0],
        "force_delta_mean": new["family_mean"]["F_mae"] - old["family_mean"]["F_mae"],
        "speed_ratio": old["timing"]["model_us_atom"] / new["timing"]["model_us_atom"],
    }
