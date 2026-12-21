import torch
from torch import nn


class Potential(nn.Module):
    """Condition each bond on both axial projections and inter-site tensor overlaps."""

    cutoff = 4.5

    def __init__(self):
        super().__init__()
        self.register_buffer(
            "ix", torch.tensor([0, 1, 2, 3, 1, 2, 3, 1, 1, 2, 1, 2, 3, 1, 1, 2, 2, 3, 3, 1])
        )
        self.register_buffer(
            "iy", torch.tensor([0, 0, 0, 0, 1, 2, 3, 2, 3, 3, 1, 2, 3, 1, 1, 2, 2, 3, 3, 2])
        )
        self.register_buffer(
            "iz", torch.tensor([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 2, 3, 1, 3, 1, 2, 3])
        )
        self.register_buffer(
            "scale", torch.tensor([1.0] * 7 + [2.0] * 3 + [1.0] * 3 + [3.0] * 6 + [6.0])
        )
        red = torch.zeros(20, 4)
        red[0, 0] = 1
        red[1:4, 1] = 1
        red[4:10, 2] = 1
        red[10:, 3] = 1
        self.register_buffer("reduce_rank", red)
        self.centers = nn.Parameter(
            torch.cat((torch.linspace(0.7, 2.4, 16), torch.linspace(2.6, 4.4, 8)))
        )
        self.log_width = nn.Parameter(torch.tensor([16.0] * 16 + [6.0] * 8).log())
        self.radial = nn.Linear(24, 16, bias=False)
        self.bond = nn.Sequential(
            nn.Linear(216, 128), nn.SiLU(), nn.Linear(128, 128), nn.SiLU(), nn.Linear(128, 32)
        )
        self.mix = nn.Linear(48, 128, bias=False)
        self.net = nn.Sequential(
            nn.Linear(504, 256), nn.SiLU(), nn.Linear(256, 160), nn.SiLU(), nn.Linear(160, 1)
        )
        self.offset = nn.Parameter(torch.tensor(-7.0))
        self.pair = nn.Parameter(torch.zeros(24))

    @staticmethod
    def cut(x):
        t = x.clamp(0.0, 1.0)
        return (1 - t).pow(3) * (1 + 3 * t + 6 * t * t)

    def forward(self, pos, cell, owner, i, j, d):
        n = len(pos)
        r = d.square().sum(-1).add(1e-16).sqrt()
        basis = torch.exp(-self.log_width.exp() * (r[:, None] - self.centers).square())
        b = basis * self.cut(r / self.cutoff)[:, None]
        u = torch.cat((torch.ones_like(r[:, None]), d / r[:, None]), -1)
        h = (
            u.index_select(1, self.ix)
            * u.index_select(1, self.iy)
            * u.index_select(1, self.iz)
            * self.scale.sqrt()
        )
        edge = torch.cat((b, (self.radial(b)[:, :, None] * h[:, None, :]).flatten(1)), -1)
        density = pos.new_zeros((n, 344)).index_add(0, i, edge) * 0.5
        rho = density[:, :24]
        m = density[:, 24:].reshape(n, 16, 20)

        # On a directed bond use a common axis for both ends. Odd ranks change sign on reversal.
        short = torch.nonzero(r < 3.15).flatten()
        src, dst = i[short], j[short]
        left, right = m[src], m[dst]
        ray = h[short, None, :]
        prod = torch.cat((left * ray, right * ray, left * right), 1)
        bond_inputs = torch.cat((basis[short], (prod @ self.reduce_rank).flatten(1)), 1)
        amplitudes = self.bond(bond_inputs) * self.cut((r[short] - 1.55) / 1.6)[:, None]
        m2 = pos.new_zeros((n, 32, 20)).index_add(0, src, amplitudes[:, :, None] * ray) * 0.5
        both = torch.cat((m, m2), 1)
        a, c = self.mix(both.transpose(1, 2)).chunk(2, -1)
        inv = torch.cat((both.square(), (a * c).transpose(1, 2)), 1) @ self.reduce_rank
        features = torch.cat((rho, m2[:, :, 0], inv.flatten(1)), 1)
        atom = self.net(features).squeeze(-1) + self.offset + rho @ self.pair
        return pos.new_zeros(len(cell)).index_add(0, owner, atom)
