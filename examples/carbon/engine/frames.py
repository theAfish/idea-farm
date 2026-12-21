"""Ragged all-carbon frames. Cells and Cartesian positions use row vectors, in Å."""

import json
from pathlib import Path

import numpy as np
import torch
from vesin import NeighborList

ROOT = Path(__file__).resolve().parent.parent
INDEX = json.loads((ROOT / "data/index.json").read_text(encoding="utf8"))
FAMILIES = INDEX["family_names"]


class Frames:
    def __init__(self, split):
        self.split = split
        with np.load(ROOT / f"data/{split}.npz", allow_pickle=False) as f:
            self.n, self.family, self.cell, self.pos, self.energy, self.force, self.virial = (
                f[k] for k in ("n", "family", "cell", "pos", "energy", "force", "virial")
            )
        self.offset = np.r_[0, np.cumsum(self.n)]
        self.groups = [np.flatnonzero(self.family == i) for i in range(len(FAMILIES))]
        assert len(self.n) == INDEX[split]["frames"] == sum(map(len, self.groups))
        assert self.offset[-1] == len(self.pos) == len(self.force)
        self._nl = {}

    def sample(self, rng, batch):
        # Every family has equal probability. This changes neither split nor labels.
        groups = rng.integers(len(self.groups), size=batch)
        return np.array([g[rng.integers(len(g))] for g in (self.groups[i] for i in groups)])

    def evaluation(self, per_family):
        rng = np.random.default_rng(14831)
        return np.concatenate(
            [rng.permutation(g)[:per_family] if per_family else g for g in self.groups]
        )

    def frame(self, i):
        lo, hi = self.offset[i : i + 2]
        return self.pos[lo:hi], self.cell[i], self.force[lo:hi]

    def edges(self, xyz, box, cutoff):
        if cutoff not in self._nl:
            self._nl[cutoff] = NeighborList(cutoff=float(cutoff), full_list=True)
        # Return distinct periodic images, including nonzero self images in tiny cells.
        i, j, S = self._nl[cutoff].compute(
            points=xyz, box=box, periodic=True, quantities="ijS", copy=True
        )
        return i.astype(np.int64), j.astype(np.int64), S

    def batch(self, ids, cutoff, device, dtype, transform=None):
        frames, src, dst, shifts, forces, boxes = [], [], [], [], [], []
        start = 0
        for idx in ids:
            xyz, box, f = self.frame(idx)
            if transform is not None:
                xyz, box = transform(xyz.copy(), box.copy())
            i, j, S = self.edges(xyz, box, cutoff)
            frames.append(xyz)
            boxes.append(box)
            forces.append(f)
            src.append(i + start)
            dst.append(j + start)
            shifts.append(S @ box)
            start += len(xyz)

        def fp(x):
            return torch.as_tensor(np.asarray(x), device=device, dtype=dtype)

        def ix(x):
            return torch.as_tensor(x, device=device, dtype=torch.long)

        atoms = np.repeat(np.arange(len(ids)), self.n[ids])
        geometry = (
            fp(np.concatenate(frames)),
            fp(boxes),
            ix(atoms),
            ix(np.concatenate(src)),
            ix(np.concatenate(dst)),
            fp(np.concatenate(shifts)),
        )
        labels = (
            fp(self.energy[ids]),
            fp(np.concatenate(forces)),
            fp(self.virial[ids]),
            fp(self.n[ids]),
        )
        return geometry, labels


def observable(model, geometry, train=False):
    """Energy in eV, force in eV/Å, virial = -dE/d(strain) in eV."""
    pos, box, owner, i, j, shift = geometry
    pos = pos.detach().requires_grad_(True)
    strain = box.new_zeros(box.shape, requires_grad=True)
    # Deform both lattice and positions together. Do not differentiate a fixed Cartesian offset.
    r = pos[j] - pos[i] + shift
    d = r + torch.bmm(r[:, None, :], strain[owner[i]]).squeeze(1)
    cells = box + torch.bmm(box, strain)
    coords = pos + torch.bmm(pos[:, None, :], strain[owner]).squeeze(1)
    e = model(coords, cells, owner, i, j, d)
    if e.shape != (len(box),):
        raise ValueError("forward must return one scalar total energy per frame")
    grad, vir = torch.autograd.grad(-e.sum(), (pos, strain), create_graph=train)
    return e, grad, vir
