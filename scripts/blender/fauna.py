"""Hippos and Nguni cattle, sculpted as implicit surfaces and baked to real-time GLB.

    python fauna.py hippo            public/world/hippo.glb
    python fauna.py nguni            public/world/nguni.glb and nguni-hide-{a,b,c}.webp
    python fauna.py all --size 512   quick pass

An animal is a list of lofts: spines with elliptical sections measured at
anatomical stations, blended with smooth unions, then carved with soft brushes
for bone, muscle and skin folds. The field is polygonised, decimated and
unwrapped; every texel is projected back onto the field for its normal,
occlusion and pigment. Metres, y up, facing +x, right flank toward +z.

Needs bpy (decimation), numpy, scipy, numba, scikit-image, pillow and xatlas.
A full pass takes about five minutes per animal on two threads.
"""
import argparse
import io
import json
import os
import struct
import sys

import numpy as np

os.environ.setdefault('NUMBA_NUM_THREADS', '2')
from numba import njit, prange  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, '..', '..', 'public', 'world'))

UNION, CARVE, BRUSH, GROUP, MERGE, GBRUSH, FLOOR = range(7)


# ── Field ────────────────────────────────────────────────────────────────────
@njit(cache=True, fastmath=True)
def _smin(a, b, k):
    h = max(k - abs(a - b), 0.0) / k if k > 0 else 0.0
    return min(a, b) - h * h * k * 0.25


@njit(cache=True, fastmath=True)
def along(p, L, i):
    return (p[0] - L[i, 0]) * L[i, 9] + (p[1] - L[i, 1]) * L[i, 10] + (p[2] - L[i, 2]) * L[i, 11]


@njit(cache=True, fastmath=True)
def _coords(p, L, i0, i1):
    """Nearest station on the spine: index, blend, up, side and overshoot past an end."""
    best, bi, bs = 1e18, i0, 0.0
    for i in range(i0, i1 - 1):
        dx, dy, dz = L[i + 1, 0] - L[i, 0], L[i + 1, 1] - L[i, 1], L[i + 1, 2] - L[i, 2]
        vx, vy, vz = p[0] - L[i, 0], p[1] - L[i, 1], p[2] - L[i, 2]
        s = (vx * dx + vy * dy + vz * dz) / (dx * dx + dy * dy + dz * dz + 1e-12)
        s = min(max(s, 0.0), 1.0)
        ex, ey, ez = vx - s * dx, vy - s * dy, vz - s * dz
        e = ex * ex + ey * ey + ez * ez
        if e < best:
            best, bi, bs = e, i, s
    # Settle on the station whose interpolated tangent plane holds p, so sections turn
    # continuously and curved spines do not facet.
    ax = 0.0
    for _ in range(60):
        g0 = along(p, L, bi)
        if g0 < 0:
            if bi == i0:
                bs, ax = 0.0, g0
                break
            bi -= 1
            continue
        g1 = along(p, L, bi + 1)
        if g1 > 0:
            if bi == i1 - 2:
                bs, ax = 1.0, g1
                break
            bi += 1
            continue
        bs = g0 / (g0 - g1 + 1e-12)
        break
    a, b = 1 - bs, bs
    v0 = p[0] - (a * L[bi, 0] + b * L[bi + 1, 0])
    v1 = p[1] - (a * L[bi, 1] + b * L[bi + 1, 1])
    v2 = p[2] - (a * L[bi, 2] + b * L[bi + 1, 2])
    u = sum3(v0, v1, v2, a, b, L, bi, 3)
    w = sum3(v0, v1, v2, a, b, L, bi, 6)
    return bi, bs, u, w, ax


@njit(cache=True, fastmath=True)
def sum3(v0, v1, v2, a, b, L, i, c):
    return (v0 * (a * L[i, c] + b * L[i + 1, c]) + v1 * (a * L[i, c + 1] + b * L[i + 1, c + 1])
            + v2 * (a * L[i, c + 2] + b * L[i + 1, c + 2]))


@njit(cache=True, fastmath=True)
def _loft(p, L, i0, i1, cap0, cap1):
    """Radial distance to the section and the normalised radius (1 on the surface)."""
    i, s, u, w, ax = _coords(p, L, i0, i1)
    a, b = 1 - s, s
    up = 12 if u > 0 else 13
    ru = a * L[i, up] + b * L[i + 1, up]
    rw = a * L[i, 14] + b * L[i + 1, 14]
    n = a * L[i, up + 3] + b * L[i + 1, up + 3]
    r = np.sqrt(u * u + w * w + ax * ax)
    if r < 1e-7:
        return -min(ru, rw), 0.0
    uu, ww = abs(u) / r / ru, abs(w) / r / rw
    q = np.sqrt(uu * uu + ww * ww) if n == 2.0 else (uu ** n + ww ** n) ** (1 / n)
    if ax != 0:
        c = ax / r / (cap1 if ax > 0 else cap0)
        q = np.sqrt(q * q + c * c)
    return r - 1 / q, r * q


@njit(cache=True, fastmath=True)
def _field(p, L, S, B, O, V, cull):
    D, G = 1e3, 1e3
    for o in range(O.shape[0]):
        op, li, val = O[o, 0], O[o, 1], V[o]
        if op == GROUP:
            G = 1e3
            continue
        if op == MERGE:
            D = _smin(D, G, val)
            continue
        if op == FLOOR:
            D = -_smin(-D, p[1], val)
            continue
        ex = max(B[li, 0] - p[0], p[0] - B[li, 3], 0.0)
        ey = max(B[li, 1] - p[1], p[1] - B[li, 4], 0.0)
        ez = max(B[li, 2] - p[2], p[2] - B[li, 5], 0.0)
        e2 = ex * ex + ey * ey + ez * ez
        if op == BRUSH or op == GBRUSH:
            if e2 > 0:
                continue
        elif cull > 0 and e2 > (cull + val) ** 2:
            continue
        d, q = _loft(p, L, S[li, 0], S[li, 1], B[li, 6], B[li, 7])
        if op == UNION:
            G = _smin(G, d, val)
        elif op == CARVE:
            G = -_smin(-G, d, val)
        elif q < 1:
            f = (1 - q * q) ** 2 * val
            if op == GBRUSH:
                G -= f
            else:
                D -= f
    return D


@njit(cache=True, parallel=True, fastmath=True)
def _eval(P, L, S, B, O, V, cull):
    out = np.empty(P.shape[0])
    for i in prange(P.shape[0]):
        out[i] = _field(P[i], L, S, B, O, V, cull)
    return out


@njit(cache=True, parallel=True, fastmath=True)
def _grid(lo, h, nb, L, S, B, O, V):
    """Blocks of 4 cells; only blocks the surface can reach are filled at full rate."""
    m, n = 4, nb * 4 + 1
    F = np.empty((n[0], n[1], n[2]), np.float32)
    C = np.empty((nb[0], nb[1], nb[2]))
    for i in prange(nb[0]):
        for j in range(nb[1]):
            for k in range(nb[2]):
                p = np.array([lo[0] + (i * m + 2) * h, lo[1] + (j * m + 2) * h, lo[2] + (k * m + 2) * h])
                C[i, j, k] = _field(p, L, S, B, O, V, 0.0)
    reach = 13 * h
    for x in prange(n[0]):
        i = min(x // m, nb[0] - 1)
        for y in range(n[1]):
            j = min(y // m, nb[1] - 1)
            for z in range(n[2]):
                k = min(z // m, nb[2] - 1)
                near = 1e9
                for a in range(max(i - (x % m == 0), 0), i + 1):
                    for b in range(max(j - (y % m == 0), 0), j + 1):
                        for c in range(max(k - (z % m == 0), 0), k + 1):
                            near = min(near, abs(C[a, b, c]))
                if near > reach:
                    F[x, y, z] = C[i, j, k] - np.sign(C[i, j, k]) * 4 * h
                else:
                    p = np.array([lo[0] + x * h, lo[1] + y * h, lo[2] + z * h])
                    F[x, y, z] = _field(p, L, S, B, O, V, reach)
    return F


@njit(cache=True, parallel=True, fastmath=True)
def _carry(P, La, Lb, S, B, O, V, tau):
    """Move points on pose A to pose B: same station and section offset, blended by nearness."""
    out = np.empty_like(P)
    for i in prange(P.shape[0]):
        p = P[i]
        dm = 1e9
        for o in range(O.shape[0]):
            if O[o, 0] == UNION:
                li = O[o, 1]
                d, q = _loft(p, La, S[li, 0], S[li, 1], B[li, 6], B[li, 7])
                dm = min(dm, d)
        W, c = 0.0, np.zeros(3)
        for o in range(O.shape[0]):
            if O[o, 0] == UNION:
                li = O[o, 1]
                d, q = _loft(p, La, S[li, 0], S[li, 1], B[li, 6], B[li, 7])
                w = np.exp(-(d - dm) / tau)
                if w < 1e-4:
                    continue
                j, s, u, v, ax = _coords(p, La, S[li, 0], S[li, 1])
                for k in range(3):
                    c[k] += w * ((1 - s) * (Lb[j, k] + u * Lb[j, 3 + k] + v * Lb[j, 6 + k] + ax * Lb[j, 9 + k])
                                 + s * (Lb[j + 1, k] + u * Lb[j + 1, 3 + k] + v * Lb[j + 1, 6 + k] + ax * Lb[j + 1, 9 + k]))
                W += w
        out[i] = c / W
    return out


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def spline(P, m):
    """Centripetal Catmull-Rom through the rows of P (position in the first three columns)."""
    P = np.asarray(P, float)
    if len(P) == 2:
        return P[0] + (P[1] - P[0]) * np.linspace(0, 1, max(m, 2))[:, None]
    from scipy.interpolate import PchipInterpolator
    t = np.r_[0, np.cumsum(np.maximum(np.linalg.norm(np.diff(P[:, :3], axis=0), axis=1), 1e-4) ** 0.75)]
    return PchipInterpolator(t, P)(np.linspace(0, t[-1], m))


class Sculpt:
    """Ordered list of lofts and operations. Poses of one animal share the same order."""

    def __init__(self):
        self.L, self.S, self.B, self.O, self.V, self.n = [], [], [], [], [], 0
        self.frames, self.tags = {}, {}

    def loft(self, pts, r, up=(0, 1, 0), caps=None, m=None):
        """r rows: (up, down, side[, n_up, n_down]). up: one vector or one per station."""
        pts = np.asarray(pts, float)
        r = np.asarray(r, float)
        if r.ndim == 1:
            r = np.tile(r, (len(pts), 1))
        if r.shape[1] == 3:
            r = np.c_[r, np.full((len(r), 2), 2.0)]
        up = np.asarray(up, float)
        up = np.tile(up, (len(pts), 1)) if up.ndim == 1 else up
        m = m or (2 if len(pts) == 2 else 6 * (len(pts) - 1) + 1)
        q = spline(np.c_[pts, unit(up), r], m)
        c, u, rr = q[:, :3], q[:, 3:6], q[:, 6:]
        t = unit(np.gradient(c, axis=0))
        # Section planes must not cross inside the flesh, so they turn no faster than the
        # section is wide.
        ds = np.linalg.norm(np.diff(c, axis=0), axis=1)
        wide = np.maximum(rr[1:, :3].max(1), rr[:-1, :3].max(1)) * 1.7 + 0.02
        for _ in range(200):
            if m < 4 or np.all(np.linalg.norm(np.diff(t, axis=0), axis=1) * wide < ds):
                break
            t[1:-1] = unit(t[:-2] + 2 * t[1:-1] + t[2:])
            t[0], t[-1] = unit(t[0] + t[1]), unit(t[-1] + t[-2])
        u = unit(u - t * (u * t).sum(1, keepdims=True))
        w = np.cross(t, u)
        cap = caps if caps is not None else (rr[0, :3].mean(), rr[-1, :3].mean())
        ext = np.maximum(rr[:, :3].max(1), max(cap))[:, None]
        self.L.append(np.c_[c, u, w, t, rr])
        self.S.append((self.n, self.n + m))
        self.B.append(np.r_[(c - ext).min(0), (c + ext).max(0), cap[0], cap[1]])
        self.n += m
        self._arr = None
        return len(self.S) - 1

    def ball(self, c, r, x=(1, 0, 0), up=(0, 1, 0)):
        """Ellipsoid with radii r along (x, up, x cross up)."""
        c, x = np.asarray(c, float), unit(x)
        e = 1e-3 * r[0]
        return self.loft([c - x * e, c + x * e], (r[1], r[1], r[2]), up, (r[0], r[0]))

    def op(self, code, li=-1, v=0.0):
        self.O.append((code, li))
        self.V.append(v)
        self._arr = None

    def add(self, li, k, tag=None):
        self.op(UNION, li, k)
        if tag:
            self.tags.setdefault(tag, []).append(li)

    def cut(self, li, k):
        self.op(CARVE, li, k)

    def swell(self, li, h):
        self.op(BRUSH, li, h)

    def gswell(self, li, h):
        self.op(GBRUSH, li, h)

    def enlarge(self, i0, o, s):
        """Scale every loft from i0 on about the point o."""
        for i in range(i0, len(self.S)):
            self.L[i][:, :3] = o + (self.L[i][:, :3] - o) * s
            self.L[i][:, 12:15] *= s
            for k in (0, 3):
                self.B[i][k:k + 3] = o + (self.B[i][k:k + 3] - o) * s
            self.B[i][6:] *= s
        self._arr = None

    @property
    def arr(self):
        if self._arr is None:
            self._arr = (np.ascontiguousarray(np.vstack(self.L)), np.array(self.S, np.int64), np.array(self.B),
                         np.array(self.O, np.int64), np.array(self.V, float))
        return self._arr

    def __call__(self, P, cull=0.25):
        return _eval(np.ascontiguousarray(P, dtype=float), *self.arr, cull)

    def part(self, tag, P):
        """Distance to the lofts carrying a tag."""
        L, S, B = self.arr[:3]
        return _part(np.ascontiguousarray(P, dtype=float), np.array(self.tags[tag]), L, S, B)

    def on(self, tag, P, soft=.004):
        """1 on the surface of the tagged lofts, fading out over about soft metres."""
        return ss(soft * 1.4, soft * .3, self.part(tag, P))

    def grad(self, P, e=0.002):
        k = np.array([[1, -1, -1], [-1, -1, 1], [-1, 1, -1], [1, 1, 1]], float)
        return sum(self(P + a * e)[:, None] * a for a in k) / (4 * e)

    def project(self, P, steps=4, limit=0.03):
        P = np.array(P, float)
        for _ in range(steps):
            g = self.grad(P)
            d = self(P) / np.maximum((g * g).sum(1), 0.05)
            P -= np.clip(d, -limit, limit)[:, None] * g
        return P

    def carry(self, other, P, tau=0.02):
        L, S, B, O, V = self.arr
        return _carry(np.ascontiguousarray(P, dtype=float), L, other.arr[0], S, B, O, V, tau)

    def bounds(self, pad=0.05):
        B = self.arr[2][[o[1] for o in self.O if o[0] == UNION]]
        return B[:, :3].min(0) - pad, B[:, 3:6].max(0) + pad

    def volume(self, h, ylo=None):
        lo, hi = self.bounds()
        if ylo is not None:
            lo[1] = ylo
        nb = np.ceil((hi - lo) / (4 * h)).astype(np.int64)
        return lo, _grid(lo, h, nb, *self.arr)

    def mesh(self, h, ylo=None):
        from skimage.measure import marching_cubes
        lo, F = self.volume(h, ylo)
        F = np.pad(F, 1, constant_values=1.0)
        v, f, _, _ = marching_cubes(F, 0.0)
        v = (v - 1) * h + lo
        return v, f.astype(np.int64)


class Frame:
    """Rigid frame. pitch lifts +x, yaw turns +x toward +z, roll tips the crown toward +z."""

    def __init__(self, o, pitch=0, yaw=0, roll=0):
        p, y, r = np.radians([pitch, yaw, roll])
        x = np.array([np.cos(p) * np.cos(y), np.sin(p), np.cos(p) * np.sin(y)])
        z = np.array([-np.sin(y), 0, np.cos(y)])
        u = np.cross(z, x)
        u, z = u * np.cos(r) + z * np.sin(r), z * np.cos(r) - u * np.sin(r)
        self.o, self.R = np.asarray(o, float), np.stack([x, u, z], 1)

    def __call__(self, p):
        return self.o + np.asarray(p, float) @ self.R.T

    def d(self, v):
        return np.asarray(v, float) @ self.R.T

    def inv(self, p):
        return (np.asarray(p) - self.o) @ self.R


# ── Legs ─────────────────────────────────────────────────────────────────────
def swing(st, pivots, angles, top=0.80, sole=None):
    """Pose leg stations in the sagittal plane.

    st rows: x, y, z, segment, then radii. angles are degrees, positive carries the
    foot forward, accumulated down the limb. Stations below `top` are then scaled
    vertically so the sole lands on y=0."""
    st = np.asarray(st, float)
    P = st[:, :3].copy()
    up = np.tile([1.0, 0, 0], (len(P), 1))
    piv = [np.array(q, float) for q in pivots]
    for s, a in enumerate(np.radians(angles)):
        R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
        m = st[:, 3] >= s
        P[m, :2] = (P[m, :2] - piv[s]) @ R.T + piv[s]
        up[m, :2] = up[m, :2] @ R.T
        for k in range(s + 1, len(piv)):
            piv[k] = R @ (piv[k] - piv[s]) + piv[s]
    if sole is not None:
        y0 = P[sole, 1]
        m = P[:, 1] < top
        P[m, 1] = (P[m, 1] - y0) * top / (top - y0)
    return P, up


# ── Nguni ────────────────────────────────────────────────────────────────────
FORE = [  # x, y, z, segment, front, back, side
    [.480, .840, .125, 0, .090, .105, .074],
    [.468, .755, .128, 0, .086, .092, .070],
    [.468, .670, .126, 0, .068, .068, .056],
    [.473, .585, .122, 0, .052, .049, .045],
    [.478, .510, .119, 0, .042, .038, .037],
    [.480, .450, .117, 0, .045, .038, .040],
    [.480, .410, .116, 1, .044, .040, .040],
    [.478, .365, .115, 1, .031, .035, .031],
    [.476, .290, .114, 1, .025, .033, .024],
    [.476, .215, .114, 1, .027, .036, .026],
    [.477, .168, .114, 1, .034, .043, .035],
    [.490, .120, .114, 2, .028, .033, .031],
    [.503, .075, .114, 3, .034, .036, .038],
    [.510, .000, .114, 3, .034, .036, .038]]
FORE_PIV = [(.50, .86), (.480, .425), (.477, .168), (.503, .075)]
HIND = [
    [-.400, .880, .150, 0, .130, .240, .085],
    [-.385, .790, .150, 0, .085, .235, .078],
    [-.440, .705, .140, 0, .085, .175, .062],
    [-.525, .625, .130, 0, .066, .088, .046],
    [-.605, .555, .124, 0, .046, .048, .035],
    [-.655, .500, .121, 0, .044, .048, .038],
    [-.662, .445, .120, 1, .038, .042, .035],
    [-.655, .370, .119, 1, .028, .034, .027],
    [-.648, .290, .118, 1, .026, .034, .025],
    [-.642, .215, .118, 1, .028, .037, .027],
    [-.638, .168, .118, 1, .035, .043, .035],
    [-.625, .120, .118, 2, .029, .033, .031],
    [-.612, .075, .118, 3, .034, .036, .038],
    [-.605, .000, .118, 3, .034, .036, .038]]
HIND_PIV = [(-.46, 1.00), (-.655, .495), (-.638, .168), (-.612, .075)]

NGUNI_POSES = {
    'nguni_stand': dict(
        neck=[(.44, 1.00, 0), (.64, 1.115, 0), (.80, 1.275, .01), (.905, 1.415, .03)],
        neck_up=[(-.35, 1, 0), (-.6, .8, 0), (-.72, .7, 0), (-.75, .65, 0)],
        head=((.945, 1.500, .040), -38, 24, 3),
        fore=((0, 0, 0, 0), (-7, 0, 3, 4)), hind=((6, -5, -1, 0), (-7, 5, 1, 1)), tail=.02),
    'nguni_graze': dict(
        neck=[(.44, .985, 0), (.650, .985, 0), (.840, .860, .01), (.975, .665, .02)],
        neck_up=[(0, 1, 0), (.25, 1, 0), (.7, .72, 0), (.88, .48, 0)],
        head=((1.030, .550, .022), -68, 12, 2), tuck=.05,
        fore=((20, 2, -8, -14), (-13, -3, 8, 8)), hind=((-8, 5, 1, 2), (9, -6, -1, -2)), tail=-.03),
}


def nguni(pose):
    q = NGUNI_POSES[pose]
    a = Sculpt()

    # trunk: x, top, bottom, widest height, half width, section exponents
    T = np.array([
        [-.735, 1.155, .930, 1.060, .125, 2.2, 2.0],
        [-.660, 1.232, .800, 1.050, .180, 1.9, 2.0],
        [-.550, 1.272, .720, 1.050, .212, 1.8, 2.0],
        [-.420, 1.288, .655, 1.030, .232, 1.7, 2.0],
        [-.250, 1.272, .610, .960, .252, 1.75, 2.1],
        [-.060, 1.258, .555, .900, .292, 1.85, 2.15],
        [.140, 1.262, .540, .890, .290, 1.85, 2.15],
        [.310, 1.282, .552, .900, .252, 1.65, 2.05],
        [.450, 1.308, .580, .920, .207, 1.5, 1.95],
        [.560, 1.290, .645, .950, .170, 1.55, 1.95],
        [.670, 1.180, .730, .960, .115, 1.8, 2.0]])
    c = np.c_[T[:, 0], T[:, 3], 0 * T[:, 0]]
    r = np.c_[T[:, 1] - T[:, 3], T[:, 3] - T[:, 2], T[:, 4:]]
    a.op(GROUP)
    a.add(a.loft(c, r, caps=(.05, .07), m=61), 0)
    # rump and round
    for s in (1, -1):
        a.add(a.loft([(-.44, 1.13, .10 * s), (-.47, .99, .125 * s), (-.455, .85, .143 * s),
                      (-.500, .72, .138 * s), (-.555, .63, .128 * s)],
                     [(.17, .23, .105), (.17, .270, .102), (.13, .235, .088), (.10, .140, .062), (.05, .065, .038)],
                     up=(1, 0, 0), caps=(.09, .05)), .11)
        # scapula, point of shoulder, triceps
        a.add(a.loft([(.470, 1.13, .100 * s), (.54, 1.02, .122 * s), (.605, .915, .125 * s)],
                     [(.075, .10, .050), (.095, .12, .062), (.075, .09, .062)], up=(1, .3, 0), caps=(.10, .06)), .11)
        a.add(a.ball((.475, .885, .130 * s), (.115, .135, .068), x=(.6, -.8, 0)), .06)
    # brisket
    a.add(a.ball((.615, .775, 0), (.125, .145, .098), x=(.8, .5, 0)), .08)
    a.op(MERGE, v=0)

    # neck and dewlap
    N, U = np.array(q['neck'], float), unit(q['neck_up'])
    a.op(GROUP)
    H = a.frames['head'] = Frame(*q['head'])
    hx, hu = H.R[:, 0], H.R[:, 1]
    neck = a.loft(np.r_[N, [H((.045, -.040, 0))]],
                  [(.235, .260, .120, 1.7, 1.9), (.190, .210, .118, 1.7, 1.8), (.142, .152, .098, 1.9, 1.9),
                   (.112, .118, .088, 2.0, 2.0), (.078, .088, .078, 2.0, 2.0)],
                  up=np.r_[U, [hu]], caps=(.14, .05), m=37)
    a.add(neck, 0)
    th = N - U * np.array([[.27], [.235], [.180], [.125]])
    th[1:] += U[1:] * q.get('tuck', 0)
    th[0] = (.60, .69, 0)
    a.add(a.loft(th, [(.10, .060, .022), (.09, .085, .017), (.07, .070, .013), (.05, .035, .012)],
                 up=U, caps=(.06, .03), m=25), .06)
    a.op(MERGE, v=.14)

    # legs
    for front, st0, piv, key, k in ((1, FORE, FORE_PIV, 'fore', .055), (0, HIND, HIND_PIV, 'hind', .080)):
        for s, ang in zip((1, -1), q[key]):
            st = np.array(st0)
            P, up = swing(st, piv, ang, top=.80, sole=-1)
            P[:, 2] *= s
            R = np.c_[st[:, 4:7] * (1.05, 1.05, 1.09), np.full((len(st), 2), 2.0)]
            a.op(GROUP)
            a.add(a.loft(P[:-1], R[:-1], up=up[:-1], caps=(.08, .02), m=37), 0)
            g = P[-1] - P[-2]
            fw = up[-1] - unit(g) * (up[-1] @ unit(g))
            if front:
                f = P[5] * .4 + P[6] * .6
                a.add(a.ball(f + up[6] * .020, (.030, .040, .034), x=up[6], up=unit(P[5] - P[6])), .02)
                # flexor muscle belly above, tendon hollow behind the cannon
                a.gswell(a.ball(P[2] + up[2] * .02 + (0, 0, s * .045), (.05, .10, .04), x=up[2]), .008)
            else:
                # calcaneus and the tendon that rises from it
                h, u5 = P[5], up[5]
                heel = h - u5 * .066 + np.array([0, .066, 0])
                a.add(a.loft([h - u5 * .02 + (0, -.02, 0), h - u5 * .048 + (0, .03, 0), heel],
                             [(.026, .024, .020), (.022, .020, .017), (.018, .018, .016)], up=u5), .022)
                a.add(a.loft([heel, (heel + P[2] - up[2] * .10) / 2 + (-.004, 0, 0), P[2] - up[2] * .085],
                             [(.022, .013, .012), (.034, .014, .014), (.05, .02, .022)], up=u5), .035)
                a.gswell(a.loft([P[4] - up[4] * .035 + (0, 0, .034 * s), P[3] - up[3] * .045 + (0, 0, .046 * s)],
                                (.018, .018, .02), up=up[4], caps=(.03, .03)), -.006)
            for z in (-1, 1):
                a.add(a.ball(P[10] - up[10] * .043 + (0, -.022, .018 * z), (.016, .020, .012), x=up[10]), .012)
            a.op(MERGE, v=k)
            for z in (-1, 1):                                                               # two claws
                o = np.array([0, 0, .0245 * z])
                a.op(GROUP)
                a.add(a.loft([P[-2] + o * .8 - g * .10, P[-2] + o + fw * .010 + g * .55, P[-1] + o + fw * .022],
                             [(.034, .034, .022, 2, 2), (.046, .044, .0245, 2.2, 2.4), (.062, .050, .0265, 2.2, 2.6)],
                             up=up[-1], caps=(.02, .02)), 0, 'hoof')
                a.op(MERGE, v=.010)

    # udder and navel
    a.op(GROUP)
    a.add(a.ball((-.345, .665, 0), (.135, .085, .092), x=(1, .10, 0)), 0)
    for x in (-.30, -.375):
        for s in (1, -1):
            a.add(a.loft([(x, .62, .042 * s), (x - .002, .572, .046 * s)], [(.019,) * 3, (.013,) * 3], up=(1, 0, 0)), .02, 'teat')
    a.op(MERGE, v=.05)
    # stifle skin
    for s in (1, -1):
        a.op(GROUP)
        a.add(a.loft([(-.33, .84, .150 * s), (-.26, .72, .140 * s), (-.17, .655, .11 * s)],
                     [(.05, .06, .022), (.045, .05, .016), (.03, .04, .02)], up=(.7, .7, 0)), 0)
        a.op(MERGE, v=.07)

    # tail
    w = q['tail']
    a.op(GROUP)
    a.add(a.loft([(-.57, 1.200, 0), (-.675, 1.192, 0), (-.750, 1.110, w * .2), (-.785, .960, w * .5), (-.792, .760, w * .9),
                  (-.785, .640, w)],
                 [(.034, .034, .034), (.031, .031, .031), (.024, .026, .022), (.016, .017, .015), (.013, .013, .012),
                  (.013, .013, .013)], up=(1, 0, 0), caps=(.03, .02), m=41), 0)
    a.add(a.loft([(-.786, .680, w), (-.785, .600, w * 1.02), (-.780, .500, w * 1.1), (-.772, .400, w * 1.2), (-.768, .335, w * 1.25)],
                 [(.012, .012, .012), (.022, .026, .022), (.031, .040, .030), (.024, .034, .023), (.005, .006, .005)],
                 up=(1, 0, 0), caps=(.02, .03), m=31), .02, 'switch')
    a.op(MERGE, v=.018)

    # bone and muscle on the trunk
    for s in (1, -1):
        a.swell(a.ball((-.385, 1.190, .215 * s), (.16, .10, .13), x=(1, .30, 0)), .013)   # hook
        a.swell(a.ball((-.735, 1.135, .095 * s), (.08, .07, .08)), .010)                  # pin
        a.swell(a.ball((-.225, 1.120, .225 * s), (.105, .095, .10)), -.022)                 # hunger hollow
        a.swell(a.ball((-.590, 1.200, .130 * s), (.10, .06, .08), x=(1, .2, 0)), -.012)
        a.swell(a.loft([(.33, 1.03, .23 * s), (.34, .93, .24 * s), (.34, .82, .24 * s)], (.09, .09, .16),
                       up=(1, 0, 0), caps=(.14, .14)), -.013)                               # behind the shoulder
        a.swell(a.loft([(.50, 1.18, .10 * s), (.565, 1.04, .16 * s), (.61, .94, .18 * s)], (.035, .035, .08),
                       up=(1, .3, 0), caps=(.08, .08)), .007)                               # spine of the scapula
        a.swell(a.loft([(-.42, 1.10, .20 * s), (-.50, .95, .23 * s), (-.47, .80, .21 * s)], (.19, .18, .15), up=(1, 0, 0),
                       caps=(.16, .16)), .014)                                              # biceps femoris
        a.swell(a.loft([(-.30, 1.00, .25 * s), (-.255, .86, .25 * s), (-.21, .74, .22 * s)], (.10, .10, .15), up=(1, 0, 0),
                       caps=(.12, .10)), -.009)
        a.swell(a.ball((.465, .900, .205 * s), (.12, .14, .11), x=(.6, -.8, 0)), .013)      # triceps
        a.swell(a.loft([(.59, 1.21, .10 * s), (.67, 1.06, .14 * s), (.71, .93, .12 * s)], (.075, .075, .12), up=(1, .4, 0),
                       caps=(.10, .10)), -.009)                                             # neck meets shoulder
        for i in range(6):
            x = .20 - i * .072
            a.swell(a.loft([(x + .03, 1.12, .2 * s), (x - .02, .95, .28 * s), (x - .05, .78, .27 * s)],
                           (.028, .028, .09), up=(1, 0, 0), caps=(.08, .08)), -.0007)
    a.swell(a.loft([(-.60, 1.29, 0), (-.40, 1.30, 0), (0, 1.27, 0), (.3, 1.30, 0)], (.05, .05, .030)), .006)

    # head
    a.op(GROUP)
    X = np.array([  # along the face, crown, underside, widest height, half width
        [.000, .050, -.085, -.005, .088, 2.4, 2.0],
        [.050, .058, -.110, .000, .108, 2.7, 2.0],
        [.115, .058, -.115, .000, .110, 2.9, 2.0],
        [.165, .054, -.110, .000, .104, 2.7, 2.0],
        [.225, .047, -.098, -.010, .086, 2.5, 2.0],
        [.290, .041, -.090, -.015, .073, 2.4, 2.0],
        [.350, .037, -.086, -.018, .069, 2.4, 2.2],
        [.405, .032, -.082, -.020, .079, 2.4, 2.4],
        [.440, .014, -.072, -.022, .077, 2.4, 2.4]])
    a.add(a.loft(H(np.c_[X[:, 0], X[:, 3], 0 * X[:, 0]]), np.c_[X[:, 1] - X[:, 3], X[:, 3] - X[:, 2], X[:, 4:]],
                 up=hu, caps=(.045, .030), m=49), 0)
    a.add(a.loft(H([(.070, -.125, 0), (.140, -.138, 0), (.235, -.115, 0), (.330, -.094, 0), (.405, -.084, 0)]),
                 [(.07, .060, .070), (.07, .066, .072), (.05, .052, .052), (.04, .038, .044), (.03, .030, .054)],
                 up=hu, caps=(.045, .022), m=25), .035)
    for s in (1, -1):
        a.add(a.ball(H((.125, -.088, .062 * s)), (.088, .070, .034), x=H.d((.95, .3, 0)), up=hu), .03)   # masseter
        a.add(a.ball(H((.150, .018, .090 * s)), (.046, .036, .030), x=hx, up=hu), .025)                   # orbit
    # poll and horns
    a.add(a.ball(H((-.012, .034, 0)), (.034, .032, .062), x=hx, up=hu), .03)
    a.op(MERGE, v=.055)
    for s in (1, -1):
        a.op(GROUP)
        a.add(a.loft(H([(.012, .026, .045 * s), (-.004, .046, .112 * s), (-.032, .080, .172 * s), (-.088, .132, .208 * s),
                        (-.152, .186, .208 * s), (-.208, .226, .192 * s), (-.252, .250, .200 * s), (-.284, .262, .218 * s)]),
                     np.array([.040, .038, .034, .0285, .0225, .0165, .0105, .0045])[:, None] * np.ones(3),
                     up=hx, caps=(.02, .010), m=49), 0, 'horn')
        a.op(MERGE, v=.012)
        # ear: a leaf with its cup turned forward
        a.op(GROUP)
        E = np.array([(.030, -.004, .082 * s), (.028, -.012, .120 * s), (.018, -.022, .165 * s), (.004, -.034, .215 * s),
                      (-.006, -.044, .252 * s)])
        ear_up = H.d((1, .25, .10 * s))
        a.add(a.loft(H(E), [(.018, .018, .018), (.012, .014, .030), (.009, .011, .042), (.007, .008, .034), (.004, .004, .010)],
                     up=ear_up, caps=(.02, .012), m=33), 0, 'ear')
        a.gswell(a.loft(H(E[1:4] + (.012, .002, 0)), [(.014, .014, .020), (.014, .014, .030), (.012, .012, .022)],
                        up=ear_up, caps=(.02, .02)), -.008)
        a.op(MERGE, v=.018)
        # eye, lids, face crest, nostril, mouth
        a.swell(a.ball(H((.155, .012, .116 * s)), (.030, .020, .022), x=H.d((1, -.15, 0)), up=hu), -.010)
        a.op(GROUP)
        a.add(a.ball(H((.155, .012, .1005 * s)), (.0185, .0165, .016), x=hx, up=hu), 0, 'eye')
        a.op(MERGE, v=.004)
        a.swell(a.loft(H([(.115, .022, .116 * s), (.145, .036, .118 * s), (.185, .026, .110 * s)]), (.010, .010, .02),
                       up=hu, caps=(.01, .01)), .007)
        a.swell(a.loft(H([(.180, -.028, .102 * s), (.24, -.030, .086 * s), (.30, -.028, .074 * s)]), (.012, .016, .03),
                       up=hu, caps=(.02, .03)), .005)
        a.swell(a.loft(H([(.215, .008, .090 * s), (.30, .006, .073 * s)]), (.018, .018, .03), up=hu, caps=(.03, .03)), -.006)
        slit = a.loft(H([(.428, .016, .040 * s), (.438, .004, .054 * s), (.430, -.014, .063 * s)]), (.0085, .0085, .02),
                      up=hx, caps=(.006, .006))
        a.swell(slit, -.013)
        a.tags.setdefault('nostril', []).append(slit)
        a.swell(a.loft(H([(.478, -.074, .0), (.450, -.074, .060 * s), (.400, -.078, .072 * s), (.340, -.078, .065 * s),
                          (.295, -.068, .066 * s)]), (.0055, .0055, .022), up=hu, caps=(.004, .012), m=31), -.008)
        a.swell(a.loft(H([(.04, -.05, .09 * s), (.06, -.12, .075 * s), (.05, -.17, .05 * s)]), (.045, .045, .06),
                       up=hx, caps=(.05, .05)), -.008)
    a.op(FLOOR, v=.006)
    return a


# ── Hippo ────────────────────────────────────────────────────────────────────
H_FORE = [
    [.620, .800, .290, 0, .250, .270, .205],
    [.600, .600, .325, 0, .200, .215, .180],
    [.592, .455, .340, 0, .168, .172, .160],
    [.605, .330, .338, 1, .140, .145, .136],
    [.622, .210, .336, 1, .126, .130, .124],
    [.640, .110, .336, 2, .138, .134, .138],
    [.655, .000, .336, 2, .158, .140, .160]]
H_FORE_PIV = [(.60, .78), (.600, .390), (.632, .150)]
H_HIND = [
    [-1.020, .900, .260, 0, .340, .370, .250],
    [-1.000, .700, .305, 0, .310, .310, .215],
    [-1.035, .530, .335, 0, .230, .225, .175],
    [-1.105, .390, .338, 0, .155, .170, .142],
    [-1.150, .280, .335, 1, .124, .140, .122],
    [-1.140, .180, .333, 1, .118, .122, .116],
    [-1.118, .095, .333, 2, .132, .124, .132],
    [-1.100, .000, .333, 2, .152, .136, .154]]
H_HIND_PIV = [(-1.02, .85), (-1.145, .300), (-1.130, .130)]
WATER = 1.245   # height of the waterline up the standing hippo

HIPPO_POSES = {
    'hippo_bank': dict(head=((1.00, .985, .02), -15, 20, 2), fore=((13, -8, -5), (-9, 5, 4)),
                       hind=((-9, 7, 2), (8, -6, -2)), sink=None),
    'hippo_rest': dict(head=((1.03, -.112, .03), 1.5, 13, 0), sink=(
        [-1.65, -1.20, -.50, .10, .50, .85, 1.10, 1.6], [-.20, -.055, .015, -.005, -.085, -.215, -.245, -.25])),
}


def hippo(pose):
    q = HIPPO_POSES[pose]
    a = Sculpt()
    dy = (lambda x: np.interp(x, *q['sink']) - WATER) if q['sink'] else (lambda x: 0 * x)

    def b(p):
        p = np.array(p, float)
        p[..., 1] += dy(p[..., 0])
        return p
    H = a.frames['head'] = Frame(*q['head'])
    hx, hu = H.R[:, 0], H.R[:, 1]

    T = np.array([  # x, top, bottom, widest height, half width, section exponents
        [-1.430, 1.290, .565, .910, .395, 2.05, 2.0],
        [-1.360, 1.335, .530, .905, .440, 2.1, 2.0],
        [-1.220, 1.405, .480, .890, .525, 2.15, 2.1],
        [-.900, 1.478, .410, .870, .615, 2.15, 2.25],
        [-.500, 1.500, .355, .840, .690, 2.05, 2.35],
        [-.100, 1.480, .340, .820, .715, 2.05, 2.35],
        [.250, 1.438, .362, .840, .660, 2.05, 2.25],
        [.550, 1.428, .420, .870, .560, 2.05, 2.1],
        [.800, 1.385, .490, .890, .470, 2.05, 2.0]])
    c = b(np.c_[T[:, 0], T[:, 3], 0 * T[:, 0]])
    r = np.c_[T[:, 1] - T[:, 3], T[:, 3] - T[:, 2], T[:, 4:]]
    a.op(GROUP)
    a.add(a.loft(c, r, caps=(.20, .20), m=57), 0)
    for s in (1, -1):
        a.add(a.loft(b([(.50, 1.18, .27 * s), (.60, .98, .33 * s), (.64, .80, .33 * s)]),
                     [(.17, .20, .14), (.20, .24, .17), (.18, .21, .17)], up=(1, 0, 0), caps=(.14, .12)), .14)
        a.add(a.loft(b([(-1.02, 1.16, .26 * s), (-1.04, .95, .31 * s), (-1.00, .76, .33 * s)]),
                     [(.24, .28, .19), (.29, .33, .20), (.26, .28, .19)], up=(1, 0, 0), caps=(.16, .12)), .14)
    a.op(MERGE, v=0)

    # neck
    a.op(GROUP)
    n0, n1 = b((.52, .92, 0)), b((.80, .915, 0))
    n3 = H((.14, -.05, 0))
    n2 = (n1 + n3) / 2 + np.array([0, -.01, 0])
    NP = np.array([n0, n1, n2, n3])
    NR = np.array([(.47, .47, .50), (.415, .43, .455), (.325, .385, .375), (.215, .300, .275)])
    neck = a.loft(NP, NR, up=np.array([(0, 1, 0), (0, 1, 0), unit(hu + (0, 1, 0)), hu]), caps=(.10, .10), m=25)
    a.add(neck, 0)
    a.op(MERGE, v=.10)

    # head: skull and snout, mandible
    first = len(a.S)
    a.op(GROUP)
    X = np.array([
        [.000, .165, -.240, -.040, .245, 2.2, 2.2],
        [.120, .185, -.250, -.030, .280, 2.3, 2.2],
        [.250, .180, -.250, -.020, .270, 2.3, 2.2],
        [.380, .140, -.240, -.045, .228, 2.2, 2.2],
        [.500, .112, -.230, -.065, .200, 2.2, 2.2],
        [.620, .108, -.225, -.070, .212, 2.3, 2.3],
        [.740, .124, -.225, -.060, .262, 2.5, 2.5],
        [.830, .124, -.222, -.055, .290, 2.6, 2.6],
        [.890, .108, -.215, -.058, .286, 2.5, 2.6]])
    a.add(a.loft(H(np.c_[X[:, 0], X[:, 3], 0 * X[:, 0]]), np.c_[X[:, 1] - X[:, 3], X[:, 3] - X[:, 2], X[:, 4:]],
                 up=hu, caps=(.12, .135), m=55), 0)
    J = np.array([
        [.080, -.270, .16, .185, .245, 2.2, 2.2],
        [.230, -.300, .15, .185, .255, 2.2, 2.2],
        [.420, -.305, .13, .150, .210, 2.2, 2.2],
        [.600, -.305, .12, .135, .205, 2.3, 2.3],
        [.750, -.305, .12, .145, .245, 2.5, 2.4],
        [.850, -.300, .11, .135, .262, 2.6, 2.4],
        [.875, -.298, .11, .128, .258, 2.5, 2.3]])
    a.add(a.loft(H(np.c_[J[:, 0], J[:, 1], 0 * J[:, 0]]), J[:, 2:], up=hu, caps=(.10, .10), m=43), .060)
    for s in (1, -1):
        # lip pad over the tusk, cheek muscle, nostril mound, orbit, brow
        a.add(a.ball(H((.780, -.145, .180 * s)), (.180, .125, .118), x=H.d((1, .08, .15 * s)), up=hu), .08)
        a.add(a.ball(H((.230, -.200, .185 * s)), (.170, .165, .105), x=hx, up=hu), .08)
        a.add(a.ball(H((.865, .100, .112 * s)), (.080, .060, .062), x=H.d((1, -.25, 0)), up=hu), .05)
        a.add(a.ball(H((.285, .155, .168 * s)), (.088, .062, .054), x=hx, up=hu), .06)
    a.op(MERGE, v=.10)
    a.swell(a.loft(H([(.99, .03, 0), (1.025, -.07, 0), (1.01, -.19, 0)]), (.05, .05, .045), up=hx, caps=(.06, .05)), -.008)

    for s in (1, -1):
        # eye and lids
        a.op(GROUP)
        a.add(a.ball(H((.298, .168, .206 * s)), (.027, .023, .022), x=hx, up=hu), 0, 'eye')
        a.op(MERGE, v=.004)
        a.swell(a.loft(H([(.248, .166, .216 * s), (.294, .199, .219 * s), (.346, .168, .208 * s)]), (.017, .012, .035),
                       up=hu, caps=(.02, .02)), .014)
        a.swell(a.loft(H([(.254, .158, .220 * s), (.300, .138, .224 * s), (.346, .152, .212 * s)]), (.012, .016, .035),
                       up=hu, caps=(.02, .02)), .012)
        a.swell(a.loft(H([(.230, .150, .232 * s), (.300, .105, .240 * s), (.380, .120, .220 * s)]), (.018, .018, .05),
                       up=hu, caps=(.03, .04)), -.012)
        # ear
        a.op(GROUP)
        E = [(.095, .160, .168 * s), (.085, .212, .196 * s), (.078, .255, .214 * s), (.076, .290, .222 * s)]
        eu = H.d((1, .1, .75 * s))
        a.add(a.loft(H(E), [(.032, .032, .032), (.026, .028, .044), (.018, .020, .052), (.012, .013, .038)],
                     up=eu, caps=(.03, .022), m=19), 0, 'ear')
        a.gswell(a.loft(H(np.array(E[1:]) + (.020, 0, .014 * s)), [(.022, .022, .026), (.022, .022, .034), (.020, .020, .020)],
                        up=eu, caps=(.02, .01)), -.020)
        a.op(MERGE, v=.030)
        # nostril slit, mouth, lip crease
        slit = a.loft(H([(.825, .160, .150 * s), (.868, .168, .128 * s), (.905, .140, .098 * s)]), (.014, .014, .04),
                      up=H.d((.35, .2, 1. * s)), caps=(.012, .012))
        a.swell(slit, -.034)
        a.tags.setdefault('nostril', []).append(slit)
        a.swell(a.loft(H([(.812, .160, .168 * s), (.862, .176, .150 * s), (.915, .150, .120 * s)]), (.016, .016, .04),
                       up=H.d((.35, .2, 1. * s)), caps=(.02, .02)), .010)
        lip = a.loft(H([(1.03, -.238, -.02 * s), (.985, -.238, .14 * s), (.910, -.246, .265 * s), (.770, -.262, .285 * s),
                          (.610, -.262, .215 * s), (.480, -.246, .205 * s), (.375, -.214, .240 * s), (.310, -.180, .285 * s)]),
                     [(.022, .020, .09)] * 6 + [(.018, .017, .09), (.012, .012, .08)], up=hu, caps=(.004, .03), m=43)
        a.swell(lip, -.011)
        a.tags.setdefault('mouth', []).append(lip)
        a.swell(a.loft(H([(.900, -.300, .24 * s), (.760, -.315, .25 * s), (.620, -.310, .20 * s)]), (.040, .045, .10),
                       up=hu, caps=(.09, .09)), .008)
        for k, (x, h) in enumerate(((.265, .013), (.205, .008))):   # creases behind the corner of the mouth
            a.swell(a.loft(H([(x + .06, -.06, .27 * s), (x, -.14, .30 * s), (x + .01, -.26, .29 * s), (x + .07, -.35, .22 * s)]),
                           (.017, .017, .08), up=hx, caps=(.05, .10)), -h)
        a.swell(a.loft(H([(.40, .06, .20 * s), (.52, .02, .19 * s), (.66, .03, .21 * s)]), (.05, .05, .08), up=hu,
                       caps=(.05, .06)), -.012)
        a.swell(a.loft(H([(.50, .10, .13 * s), (.62, .09, .14 * s)]), (.03, .03, .05), up=hx, caps=(.04, .04)), -.004)

    a.enlarge(first, H.o, 1.07)

    # collar of folds: creases with a roll between them
    c, u, w, t, rr = (a.L[neck][:, k:k + 3] for k in (0, 3, 6, 9, 12))
    for f, lo, hi, h in ((.30, -170, 20, .012), (.56, -170, 62, .026), (.80, -170, 40, .021)):
        k = f * (len(c) - 1)
        i = int(k)
        ph = np.radians(np.linspace(lo, hi, 9))
        for s in (1, -1):
            up_r = np.where(np.sin(ph) > 0, rr[i, 0], rr[i, 1])
            wob = .022 * np.sin(ph * 2.3 + i + s) + .09 * (f - .5) * np.sin(ph) - .03 * np.cos(ph * 2)
            ring = c[i] + u[i] * (up_r * np.sin(ph))[:, None] + w[i] * (s * rr[i, 2] * np.cos(ph))[:, None] + t[i] * wob[:, None]
            m = np.abs(ph) < np.radians(100)
            a.swell(a.loft(ring[m], (.044, .034, .11), up=t[i], caps=(.05, .16), m=25), -h)
            a.swell(a.loft(ring[m] - t[i] * .080, (.085, .070, .14), up=t[i], caps=(.06, .16), m=25), h * .45)

    if not q['sink']:
        for st0, piv, key, k in ((H_FORE, H_FORE_PIV, 'fore', .11), (H_HIND, H_HIND_PIV, 'hind', .12)):
            for s, ang in zip((1, -1), q[key]):
                st = np.array(st0)
                P, up = swing(st, piv, ang, top=.70, sole=-1)
                P[:, 2] *= s
                a.op(GROUP)
                a.add(a.loft(P, st[:, 4:7], up=up, caps=(.15, .02), m=31), 0)
                f = P[-1]
                for d in (-58, -20, 20, 58):
                    e = np.array([np.cos(np.radians(d)), 0, np.sin(np.radians(d))])
                    R = st[-1, 4] if key == 'fore' else st[-1, 4] - .005
                    a.add(a.ball(f + e * R * .80 + (0, .040, 0), (.062, .052, .046), x=e), .018)
                    a.add(a.ball(f + e * (R * .80 + .046) + (0, .030, 0), (.022, .032, .030), x=e, up=(-.3, 1, 0)), .005, 'nail')
                # creases above the foot and at the elbow
                for j, y, h in ((-2, .050, .006), (-3, .015, .008), (-3, .075, .003), (-4, .035, .007)):
                    o = P[j] + (0, y, 0)
                    R = st[j, 4:7]
                    ph = np.radians(np.linspace(-150 + 40 * (j % 2), 150 - 50 * (y > .04), 9))
                    ring = o + np.c_[np.where(np.cos(ph) > 0, R[0], R[1]) * np.cos(ph), .016 * np.sin(ph * 1.6 + j * 2 + s + y * 30), s * R[2] * np.sin(ph)]
                    a.gswell(a.loft(ring, (.016, .016, .06), up=(0, 1, 0), caps=(.05, .05), m=25), -h)
                a.op(MERGE, v=k)
        for s in (1, -1):
            # flank fold, armpit and groin creases
            a.op(GROUP)
            a.add(a.loft([(-.86, .74, .42 * s), (-.70, .58, .43 * s), (-.50, .47, .38 * s)],
                         [(.09, .09, .06), (.08, .08, .045), (.06, .06, .05)], up=(.7, .7, 0)), 0)
            a.op(MERGE, v=.12)
            for P, h, e in (([(.26, .80, .64 * s), (.32, .64, .60 * s), (.38, .52, .50 * s), (.44, .44, .40 * s)], .020, .040),
                            ([(.20, .60, .66 * s), (.27, .50, .56 * s), (.37, .425, .42 * s)], .009, .022),
                            ([(-.62, .90, .66 * s), (-.71, .72, .62 * s), (-.76, .58, .54 * s), (-.86, .47, .42 * s)], .020, .045),
                            ([(-.56, .66, .64 * s), (-.65, .54, .56 * s), (-.76, .455, .44 * s)], .008, .024),
                            ([(.86, .86, .44 * s), (.83, .68, .45 * s), (.78, .52, .44 * s)], .014, .035)):
                a.swell(a.loft(P, (e, e, .13), up=(1, 0, 0), caps=(.12, .08)), -h)
        # shoulder and haunch stand proud of the barrel, brisket hangs between the forelegs
        for s in (1, -1):
            a.swell(a.loft([(.52, 1.20, .42 * s), (.58, .98, .52 * s), (.62, .74, .52 * s)], (.20, .20, .20), up=(1, 0, 0),
                           caps=(.18, .15)), .022)
            a.swell(a.loft([(-.98, 1.10, .50 * s), (-1.02, .88, .56 * s), (-1.00, .66, .54 * s)], (.26, .24, .20), up=(1, 0, 0),
                           caps=(.20, .15)), .024)
            a.swell(a.loft([(.12, .50, .52 * s), (-.20, .46, .56 * s), (-.55, .49, .52 * s)], (.10, .10, .22), caps=(.2, .2)), .016)

    # tail, spine, hip
    a.op(GROUP)
    a.add(a.loft(b([(-1.54, 1.16, 0), (-1.655, 1.06, .008), (-1.692, .92, .020), (-1.690, .78, .026)]),
                 [(.075, .075, .085), (.045, .050, .055), (.026, .030, .030), (.012, .026, .014)], up=(1, 0, 0),
                 caps=(.05, .03), m=19), 0)
    a.op(MERGE, v=.05)
    a.swell(a.loft(b([(-1.3, 1.40, 0), (-.9, 1.49, 0), (-.3, 1.50, 0), (.4, 1.45, 0)]), (.10, .10, .10), caps=(.2, .3)), .010)
    for s in (1, -1):
        a.swell(a.ball(b((-.98, 1.34, .30 * s)), (.20, .12, .15)), .014)
        a.swell(a.ball(b((-.62, 1.22, .50 * s)), (.22, .18, .20)), -.014)
        a.swell(a.ball(b((.36, 1.10, .56 * s)), (.12, .26, .20)), -.018)
    if not q['sink']:
        a.op(FLOOR, v=.012)
    return a


# ── Noise ────────────────────────────────────────────────────────────────────
@njit(cache=True)
def _hash(i, j, k, s):
    h = (i * 374761393 + j * 668265263 + k * 2147483647 + s * 1274126177) & 0xffffffff
    h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
    h = ((h ^ (h >> 16)) * 2654435761) & 0xffffffff
    return ((h ^ (h >> 15)) & 0xffffff) / 16777216.0


@njit(cache=True, parallel=True)
def _value(P, octaves, seed):
    out = np.empty(P.shape[0])
    for n in prange(P.shape[0]):
        v, amp, f, w = 0.0, 1.0, 1.0, 0.0
        for o in range(octaves):
            x, y, z = P[n, 0] * f + o * 17.3, P[n, 1] * f - o * 9.1, P[n, 2] * f + o * 4.7
            i, j, k = int(np.floor(x)), int(np.floor(y)), int(np.floor(z))
            a, b, c = x - i, y - j, z - k
            a, b, c = a * a * a * (a * (a * 6 - 15) + 10), b * b * b * (b * (b * 6 - 15) + 10), c * c * c * (c * (c * 6 - 15) + 10)
            r = 0.0
            for q in range(8):
                e, g, h = q & 1, (q >> 1) & 1, q >> 2
                r += (a if e else 1 - a) * (b if g else 1 - b) * (c if h else 1 - c) * _hash(i + e, j + g, k + h, seed + o)
            v += amp * (r * 2 - 1)
            w += amp
            amp *= 0.5
            f *= 2.03
        out[n] = v / w
    return out


@njit(cache=True, parallel=True)
def _cells(P, seed):
    """Distance to the nearest and second nearest feature point, and the nearest one's random value."""
    out = np.empty((P.shape[0], 3))
    for n in prange(P.shape[0]):
        x, y, z = P[n]
        i, j, k = int(np.floor(x)), int(np.floor(y)), int(np.floor(z))
        f1, f2, r = 9.0, 9.0, 0.0
        for a in range(i - 1, i + 2):
            for b in range(j - 1, j + 2):
                for c in range(k - 1, k + 2):
                    d = np.sqrt((a + _hash(a, b, c, seed) - x) ** 2 + (b + _hash(a, b, c, seed + 1) - y) ** 2
                                + (c + _hash(a, b, c, seed + 2) - z) ** 2)
                    if d < f1:
                        f2, f1, r = f1, d, _hash(a, b, c, seed + 3)
                    elif d < f2:
                        f2 = d
        out[n, 0], out[n, 1], out[n, 2] = f1, f2, r
    return out


def noise(P, scale, octaves=3, seed=0):
    return _value(np.ascontiguousarray(np.asarray(P) / np.asarray(scale, float)), octaves, seed)


def cells(P, scale, seed=0):
    return _cells(np.ascontiguousarray(np.asarray(P) / np.asarray(scale, float)), seed).T


def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return a + (np.asarray(b) - a) * np.asarray(t)[..., None]


def rgb(*c):
    return np.array(c, float) / 255


@njit(cache=True, parallel=True, fastmath=True)
def _part(P, ids, L, S, B):
    out = np.empty(P.shape[0])
    for i in prange(P.shape[0]):
        d = 1e9
        for li in ids:
            d = min(d, _loft(P[i], L, S[li, 0], S[li, 1], B[li, 6], B[li, 7])[0])
        out[i] = d
    return out


# ── Low mesh ─────────────────────────────────────────────────────────────────
def decimate(v, f, tris, weight):
    """Quadric collapse. weight above 1 keeps detail, below 1 gives it away."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new('m')
    me.from_pydata(v, [], f)
    o = bpy.data.objects.new('m', me)
    bpy.context.scene.collection.objects.link(o)
    g = o.vertex_groups.new(name='w')
    w = weight.min() / weight                       # the modifier spends edges where the group is heavy
    q = np.clip(np.round(w * 40), 1, 40).astype(int)
    for k in np.unique(q):
        g.add(np.nonzero(q == k)[0].tolist(), k / 40, 'REPLACE')
    m = o.modifiers.new('d', 'DECIMATE')
    m.ratio, m.use_collapse_triangulate = tris / len(f), True
    m.vertex_group, m.vertex_group_factor = 'w', float(weight.max() / weight.min())
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    e.calc_loop_triangles()
    V, F = np.empty(len(e.vertices) * 3), np.empty(len(e.loop_triangles) * 3, np.int64)
    e.vertices.foreach_get('co', V)
    e.loop_triangles.foreach_get('vertices', F)
    return V.reshape(-1, 3), F.reshape(-1, 3)


def unwrap(v, f, n, size):
    import xatlas
    at = xatlas.Atlas()
    at.add_mesh(v.astype(np.float32), f.astype(np.uint32), n.astype(np.float32))
    c, p = xatlas.ChartOptions(), xatlas.PackOptions()
    c.max_cost, c.normal_deviation_weight, c.roundness_weight, c.max_iterations = 6.0, 1.2, .05, 4
    p.resolution, p.padding, p.bilinear, p.bruteForce = size, 5, True, True
    at.generate(c, p)
    m, i, uv = at[0]
    return m.astype(np.int64), i.astype(np.int64), uv.astype(float), at.chart_count


@njit(cache=True)
def _raster(uv, f, N):
    tri = -np.ones((N, N), np.int32)
    bar = np.zeros((N, N, 3))
    for t in range(f.shape[0]):
        ax, ay = uv[f[t, 0]] * N - .5
        bx, by = uv[f[t, 1]] * N - .5
        cx, cy = uv[f[t, 2]] * N - .5
        D = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
        if abs(D) < 1e-12:
            continue
        for y in range(max(int(min(ay, by, cy)) - 1, 0), min(int(max(ay, by, cy)) + 2, N)):
            for x in range(max(int(min(ax, bx, cx)) - 1, 0), min(int(max(ax, bx, cx)) + 2, N)):
                b1 = ((x - ax) * (cy - ay) - (cx - ax) * (y - ay)) / D
                b2 = ((bx - ax) * (y - ay) - (x - ax) * (by - ay)) / D
                b0 = 1 - b1 - b2
                m = min(b0, b1, b2)
                if m > -1e-6 or (m > -.02 and tri[y, x] < 0):
                    tri[y, x] = t
                    bar[y, x, 0], bar[y, x, 1], bar[y, x, 2] = b0, b1, b2
    return tri, bar


@njit(cache=True, parallel=True, fastmath=True)
def _occlude(P, N, F, lo, h, dirs, reach):
    out = np.empty(P.shape[0])
    nx, ny, nz = F.shape
    for i in prange(P.shape[0]):
        a = w = 0.0
        for k in range(dirs.shape[0]):
            c = dirs[k, 0] * N[i, 0] + dirs[k, 1] * N[i, 1] + dirs[k, 2] * N[i, 2]
            if c < .04:
                continue
            w += c
            q, o = h * 1.2, 1.0
            while q < reach:
                x = (P[i, 0] + N[i, 0] * h * .7 + dirs[k, 0] * q - lo[0]) / h
                y = (P[i, 1] + N[i, 1] * h * .7 + dirs[k, 1] * q - lo[1]) / h
                z = (P[i, 2] + N[i, 2] * h * .7 + dirs[k, 2] * q - lo[2]) / h
                if x < 0 or y < 0 or z < 0 or x >= nx - 1 or y >= ny - 1 or z >= nz - 1:
                    break
                d = F[int(x + .5), int(y + .5), int(z + .5)]
                if d < 0:
                    o = min(q / reach, 1.0) ** 2 * .5
                    break
                q += max(d * .7, h * .8)
            a += c * o
        out[i] = a / w
    return out


def sphere(n):
    i = np.arange(n) + .5
    c, t = 1 - 2 * i / n, np.pi * (1 + 5 ** .5) * i
    r = np.sqrt(1 - c * c)
    return np.stack([np.cos(t) * r, c, np.sin(t) * r], 1)


class Bake:
    """Texels of one low mesh, projected onto its field."""

    def __init__(self, a, v, n, uv, f, N, eps):
        self.a, self.N = a, N
        self.tri, bar = _raster(uv, f, N)
        self.on = self.tri >= 0
        t, b = f[self.tri[self.on]], bar[self.on]
        self.low = (v[t] * b[..., None]).sum(1)
        self.n = unit((n[t] * b[..., None]).sum(1))
        self.p = a.project(self.low, 3, .02)
        self.g = unit(a.grad(self.p, eps))
        # tangent basis exactly as the viewer derives it from position and uv
        e1, e2 = v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]
        d1, d2 = uv[t[:, 1]] - uv[t[:, 0]], uv[t[:, 2]] - uv[t[:, 0]]
        A, B = np.cross(e2, self.n), np.cross(self.n, e1)
        T, S = A * d1[:, :1] + B * d2[:, :1], A * d1[:, 1:] + B * d2[:, 1:]
        k = 1 / np.sqrt(np.maximum(np.maximum((T * T).sum(1), (S * S).sum(1)), 1e-20))[:, None]
        self.M = np.stack([T * k, S * k, self.n], 2)

    def relief(self, height, e):
        """Tilt the field normal by the gradient of a height function over the skin."""
        t = unit(np.cross(self.g, np.where(np.abs(self.g[:, 1:2]) < .8, [[0, 1., 0]], [[1., 0, 0]])))
        s = np.cross(self.g, t)
        h = height(self.p)
        self.h = h
        return unit(self.g - ((height(self.p + t * e) - h)[:, None] * t + (height(self.p + s * e) - h)[:, None] * s) / e)

    def tangent(self, n):
        q = np.linalg.solve(self.M, n[..., None])[..., 0]
        q[:, 2] = np.maximum(q[:, 2], .05)
        q = unit(q)
        return np.stack([q[:, 0], -q[:, 1], q[:, 2]], 1) * .5 + .5   # glTF: green runs against v

    def image(self, vals, size, fill=True):
        """Scatter texel values, average down to size and bleed colour past the chart edges."""
        from scipy.ndimage import distance_transform_edt
        vals = vals if vals.ndim == 2 else vals[:, None]
        im = np.zeros((self.N, self.N, vals.shape[1]))
        im[self.on] = vals
        w = self.on.astype(float)
        k = self.N // size
        if k > 1:
            im = im.reshape(size, k, size, k, -1).sum((1, 3))
            w = w.reshape(size, k, size, k).sum((1, 3))
        im /= np.maximum(w, 1)[..., None]
        if fill:
            idx = distance_transform_edt(w == 0, return_distances=False, return_indices=True)
            im = im[idx[0], idx[1]]
        return im


def webp(im, quality):
    from PIL import Image
    im = np.clip(np.round(im * 255), 0, 255).astype(np.uint8)
    f = io.BytesIO()
    Image.fromarray(im[..., 0] if im.shape[2] == 1 else im).save(f, 'WEBP', quality=quality, method=6)
    return f.getvalue()


def fit(im, limit, quality=90, floor=40):
    while True:
        d = webp(im, quality)
        if len(d) <= limit or quality <= floor:
            return d, quality
        quality -= 4


# ── glTF ─────────────────────────────────────────────────────────────────────
def write_glb(path, nodes, materials, images):
    """nodes: name, mesh dict(v, n8, uv16, f), material index. Images are WebP byte strings."""
    J = dict(asset=dict(version='2.0', generator='fauna.py'), scene=0, scenes=[dict(nodes=list(range(len(nodes))))],
             nodes=[], meshes=[], accessors=[], bufferViews=[], materials=materials,
             samplers=[dict(magFilter=9729, minFilter=9987, wrapS=33071, wrapT=33071)],
             extensionsUsed=['KHR_mesh_quantization', 'EXT_texture_webp'],
             extensionsRequired=['KHR_mesh_quantization', 'EXT_texture_webp'])
    blob = bytearray()
    shared = {}

    def view(raw, target=None, stride=None):
        while len(blob) % 4:
            blob.append(0)
        d = dict(buffer=0, byteOffset=len(blob), byteLength=len(raw))
        if target:
            d['target'] = target
        if stride:
            d['byteStride'] = stride
        blob.extend(raw)
        J['bufferViews'].append(d)
        return len(J['bufferViews']) - 1

    def accessor(arr, kind, comp, target, stride=None, norm=False, bounds=False):
        key = arr.tobytes()
        if key in shared:
            return shared[key]
        d = dict(bufferView=view(key, target, stride), componentType=comp, count=len(arr) if kind != 'SCALAR' else arr.size, type=kind)
        if norm:
            d['normalized'] = True
        if bounds:
            d['min'], d['max'] = arr.min(0).tolist(), arr.max(0).tolist()
        J['accessors'].append(d)
        shared[key] = len(J['accessors']) - 1
        return shared[key]

    for name, m, mat in nodes:
        at = dict(POSITION=accessor(m['v'].astype(np.float32), 'VEC3', 5126, 34962, 12, bounds=True),
                  NORMAL=accessor(np.c_[m['n8'], np.zeros(len(m['n8']), np.int8)].astype(np.int8), 'VEC3', 5120, 34962, 4, True),
                  TEXCOORD_0=accessor(m['uv16'], 'VEC2', 5123, 34962, 4, True))
        ix = accessor(m['f'].astype(np.uint16).ravel(), 'SCALAR', 5123, 34963)
        J['meshes'].append(dict(name=name, primitives=[dict(attributes=at, indices=ix, material=mat)]))
        J['nodes'].append(dict(name=name, mesh=len(J['meshes']) - 1))
    J['images'] = [dict(name=n, mimeType='image/webp', bufferView=view(d)) for n, d in images]
    J['textures'] = [dict(sampler=0, extensions=dict(EXT_texture_webp=dict(source=i))) for i in range(len(images))]
    while len(blob) % 4:
        blob.append(0)
    J['buffers'] = [dict(byteLength=len(blob))]
    js = json.dumps(J, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    with open(path, 'wb') as o:
        o.write(struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(blob)))
        o.write(struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(blob), 0x004E4942) + bytes(blob))
    return os.path.getsize(path)


def quantise(n, uv):
    n8 = np.clip(np.round(n * 127), -127, 127).astype(np.int8)
    uv16 = np.clip(np.round(uv * 65535), 0, 65535).astype(np.uint16)
    return n8, unit(n8 / 127.0), uv16, uv16 / 65535.0


# ── Hippo skin ───────────────────────────────────────────────────────────────
class HippoSkin:
    """Folds and pigment, in the coordinates of the standing hippo and of its head."""

    def __init__(self, pose, a):
        self.a, self.q, self.H = a, HIPPO_POSES[pose], a.frames['head']

    def place(self, p):
        c = np.array(p, float)
        if self.q['sink']:
            c[:, 1] += WATER - np.interp(c[:, 0], *self.q['sink'])
        h = self.H.inv(p) / 1.07
        return c, h, ss(-.10, .10, h[:, 0])

    def height(self, p):
        c, h, w = self.place(p)
        leg = (1 - w) * ss(.62, .42, c[:, 1])
        neck = (1 - w) * ss(.25, .75, c[:, 0]) * (1 - leg)
        trunk = (1 - w) * (1 - leg) * (1 - neck)
        warp = np.stack([noise(c, .22, 2, 5), noise(c, .22, 2, 6), noise(c, .22, 2, 7)], 1) * .05
        q = c + warp

        def ridge(s, seed):
            return np.maximum(0, 1 - np.abs(noise(q, s, 2, seed)) * 3.2) ** 2
        # long creases: down the flank, round the leg
        z = -.0046 * ridge((.050, .34, .34), 11) * (neck + .28 * trunk * ss(.35, .75, np.abs(noise(c, .5, 2, 3)) * 2 + .2))
        z += -.0040 * ridge((.24, .042, .24), 12) * leg
        z += -.0026 * ridge((.09, .09, .09), 13) * (1 - w) * (1 - .45 * trunk)
        z += -.0022 * ridge((.075, .16, .09), 14) * w * ss(.62, .40, h[:, 0])
        # hide grain: plates between fine cracks
        f1, f2, _ = cells(q, (.011, .019, .017), 21)
        z += -.0007 * np.exp(-(f2 - f1) / .16) * (1 - .55 * w) * ss(-.2, .5, noise(c, .28, 2, 23))
        z += -.0012 * ridge((.017, .085, .085), 24) * (1 - leg) * (1 - w) * ss(-.4, .4, noise(c, .33, 2, 25))
        f1, f2, _ = cells(q, .0075, 22)
        z += -.0003 * np.exp(-(f2 - f1) / .14)
        z += .0050 * noise(c, .16, 2, 31) + .0012 * noise(c, .03, 2, 32)
        # whisker pores
        z += -.0030 * self.pores(h) * w
        return z

    def pores(self, h):
        f1, _, r = cells(h, .031, 41)
        on = ss(.58, .72, h[:, 0]) * ss(.10, .02, h[:, 1])
        return np.exp(-(f1 / .13) ** 2) * (r > .35) * on

    def paint(self, b, ao):
        c, h, w = self.place(b.p)
        n = b.g
        fold = ss(.0, .0075, -(b.h - .0050 * noise(c, .16, 2, 31)))
        big = noise(c, (.55, .4, .5), 4, 51)
        mid = noise(c, .11, 4, 52)
        top, slate, clay, pink, flush = rgb(82, 72, 75), rgb(104, 91, 95), rgb(127, 109, 106), rgb(172, 131, 121), rgb(156, 103, 96)
        up = ss(.62, 1.30, c[:, 1] + .16 * big) * (1 - w) + w * ss(-.16, .12, h[:, 1] + .05 * big)
        col = mix(clay, slate, ss(-.35, .35, big + .5 * mid))
        col = mix(col, top, up * .85)
        # pink where the hide is thin: belly, throat, armpit, groin, inside of the folds
        thin = (1 - w) * ss(.74, .40, c[:, 1] + .12 * big + .06 * mid) * ss(.10, .30, c[:, 1])
        inside = ss(.42, .24, np.abs(c[:, 2]) + .03 * big)
        limb = ss(.55, .42, c[:, 1])
        thin = np.maximum(thin * .75 * (1 - limb * (1 - .8 * inside) * .75), (1 - w) * ss(.62, 1.0, c[:, 0]) * ss(1.12, .75, c[:, 1] + .1 * big) * .7 * (1 - .8 * limb))
        thin = np.maximum(thin, w * ss(-.12, -.34, h[:, 1] + .06 * mid + .05 * big) * .72)
        thin = np.maximum(thin, w * ss(.70, .92, h[:, 0]) * ss(.10, -.06, h[:, 1] + .06 * mid) * .55)
        hz = np.abs(h[:, 2])
        eye = np.sqrt((h[:, 0] - .30) ** 2 + ((h[:, 1] - .150) * 1.2) ** 2 + ((hz - .215) * .8) ** 2)
        thin = np.maximum(thin, w * ss(.080, .035, eye + .012 * mid) * .55)
        ear = self.a.on('ear', b.p, .006)
        thin = np.maximum(thin, ear * .55)
        lip = self.a.part('mouth', b.p)
        thin = np.maximum(thin, w * ss(.030, .008, lip) * .6)
        thin = np.maximum(thin, fold * .30)
        col = mix(col, pink, np.clip(thin, 0, 1) * .72)
        col = mix(col, flush, np.clip(thin * ss(.72, .35, ao), 0, 1) * .55)
        # freckles over the pink, scars over the back
        f1, _, r = cells(c + .006 * np.stack([noise(c, .02, 2, 60 + k) for k in range(3)], 1), .024, 61)
        col = mix(col, slate * .82, np.clip(thin * 1.2, 0, 1) * ss(.34, .16, f1 / (.35 + r)) * ss(-.3, .5, noise(c, .13, 2, 65)) * .5)
        scar = np.maximum(0, 1 - np.abs(noise(c + .03 * mid[:, None], (.30, .05, .22), 2, 71)) * 26) * ss(.25, .5, noise(c, .4, 2, 72))
        col = mix(col, rgb(158, 132, 122), scar * .45 * (1 - w))
        col = col * (1 + .13 * mid + .07 * noise(c, .035, 3, 53))[:, None]
        col = col * (1 - .28 * fold)[:, None]
        # drying mud on the feet
        mud = (1 - w) * ss(.24, .06, c[:, 1] + .08 * mid) * (0 if self.q['sink'] else 1)
        col = mix(col, rgb(88, 76, 62), mud * .55)
        nail = self.a.on('nail', b.p, .005) if 'nail' in self.a.tags else 0 * w
        col = mix(col, rgb(92, 78, 70), nail)
        nose = w * ss(.012, .004, self.a.part('nostril', b.p))
        col = mix(col, rgb(30, 21, 21), nose * .95)
        col = mix(col, rgb(48, 30, 29), w * ss(-.0105, -.0165, lip + .003 * mid) * .85)
        col = mix(col, rgb(52, 38, 36), self.pores(h) * w * .8)
        ball = self.a.on('eye', b.p, .004)
        ball = ball * ss(.034, .026, np.sqrt((h[:, 0] - .298) ** 2 + ((h[:, 1] - .166) * 1.25) ** 2))
        lash = w * ss(.040, .031, np.sqrt((h[:, 0] - .298) ** 2 + ((h[:, 1] - .166) * 1.25) ** 2)) * ss(.17, .19, hz)
        col = mix(col, rgb(50, 36, 34), lash * .8)
        col = mix(col, rgb(24, 14, 10), ball)
        col = col * (.62 + .38 * ss(.10, .75, ao))[:, None]
        wet = ss(-.2, .5, noise(c, (.35, .7, .35), 3, 81) + .5 * mid)
        rough = (.20 + .16 * wet + .10 * fold) if self.q['sink'] else (.50 + .18 * wet + .06 * mid + .15 * mud)
        rough = np.maximum(rough, nose * .9) * (1 - ball) + .06 * ball
        return np.clip(col, 0, 1), np.clip(rough, .05, 1)


# ── Nguni hide ───────────────────────────────────────────────────────────────
class NguniSkin:
    def __init__(self, a):
        self.a, self.H = a, a.frames['head']

    def face(self, p):
        """Head coordinates, pushed out of range away from the head so face marks stay on it."""
        h = self.H.inv(p)
        far = ss(.17, .24, np.hypot(h[:, 1] + .03, h[:, 2]))
        h[:, 0] -= far * 2
        return h

    def height(self, p):
        h = self.face(p)
        horn = self.a.on('horn', p)
        tuft = self.a.on('switch', p)
        z = .0010 * noise(p, (.045, .010, .010), 3, 1) * (1 - horn)                     # coat lies backward
        neck = ss(.40, .60, p[:, 0]) * ss(.02, -.05, h[:, 0]) * (1 - horn)
        q = p + .03 * np.stack([noise(p, .15, 2, 2), 0 * h[:, 0], 0 * h[:, 0]], 1)
        z += -.0018 * np.maximum(0, 1 - np.abs(noise(q, (.055, .30, .30), 2, 4)) * 2.2) ** 1.5 * neck
        z += .0030 * noise(p, .10, 2, 5) * (1 - horn)
        r = np.linalg.norm(self.H.inv(p) - (.0, .03, 0), axis=1)
        z += .0013 * np.sin(r * 330 + 3 * noise(p, .05, 2, 6)) * horn * ss(.26, .10, r)
        z += .0060 * noise(p, (.013, .16, .013), 2, 7) * tuft
        nose = ss(.385, .415, h[:, 0]) * ss(-.12, -.08, h[:, 1])
        f1, f2, _ = cells(p, .009, 8)
        z += -.0004 * np.exp(-(f2 - f1) / .16) * nose
        return z

    def coat(self, kind, p, n):
        """White coat and the pigment laid over it: colour, coverage."""
        h = self.face(p)
        head = ss(-.05, .03, h[:, 0])
        hz = np.abs(h[:, 2])
        w1 = np.stack([noise(p, .20, 4, 100 + k) for k in range(3)], 1)
        hair = noise(p, (.030, .0055, .0055), 3, 110)
        v = (p[:, 1] - .60) / .70                       # 0 at the belly line, 1 on the spine
        big = noise(p, (.42, .32, .42), 3, 120)
        leg = ss(.66, .50, p[:, 1]) * (1 - head)

        def spots(scale, dens, seed, jag=.30):
            q = p + .20 * scale * w1 + .10 * scale * np.stack([noise(p, scale * .35, 2, seed + k) for k in range(3)], 1)
            f1, _, r = cells(q, (scale * 1.15, scale, scale), seed)
            size = (.16 + .50 * r) * np.clip(dens, 0, 1.6)
            return ss(-.035, .035, size - f1 + jag * .16 * hair)

        ears = self.a.on('ear', p)
        eyes = ss(.050, .030, np.sqrt((h[:, 0] - .155) ** 2 + (h[:, 1] - .012) ** 2 + (hz - .100) ** 2) + .006 * hair + .010 * w1[:, 0])
        muzzle = ss(.385, .410, h[:, 0] + .012 * w1[:, 1] + .004 * hair)
        if kind == 'a':
            white, dark = rgb(222, 213, 197), rgb(33, 29, 28)
            band = np.exp(-((v - .56 - .10 * big) / .34) ** 2)
            fore = ss(.95, .25, p[:, 0]) * (.75 + .5 * ss(-.4, .6, big))
            d = (1 - head) * (band * 1.18 * fore + .30 * band) * (1 - leg)
            d = np.maximum(d, (1 - head) * ss(.35, .75, p[:, 0]) * ss(1.2, .3, v) * .95 * (.6 + big))
            cov = 1 - (1 - spots(.150, d * 1.10, 201)) * (1 - spots(.075, d * 1.05, 211)) * (1 - spots(.036, .20 + d * .75, 221) * (1 - .6 * leg))
            cov = np.maximum(cov, spots(.050, .70 * head * ss(.36, .10, h[:, 0]) * ss(.02, .09, hz), 231))
            cov = np.maximum(cov, spots(.045, .75 * leg * ss(.10, .40, p[:, 1]), 241))
        elif kind == 'b':
            white, dark = rgb(224, 211, 192), rgb(98, 54, 36)
            e = .22 * big + .16 * w1[:, 0] + .09 * noise(p, .055, 3, 130) + .030 * hair
            topb = .86 - .20 * ss(-.15, -.75, p[:, 0]) + .10 * ss(.35, .75, p[:, 0])
            side = ss(-.02, .02, v + e * .55 - .16) * ss(-.02, .02, topb - v + e * .55)
            cov = side * (1 - head) * (1 - leg)
            rim = np.exp(-((v - topb) / .13) ** 2) + .8 * np.exp(-((v - .12) / .12) ** 2)
            cov = np.maximum(cov, spots(.034, rim * .95 * (1 - head), 251))
            cov = np.maximum(cov, head * ss(-.006, .006, hz - .046 - .030 * w1[:, 1] - .006 * hair - .05 * ss(.22, .40, h[:, 0])))
            cov = np.maximum(cov, spots(.090, .95 * leg * ss(.08, .30, p[:, 1]), 261))
        else:
            white, dark = rgb(208, 188, 156), rgb(112, 74, 47)
            d = .62 + .55 * big + .30 * ss(.35, .8, p[:, 0]) - .30 * ss(.85, 1.0, v) - .45 * ss(.12, -.02, v)
            cov = 1 - (1 - spots(.030, d * .95, 271, .5)) * (1 - spots(.016, d * .95, 281, .6)) * (1 - spots(.062, (d - .35) * .95, 291))
            cov = np.maximum(cov * (1 - .5 * head), head * .72 * ss(.10, .34, h[:, 0] + .10 * w1[:, 0]))
            cov = np.maximum(cov, leg * ss(.52, .20, p[:, 1] + .10 * w1[:, 1]) * .70)
        cov = np.maximum.reduce([cov, ears * .97, eyes, muzzle])
        tone = 1 + .10 * hair + .10 * noise(p, .16, 3, 140)
        base = white * tone[:, None]
        # belly and lower legs carry a little dust, the topline bleaches
        base = mix(base, white * rgb(218, 200, 173), .75 * ss(.22, -.05, v))
        ink = dark * (tone + .16 * ss(.6, 1., v) + .10 * noise(p, .30, 3, 141))[:, None]
        return mix(base, ink, cov), dark

    def paint(self, kind, b, ao):
        p, h = b.p, self.face(b.p)
        col, dark = self.coat(kind, p, b.g)
        slate = rgb(44, 38, 38) if kind != 'c' else rgb(74, 54, 46)
        thin = ss(.62, .56, p[:, 1]) * ss(-.52, -.44, p[:, 0]) * ss(-.12, -.20, p[:, 0]) * ss(.13, .09, np.abs(p[:, 2])) * ss(.48, .54, p[:, 1])
        thin = np.maximum(thin, self.a.on('teat', p))
        col = mix(col, rgb(204, 156, 138), thin * .8)
        nose = ss(.400, .418, h[:, 0]) * ss(-.13, -.07, h[:, 1])
        col = mix(col, slate, nose * .92)
        nz = ss(.010, .003, self.a.part('nostril', p))
        col = mix(col, rgb(14, 11, 12), nz * .9)
        tuft = self.a.on('switch', p)
        strand = noise(p, (.010, .16, .010), 2, 7)
        t = rgb(226, 215, 196) if kind == 'b' else dark * 1.12
        col = mix(col, t * (1 + .22 * strand)[:, None], tuft)
        horn = self.a.on('horn', p, .003)
        r = np.linalg.norm(self.H.inv(p) - (.0, .03, 0), axis=1)
        root, tip = (rgb(196, 178, 146), rgb(46, 38, 34))
        ivory = mix(root, rgb(214, 199, 168), ss(.05, .16, r))
        ivory = ivory * (1 + .10 * np.sin(r * 330 + 3 * noise(p, .05, 2, 6)) * ss(.26, .1, r) + .10 * noise(p, (.02, .09, .02), 3, 9))[:, None]
        col = mix(col, mix(ivory, tip, ss(.28, .40, r + .02 * noise(p, .05, 2, 10))), horn)
        hoof = self.a.on('hoof', p, .005) * ss(.082, .070, p[:, 1])
        col = mix(col, rgb(62, 53, 46) * (1 + .16 * noise(p, (.05, .006, .05), 2, 11))[:, None], hoof)
        inner = self.a.on('ear', p) * ss(.35, .8, b.g @ self.H.d((1, .2, 0)))
        col = mix(col, col * .5 + rgb(120, 96, 84) * .35, inner * .6)
        ball = self.a.on('eye', p, .003) * ss(.0225, .0190, np.sqrt((h[:, 0] - .155) ** 2 + ((h[:, 1] - .012) * 1.15) ** 2))
        col = mix(col, rgb(20, 13, 10), ball)
        col = col * (.55 + .45 * ss(.08, .72, ao))[:, None]
        rough = np.full(len(p), .60) + .06 * noise(p, .05, 2, 12)
        for m, r0 in ((horn, .36), (nose, .42), (hoof, .50), (ball, .07)):
            rough = rough * (1 - m) + r0 * m
        return np.clip(col, 0, 1), np.clip(rough, .05, 1)


# ── Build ────────────────────────────────────────────────────────────────────
def lowpoly(a, h, tris, weight, ylo=None):
    v, f = a.mesh(h, ylo)
    v = a.project(v, 2)
    V, F = decimate(v, f, tris, weight(v))
    V = a.project(V, 4) if ylo is None else np.where((V[:, 1] > ylo + .05)[:, None], a.project(V, 4), V)
    return V, F


def occlusion(a, b, h, reach):
    lo, F = a.volume(h)
    return _occlude(b.p, b.g, F, lo, h, sphere(160), reach)


def build_hippo(size, ss_, out):
    nodes, mats, images = [], [], []
    for i, pose in enumerate(('hippo_rest', 'hippo_bank')):
        a = hippo(pose)
        H = a.frames['head']

        def weight(v):
            h = H.inv(v)
            w = 1 + 1.6 * ss(-.05, .08, h[:, 0])
            w += 1.6 * sum(ss(.03, 0, a.part(t, v)) for t in ('ear', 'eye', 'nostril'))
            if pose == 'hippo_rest':
                return np.where(v[:, 1] < -.12, .12, w)
            trunk = ss(.05, -.05, h[:, 0]) * ss(.55, .70, v[:, 1])
            return w + .5 * trunk * (ss(1.0, 1.25, v[:, 1]) + ss(-1.0, -1.25, v[:, 0])) + 1.4 * ss(.20, .12, v[:, 1])
        v, f = lowpoly(a, .013, 6800, weight)
        n = unit(a.grad(v, .004))
        m, f, uv, charts = unwrap(v, f, n, size)
        v, n = v[m].astype(np.float32).astype(float), n[m]
        n8, nq, uv16, uvq = quantise(n, uv)
        b = Bake(a, v, nq, uvq, f, size * ss_, .003)
        skin = HippoSkin(pose, a)
        nw = b.relief(skin.height, .0016)
        ao = occlusion(a, b, .022, .55)
        col, rough = skin.paint(b, ao)
        base, q1 = fit(b.image(col, size), 95_000, 88)
        nrm, q2 = fit(b.image(b.tangent(nw), size), 130_000, 90)
        orm, q3 = fit(b.image(np.stack([ao, rough, 0 * ao], 1), size // 2), 26_000, 84)
        k = len(images)
        images += [(pose + '_base', base), (pose + '_normal', nrm), (pose + '_orm', orm)]
        mats.append(dict(name=pose, normalTexture=dict(index=k + 1), occlusionTexture=dict(index=k + 2),
                         pbrMetallicRoughness=dict(baseColorTexture=dict(index=k), metallicRoughnessTexture=dict(index=k + 2),
                                                   metallicFactor=0.0, roughnessFactor=1.0)))
        nodes.append((pose, dict(v=v, n8=n8, uv16=uv16, f=f), i))
        print(pose, 'tris', len(f), 'verts', len(v), 'charts', charts, 'webp q', q1, q2, q3, [len(base), len(nrm), len(orm)])
    path = os.path.join(out, 'hippo.glb')
    print(path, write_glb(path, nodes, mats, images))


def build_nguni(size, ss_, out):
    a, g = nguni('nguni_stand'), nguni('nguni_graze')
    H = a.frames['head']

    def weight(v):
        h = H.inv(v)
        horn, hoof = a.on('horn', v), a.on('hoof', v, .008)
        w = 1 + 1.7 * ss(-.03, .03, h[:, 0]) * ss(1.15, 1.2, v[:, 1]) + 1.1 * ss(.62, .5, v[:, 1])
        w += .7 * ss(1.12, 1.22, v[:, 1]) * ss(.75, .6, v[:, 0]) + .7 * ss(-.45, -.60, v[:, 0]) * ss(.8, .95, v[:, 1])
        w += a.on('ear', v) + a.on('teat', v)
        w += (2.6 - w) * horn
        return w + (1.7 - w) * hoof
    v, f = lowpoly(a, .0062, 6000, weight)
    w = g.project(a.carry(g, v, .05), 5)
    na, ng = unit(a.grad(v, .003)), unit(g.grad(w, .003))
    m, f, uv, charts = unwrap(v, f, na, size)
    v, w = v[m].astype(np.float32).astype(float), w[m]
    n8, nq, uv16, uvq = quantise(na[m], uv)
    g8 = quantise(ng[m], uv)[0]
    b = Bake(a, v, nq, uvq, f, size * ss_, .0018)
    skin = NguniSkin(a)
    nw = b.relief(skin.height, .0010)
    ao = occlusion(a, b, .012, .40)
    c = Bake.__new__(Bake)
    c.p = g.project(a.carry(g, b.p, .05), 3)
    c.g = unit(g.grad(c.p, .0018))
    ao = .5 * (ao + occlusion(g, c, .012, .40))
    nrm, q2 = fit(b.image(b.tangent(nw), size), 170_000, 90)
    for kind in 'abc':
        col, rough = skin.paint(kind, b, ao)
        d, q = fit(b.image(col, size), 176_000, 90)
        with open(os.path.join(out, f'nguni-hide-{kind}.webp'), 'wb') as o:
            o.write(d)
        print('hide', kind, len(d), 'q', q)
    orm, q3 = fit(b.image(np.stack([ao, rough, 0 * ao], 1), size // 2), 40_000, 84)
    mats = [dict(name='nguni_hide', normalTexture=dict(index=0), occlusionTexture=dict(index=1),
                 pbrMetallicRoughness=dict(metallicRoughnessTexture=dict(index=1), metallicFactor=0.0, roughnessFactor=1.0))]
    path = os.path.join(out, 'nguni.glb')
    n = write_glb(path, [('nguni_stand', dict(v=v, n8=n8, uv16=uv16, f=f), 0), ('nguni_graze', dict(v=w, n8=g8, uv16=uv16, f=f), 0)],
                  mats, [('nguni_normal', nrm), ('nguni_orm', orm)])
    print(path, n, 'tris', len(f), 'verts', len(v), 'charts', charts, 'webp q', q2, q3, [len(nrm), len(orm)])


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('what', choices=('hippo', 'nguni', 'all'))
    ap.add_argument('--size', type=int, default=1024)
    ap.add_argument('--samples', type=int, default=2, help='texels are evaluated at size x samples and averaged')
    ap.add_argument('--out', default=OUT)
    o = ap.parse_args()
    os.makedirs(o.out, exist_ok=True)
    if o.what in ('hippo', 'all'):
        build_hippo(o.size, o.samples, o.out)
    if o.what in ('nguni', 'all'):
        build_nguni(o.size, o.samples, o.out)
