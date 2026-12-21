"""Independent example only. Replace the entire energy function for a new hypothesis."""

import torch
from torch import nn


class Potential(nn.Module):
    cutoff = 4.25  # angstrom. Rebuilds neighbors for every batch.

    def __init__(self):
        super().__init__()
        self.register_buffer("centers", torch.linspace(1.0, 4.1, 12))
        self.width = nn.Parameter(torch.tensor(7.0))
        self.head = nn.Sequential(
            nn.Linear(24, 48), nn.SiLU(), nn.Linear(48, 32), nn.SiLU(), nn.Linear(32, 1)
        )
        self.bias = nn.Parameter(torch.tensor(-8.8))

    def forward(self, pos, cell, owner, i, j, d):
        distance = torch.linalg.vector_norm(d, dim=1, keepdim=True)
        x = (distance / self.cutoff).clamp(max=1)
        envelope = (1 - x) ** 3 * (1 + 3 * x + 6 * x * x)
        weight = torch.exp(-self.width.abs() * (distance - self.centers) ** 2) * envelope
        unit = d / distance.clamp_min(1.0e-8)
        # Scalar neighbor density and squared first angular moment.
        density = pos.new_zeros(len(pos), weight.shape[1]).index_add(0, i, weight)
        moments = pos.new_zeros(len(pos), weight.shape[1], 3).index_add(
            0, i, weight[:, :, None] * unit[:, None, :]
        )
        features = torch.cat((density, moments.square().sum(-1)), dim=1)
        atom = self.head(features).flatten() + self.bias
        return pos.new_zeros(len(cell)).index_add(0, owner, atom)
