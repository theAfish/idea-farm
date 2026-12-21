"""Diagnostic gates on real frames. Not a proof of global conservativity."""

import copy

import numpy as np
import torch
from frames import FAMILIES, observable


def checks(model, data):
    # Float64 separates differentiation error from cancellation of extensive energies.
    net = copy.deepcopy(model).eval().cpu().double()
    rng = np.random.default_rng(3941)
    rot = np.linalg.qr(rng.standard_normal((3, 3)))[0]
    if np.linalg.det(rot) < 0:
        rot[:, 0] *= -1
    peak = {}

    def compare(label, a, b, tol):
        delta = float(np.max(np.abs(a - b)))
        peak[label] = max(delta, peak.get(label, 0.0))
        if not np.isfinite(delta) or delta > tol:
            raise ValueError(f"{name} {label} mismatch {delta:.3g} (limit {tol:.3g})")

    def run(ids, transform=None):
        g, _ = data.batch(ids, net.cutoff, "cpu", torch.float64, transform)
        return [v.detach().numpy() for v in observable(net, g)]

    ids = [int(g[len(g) // 2]) for g in data.groups]
    energies, forces, _ = run(ids)
    off = 0
    for name, idx in zip(FAMILIES, ids):
        n = int(data.n[idx])
        e, f, v = run([idx])
        compare("batch_energy", e, energies[ids.index(idx)], 1e-6)
        compare("batch_force", f, forces[off : off + n], 1e-5)
        off += n
        compare("net_force", f.sum(0), 0, 1e-5)
        compare("stress_symmetry", v, v.transpose(0, 2, 1), 1e-5)
        perm = rng.permutation(n)
        a, b, _ = run(
            [idx], lambda x, c, perm=perm: (x[perm] @ rot + np.array([0.52, -0.36, 0.91]), c @ rot)
        )
        compare("rigid_permutation_energy", e, a, 1e-6)
        compare("rigid_permutation_force", b, f[perm] @ rot, 1e-5)

        def shift(x, c):
            x[0] += c[0] - c[1]
            return x, c

        a, b, _ = run([idx], shift)
        compare("periodic_energy", e, a, 1e-6)
        compare("periodic_force", f, b, 1e-5)
        h = 1.0e-5
        for _ in range(2):
            direction = rng.normal(size=f.shape)
            direction /= np.linalg.norm(direction)

            def move(t, idx=idx, direction=direction):
                return run([idx], lambda x, c: (x + t * direction, c))[0]

            compare("force_fd", (move(-h) - move(h)) / (2 * h), np.sum(f * direction), 2e-4)
        strain = rng.normal(size=(3, 3))
        strain = (strain + strain.T) / 6

        def deform(t, idx=idx, strain=strain):
            m = np.eye(3) + t * strain
            return run([idx], lambda x, c: (x @ m, c @ m))[0]

        compare("virial_fd", (deform(-h) - deform(h)) / (2 * h), np.sum(v[0] * strain), 3e-4)
    return peak
