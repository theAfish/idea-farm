"""Train or re-evaluate a user-designed scalar potential on distilled carbon labels."""

import argparse
import json
import math
import platform
import re
import runpy
import shutil
import time

import numpy as np
import torch
from benchmark import benchmark
from frames import FAMILIES, ROOT, Frames, observable
from physics import checks
from score import compare, evaluate, sync
from standings import cohort, measurements, official_screen, speedups, training_defaults

LAB = ROOT / "lab"


def dump(path, obj):
    dst = path.with_suffix(".tmp")
    dst.write_text(json.dumps(obj, allow_nan=False, indent=2) + "\n", encoding="utf8")
    dst.replace(path)


def safe_name(text):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", text):
        raise argparse.ArgumentTypeError("Use letters, digits, underscore or dash")
    return text


def positive(text):
    if int(text) < 1:
        raise argparse.ArgumentTypeError("expected positive integer")
    return int(text)


def penalty(residual, kind, width):
    if kind == "mse":
        return residual.square()
    if kind == "mae":
        return residual.abs()
    return torch.nn.functional.smooth_l1_loss(
        residual, torch.zeros_like(residual), beta=width, reduction="none"
    )


def train(model, ds, args, device, dtype, directory):
    rng = np.random.default_rng(args.seed)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.0)
    decay = torch.optim.lr_scheduler.CosineAnnealingLR(
        opt, T_max=args.steps - args.warmup, eta_min=args.lr * args.end_lr_fraction
    )
    if args.warmup:
        ramp = torch.optim.lr_scheduler.LinearLR(opt, start_factor=0.2, total_iters=args.warmup)
        decay = torch.optim.lr_scheduler.SequentialLR(opt, [ramp, decay], milestones=[args.warmup])
    model.train()
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats()
    start = time.perf_counter()
    trace = []
    for step in range(1, args.steps + 1):
        ids = ds.sample(rng, args.batch)
        geo, (et, ft, vt, n) = ds.batch(ids, model.cutoff, device, dtype)
        opt.zero_grad(set_to_none=True)
        e, f, v = observable(model, geo, train=True)
        # Equal contribution per training configuration even with variable atom counts.
        re, rf, rv = (e - et) / n, f - ft, (v - vt) / n[:, None, None]
        de = penalty(re, args.loss, 0.005).mean()
        df = (
            f.new_zeros(len(ids))
            .index_add(0, geo[2], penalty(rf, args.loss, 0.05).mean(1))
            .div(n)
            .mean()
        )
        dv = penalty(rv, args.loss, 0.01).mean()
        loss = args.energy_weight * de + df + args.virial_weight * dv
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 10.0, error_if_nonfinite=True)
        opt.step()
        decay.step()
        if step == 1 or step == args.steps or step % max(10, args.steps // 10) == 0:
            with torch.no_grad():
                mse_f = f.new_zeros(len(ids)).index_add(0, geo[2], rf.square().mean(1)).div(n).mean()
                point = {
                    "step": step,
                    "loss": float(loss.detach()),
                    "e": float(re.square().mean().sqrt()),
                    "f": float(mse_f.sqrt()),
                    "v": float(rv.square().mean().sqrt()),
                }
            trace.append(point)
            dump(directory / "curve.json", trace)
            print(f"step {step} loss {point['loss']:.5f}")
    sync(device)
    peak = torch.cuda.max_memory_allocated() / 2**20 if device.type == "cuda" else None
    return {"seconds": time.perf_counter() - start, "train_peak_allocated_MiB": peak}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--name", required=True, type=safe_name, help="a fresh run name")
    p.add_argument("--idea", default="seed", type=safe_name, help="lab/ideas/<idea>.py")
    p.add_argument("--steps", default=100, type=positive)
    p.add_argument("--seed", default=17, type=int)
    p.add_argument("--batch", default=8, type=positive)
    p.add_argument("--lr", default=0.003, type=float)
    p.add_argument("--loss", choices=["mse", "mae", "smooth-l1"], default="mse")
    p.add_argument("--energy-weight", type=float, default=1.0)
    p.add_argument("--warmup", type=int, default=0)
    p.add_argument("--end-lr-fraction", type=float, default=0.05)
    p.add_argument(
        "--init-from", type=safe_name, help="start from a completed lab run, same source code"
    )
    p.add_argument("--virial-weight", type=float, default=0.0)
    p.add_argument("--per-family", type=int, default=16, help="0 selects the full development split")
    p.add_argument("--precision", choices=["float32", "float64"], default="float32")
    p.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    p.add_argument("--compare", type=safe_name, help="matched previous run name")
    p.add_argument(
        "--evaluate",
        type=safe_name,
        help="reload saved source and weights, use --per-family 0 for full dev",
    )
    p.add_argument("--hypothesis", default="")
    args = p.parse_args()
    dev = Frames("dev")
    if not 0 <= args.per_family <= min(np.bincount(dev.family)):
        p.error("per-family must be 0 (all), or in [1, 320]")
    if not (0 <= args.warmup < args.steps and 0 <= args.end_lr_fraction <= 1):
        p.error("invalid warmup or final learning rate fraction")
    if not (args.lr > 0 and args.energy_weight > 0 and args.virial_weight >= 0):
        p.error("invalid learning rate or loss weight")
    if args.evaluate and args.init_from:
        p.error("choose evaluation or further training")
    prior_steps = 0
    src = LAB / "ideas" / (args.idea + ".py")
    if args.init_from:
        initial = LAB / "runs" / args.init_from
        parent = json.loads((initial / "report.json").read_text())["protocol"]
        prior_steps = parent.get("total_steps", parent["steps"])
        args.idea = parent["idea"]
        src = initial / "candidate.py"
    if args.evaluate:
        old = LAB / "runs" / args.evaluate
        orig = json.loads((old / "report.json").read_text())["protocol"]
        while orig["evaluate"]:
            old = LAB / "runs" / orig["evaluate"]
            orig = json.loads((old / "report.json").read_text())["protocol"]
        for k in ("idea", "steps", "seed", "batch", "precision", "lr", "virial_weight", "hypothesis"):
            setattr(args, k, orig[k])
        for k, default in training_defaults.items():
            setattr(args, k, orig.get(k, default))
        prior_steps = orig.get("total_steps", orig["steps"]) - orig["steps"]
        src = old / "candidate.py"
    if not src.is_file():
        p.error(f"missing candidate {src}")
    dest = LAB / "runs" / args.name
    if not dest.is_dir() or any(dest.iterdir()):
        p.error("a fresh run directory must be reserved by the launcher")
    shutil.copyfile(src, dest / "candidate.py")
    device = torch.device(args.device)
    dtype = getattr(torch, args.precision)
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    torch.set_num_threads(2)
    hw = torch.cuda.get_device_name() if device.type == "cuda" else platform.machine()
    protocol = dict(
        **vars(args),
        hardware=hw,
        torch=str(torch.__version__),
        numpy=np.__version__,
        total_steps=prior_steps + args.steps,
    )
    if args.compare:
        previous = json.loads((LAB / "runs" / args.compare / "report.json").read_text())
        if cohort(previous) != cohort({"protocol": protocol}):
            p.error("different training recipes or budgets, omit --compare and report separate controls")
    dump(dest / "protocol.json", protocol)
    print(f"{args.name} | {hw} | {args.idea} | seed {args.seed}")
    net = runpy.run_path(str(dest / "candidate.py"))["Potential"]().to(device=device, dtype=dtype)
    if not math.isfinite(net.cutoff) or net.cutoff <= 0:
        raise ValueError("Invalid cutoff")
    if not args.evaluate:
        if args.init_from:
            net.load_state_dict(
                torch.load(initial / "weights.pt", weights_only=True, map_location=device)
            )
        ds = Frames("train")
        checks(net, ds)
        info = train(net, ds, args, device, dtype, dest)
        torch.save(net.state_dict(), dest / "weights.pt")
    else:
        net.load_state_dict(torch.load(old / "weights.pt", weights_only=True, map_location=device))
        info = {"reloaded_from": args.evaluate}
    gate = checks(net, dev)
    print("physics probes", {k: round(v, 9) for k, v in gate.items()})
    report = dict(
        protocol=protocol,
        params=sum(t.numel() for t in net.parameters()),
        cutoff=float(net.cutoff),
        training=info,
        physics_max_abs=gate,
        units={"E": "meV/atom", "F": "meV/angstrom (Cartesian component)", "V": "meV/atom (component)"},
        **evaluate(net, dev, args.batch, args.per_family, device, dtype),
    )
    if not args.per_family and device.type == "cuda":
        measured = benchmark(net, dev, dtype)
        report["benchmark"] = measured
        report["speedup_vs_reference"] = speedups(measurements["DPA4C-Plus-240k"], measured)
        report["official_screen"] = official_screen(report)
        if report["official_screen"]:
            check = report["official_screen"]
            print("DPA4C E/F/p95 ratios", check["macro_ratio"], "unmet criteria", check["failed"])
        print(
            "E/F/V host to host, ms/frame",
            {k: round(measured[k]["ms_frame"], 3) for k in ("dev20", "cell512")},
            "speedup vs DPA4C",
            report["speedup_vs_reference"],
        )
    dump(dest / "report.json", report)
    print("family             frames    E_MAE     F_MAE    F_p95    V_MAE")
    for name in FAMILIES:
        r = report["families"][name]
        print(
            f"{name:18} {r['frames']:5} {r['E_mae']:9.2f} {r['F_mae']:9.2f} {r['F_frame_p95']:9.2f} {r['V_mae']:9.2f}"
        )
    print(
        "worst F",
        report["worst_family"]["F_mae"],
        "macro MAE",
        round(report["family_mean"]["F_mae"], 2),
        report["timing"],
    )
    if args.compare:
        diff = compare(previous, report)
        dump(dest / "comparison.json", diff)
        print(
            "force regressions", diff["force_regressions"], "speed ratio", round(diff["speed_ratio"], 3)
        )


if __name__ == "__main__":
    main()
