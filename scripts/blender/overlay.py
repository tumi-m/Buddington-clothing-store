"""Pressed pieces laid on settled cloth: lapels, pockets, plackets, tapes.

Each is drawn on the flat pattern of the panel it sits on, then carried through
the panel's own flat-to-draped mapping, so it follows every fold underneath.
"""
import numpy as np
from scipy.spatial import cKDTree
from pattern import Panel
from meshing import vertex_normals


class Carrier:
    """Maps pattern points on one panel to the draped surface."""

    def __init__(self, flat, f, x, n):
        self.flat, self.f, self.x, self.n = flat, f, x, n
        self.c = cKDTree(flat[f].mean(1))
        a = flat[f]
        self.o = a[:, 0]
        self.m = np.stack([a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]], -1)
        self.inv = np.linalg.inv(self.m)

    def bary(self, q, k=12):
        _, idx = self.c.query(q, k=k)
        best = np.full(len(q), 1e9)
        tri = np.zeros(len(q), int)
        bc = np.zeros((len(q), 3))
        for j in range(k):
            t = idx[:, j]
            uv = np.einsum('nij,nj->ni', self.inv[t], q - self.o[t])
            b = np.c_[1 - uv.sum(1), uv]
            out = np.maximum(-b, 0).max(1)
            m = out < best
            best[m], tri[m], bc[m] = out[m], t[m], b[m]
        bc = np.clip(bc, -0.12, 1.12)
        return tri, bc / bc.sum(1, keepdims=True)

    def __call__(self, q, off):
        t, b = self.bary(q)
        p = np.einsum('nk,nkc->nc', b, self.x[self.f[t]])
        n = np.einsum('nk,nkc->nc', b, self.n[self.f[t]])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        return p + n * np.asarray(off)[:, None], n


def patch(carrier, outline, h, lift=0.0032, sink=0.0006, dome=0.0, counts=None):
    """A flat piece with a soft rounded edge that closes onto the cloth."""
    p = Panel('patch', {str(i): np.array([a, b]) for i, (a, b) in enumerate(zip(outline, np.roll(outline, -1, 0)))},
              lambda q: np.c_[q, 0 * q[:, 0]], h, counts or 'edge')
    q, f = p.flat, p.f
    ring = []
    for nm in p.idx:
        ring += p.idx[nm][:-1]
    ring = np.array(ring)
    d = np.min(np.linalg.norm(q[:, None] - q[ring][None], axis=2), axis=1)
    up = lift(q) if callable(lift) else np.full(len(q), lift)
    top, _ = carrier(q, up + dome * np.clip(d / 0.02, 0, 1))
    lift = float(np.median(up))
    c = q[ring].mean(0)
    out = q[ring] - c
    # the wall flares a little so the edge reads as turned cloth, not cut card
    tang = np.roll(q[ring], -1, 0) - np.roll(q[ring], 1, 0)
    nrm = np.stack([tang[:, 1], -tang[:, 0]], 1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9
    nrm *= np.sign((nrm * out).sum(1, keepdims=True) + 1e-9)
    low, _ = carrier(q[ring] + nrm * lift * 0.35, np.full(len(ring), sink))
    n0 = len(q)
    m = len(ring)
    walls = []
    a = p.flat[ring]
    area = 0.5 * np.sum(a[:, 0] * np.roll(a[:, 1], -1) - np.roll(a[:, 0], -1) * a[:, 1])
    for i in range(m):
        j = (i + 1) % m
        r0, r1, l0, l1 = ring[i], ring[j], n0 + i, n0 + j
        walls += [(r0, l0, l1), (r0, l1, r1)] if area > 0 else [(r0, l1, l0), (r0, r1, l1)]
    return np.r_[top, low], np.r_[q, q[ring] + nrm * lift * 0.35], np.r_[f, np.array(walls)]


def strip(points, width, h):
    """Outline of a constant-width band along a polyline (for tapes)."""
    pts = np.asarray(points, float)
    t = np.gradient(pts, axis=0)
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    return np.r_[pts + n * width / 2, (pts - n * width / 2)[::-1]]
