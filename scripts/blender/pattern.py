"""Flat pattern pieces: drafted curves, meshed, placed round the body, sewn."""
import zlib
import numpy as np
from scipy.spatial import Delaunay


def bez(p0, p1, p2, p3, n=48):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = map(np.asarray, (p0, p1, p2, p3))
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3


def line(a, b, n=2):
    t = np.linspace(0, 1, n)[:, None]
    return np.asarray(a) * (1 - t) + np.asarray(b) * t


def length(c):
    return np.linalg.norm(np.diff(c, axis=0), axis=1).sum()


def resample(c, n):
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    q = np.linspace(0, s[-1], n)
    return np.stack([np.interp(q, s, c[:, k]) for k in range(2)], 1)


def mirror_x(c):
    return c[::-1] * np.array([-1.0, 1.0])


def inside(poly, p):
    x, y = p[:, 0], p[:, 1]
    r = np.zeros(len(p), bool)
    a, b = poly, np.roll(poly, -1, 0)
    for (x0, y0), (x1, y1) in zip(a, b):
        c = (y0 > y) != (y1 > y)
        with np.errstate(divide='ignore', invalid='ignore'):
            r ^= c & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
    return r


def seg_dist(poly, p):
    a, b = poly, np.roll(poly, -1, 0)
    d = np.full(len(p), 1e9)
    for q0, q1 in zip(a, b):
        ab = q1 - q0
        t = np.clip(((p - q0) @ ab) / max(ab @ ab, 1e-12), 0, 1)
        d = np.minimum(d, np.linalg.norm(p - (q0 + t[:, None] * ab), axis=1))
    return d


class Panel:
    """`edges` is an ordered dict of name -> polyline; consecutive edges share
    endpoints and together close the outline counter-clockwise."""

    def __init__(self, name, edges, place, h, counts=None, part=0, creases=(), points=None):
        self.name, self.part = name, part
        loose = counts == 'edge'
        counts = {} if loose else (counts or {})
        pts, self.idx, k = [], {}, 0
        names = list(edges)
        for nm in names:
            c = np.asarray(edges[nm], float)
            n = max(2, int(round(length(c) / h)) + 1) if loose else counts.get(nm, max(3, int(round(length(c) / h)) + 1))
            r = resample(c, n)
            self.idx[nm] = list(range(k, k + n - 1))
            pts.append(r[:-1])
            k += n - 1
        ring = np.concatenate(pts)
        for i, nm in enumerate(names):
            self.idx[nm].append(self.idx[names[(i + 1) % len(names)]][0])
        lo, hi = ring.min(0), ring.max(0)
        ys = np.arange(lo[1], hi[1], h * np.sqrt(3) / 2)
        g = np.concatenate([np.stack([np.arange(lo[0] + (h / 2 if j % 2 else 0), hi[0], h),
                                      np.full(len(np.arange(lo[0] + (h / 2 if j % 2 else 0), hi[0], h)), y)], 1)
                            for j, y in enumerate(ys)])
        rng = np.random.default_rng(zlib.crc32(name.encode()))
        g = g + rng.normal(0, h * 0.06, g.shape)
        g = g[inside(ring, g)]
        g = g[seg_dist(ring, g) > h * 0.62]
        # A crease is a row of vertices the mesh may not cross, so a fold line
        # bends between triangles instead of through them.
        for c in creases:
            r = resample(np.asarray(c, float), max(2, int(round(length(np.asarray(c, float)) / (h * 0.8))) + 1))
            r = r[inside(ring, r) & (seg_dist(ring, r) > h * 0.35)]
            if len(r):
                d = np.min(np.linalg.norm(g[:, None] - r[None], axis=2), axis=1)
                g = np.concatenate([g[d > h * 0.62], r])
        # Points the mesh must have, wherever the grid would have put its own.
        if points is not None and len(points):
            r = np.asarray(points, float)
            r = r[inside(ring, r) & (seg_dist(ring, r) > h * 0.20)]
            d = np.min(np.linalg.norm(g[:, None] - r[None], axis=2), axis=1)
            g = np.concatenate([g[d > h * 0.62], r])
        self.flat = np.concatenate([ring, g])
        tri = Delaunay(self.flat).simplices
        c = self.flat[tri].mean(1)
        tri = tri[inside(ring, c)]
        a = self.flat[tri]
        area = (a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 1, 1] - a[:, 0, 1]) * (a[:, 2, 0] - a[:, 0, 0])
        tri[area < 0] = tri[area < 0][:, ::-1]
        self.f = tri[np.abs(area) > h * h * 0.02]
        self.x = place(self.flat)


class Garment:
    def __init__(self):
        self.panels, self.seams = [], []

    def add(self, p):
        self.panels.append(p)
        return p

    def sew(self, a, ea, b, eb, flip=False):
        self.seams.append((a, ea, b, eb, flip))

    def assemble(self):
        off, o = {}, 0
        for p in self.panels:
            off[p.name] = o
            o += len(p.flat)
        self.off = off
        x = np.concatenate([p.x for p in self.panels])
        flat = np.concatenate([np.c_[p.flat, np.full(len(p.flat), i * 10.0)] for i, p in enumerate(self.panels)])
        f = np.concatenate([p.f + off[p.name] for p in self.panels])
        part = np.concatenate([np.full(len(p.flat), i) for i, p in enumerate(self.panels)])
        sew = []
        for a, ea, b, eb, flip in self.seams:
            ia, ib = a.idx[ea], b.idx[eb]
            assert len(ia) == len(ib), (a.name, ea, len(ia), b.name, eb, len(ib))
            sew += [(off[a.name] + i, off[b.name] + j) for i, j in zip(ia, ib[::-1] if flip else ib)]
        # layers that move as one: matched by where they lie on their own panels
        for a, qa, b, qb in getattr(self, 'joined', ()):
            for p, q in zip(qa, qb):
                i, j = np.argmin(np.linalg.norm(a.flat - p, axis=1)), np.argmin(np.linalg.norm(b.flat - q, axis=1))
                assert np.linalg.norm(a.flat[i] - p) + np.linalg.norm(b.flat[j] - q) < 1e-4, (p, q)
                sew.append((off[a.name] + i, off[b.name] + j))
        return x, flat, f, part, np.array(sew, np.int64)
