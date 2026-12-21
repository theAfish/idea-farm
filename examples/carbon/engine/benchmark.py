"""Comparable host-to-host energy, forces and virial on two periodic workloads."""

from itertools import product
from time import perf_counter

import numpy as np
import torch
from frames import FAMILIES, observable

PROTOCOL = "carbon-single-v1"


def workloads(data):
    # Same 20 frames and order as the first short-run latency measurement.
    rng = np.random.default_rng(70)
    ids = np.array([rng.choice(g, 2, replace=False) for g in data.groups]).T.ravel()
    small = [data.frame(idx)[:2] for idx in ids]

    # Two distinct periodic cells per phase. These are timing probes, never labels.
    large = []
    for name, repeats in (("diamond", (2, 2, 4)), ("graphite", (4, 4, 1)), ("amorphous", (2, 2, 2))):
        shifts = np.array(list(product(*(range(r) for r in repeats))))
        for idx in rng.choice(data.groups[FAMILIES.index(name)], 2, replace=False):
            x, box, _ = data.frame(idx)
            pos = (x[None, :, :] + (shifts @ box)[:, None, :]).reshape(-1, 3)
            assert len(pos) == 512
            large.append((pos, np.diag(repeats) @ box))
    return {"dev20": small, "cell512": large}


def measure(step, data):
    result = {"protocol": PROTOCOL, "device": torch.cuda.get_device_name()}
    for name, inputs in workloads(data).items():

        def cycle(inputs=inputs):
            torch.cuda.synchronize()
            start = perf_counter()
            outputs = [step(pos, cell) for pos, cell in inputs]
            torch.cuda.synchronize()
            elapsed = perf_counter() - start
            for (pos, _), row in zip(inputs, outputs):
                if [v.size for v in row] != [1, pos.size, 9] or not all(
                    np.isfinite(v).all() for v in row
                ):
                    raise ValueError("Missing or invalid energy, force or virial during timing")
            return 1000 * elapsed / len(inputs)

        cycle()
        torch.cuda.reset_peak_memory_stats()
        samples = [cycle() for _ in range(5)]
        ms = float(np.median(samples))
        atoms = sum(len(pos) for pos, _ in inputs)
        result[name] = {
            "frames": len(inputs),
            "atoms": atoms,
            "ms_frame": ms,
            "repeat_ms_frame": samples,
            "atoms_s": 1000 * atoms / (len(inputs) * ms),
            "peak_allocated_MiB": torch.cuda.max_memory_allocated() / 2**20,
        }
    return result


def benchmark(net, data, dtype):
    net.eval()
    net.zero_grad(set_to_none=True)

    def step(pos, cell):
        i, j, shifts = data.edges(pos, cell, net.cutoff)
        fp = lambda x: torch.as_tensor(x, device="cuda", dtype=dtype)
        ix = lambda x: torch.as_tensor(x, device="cuda", dtype=torch.long)
        geo = (
            fp(pos),
            fp(cell[None]),
            torch.zeros(len(pos), device="cuda", dtype=torch.long),
            ix(i),
            ix(j),
            fp(shifts @ cell),
        )
        return [t.detach().cpu().numpy() for t in observable(net, geo)]

    return measure(step, data)
