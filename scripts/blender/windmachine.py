"""Film-set wind machine: geometry, sandbag simulation, UVs, bakes, textures, GLB.

    python windmachine.py [stage ...]      stages: geo bake paint export (default: all)

Runs under Blender as a Python module (bpy) with numpy, scipy, numba and pillow.
Work files go to $WM_WORK (default <tmp>/windmachine). $WM_SIZE sets the texture size
(2048), $WM_GLTF_TRANSFORM the path of the @gltf-transform/cli executable.
Output: public/world/windmachine.glb or $WM_OUT (+Y up, base at y=0, blows toward -x).
Everything below is Z-up in metres: x fore-aft (front is -x), -y is the camera side.
"""
import math, os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
from numba import njit, prange, set_num_threads
from scipy import ndimage

set_num_threads(2)
ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get('WM_WORK', Path(tempfile.gettempdir()) / 'windmachine'))
OUT = Path(os.environ.get('WM_OUT', ROOT / 'public' / 'world' / 'windmachine.glb'))
SIZE = int(os.environ.get('WM_SIZE', 2048))
AXLE = 1.18
BLADE_X = -0.045
UP, X, Y = np.array([0, 0, 1.]), np.array([1., 0, 0]), np.array([0, 1., 0])


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def azimuth(deg):
    a = math.radians(deg)
    return np.array([math.cos(a), math.sin(a), 0.])


# ------------------------------------------------------------------ mesh builder
class Builder:
    """Triangles with metric UVs. Vertices shared inside a part shade smooth;
    islands with the same share key are packed once and painted once."""

    def __init__(self):
        self.V, self.T, self.UV, self.ISL, self.PART, self.GA = [], [], [], [], [], []
        self.nv, self.parts, self.islands, self.cur = 0, [], [], None

    def part(self, name, node='stand', mat='enamel', wear=.35, dens=1., share=None, bevel=.0025, dust=1.):
        self.parts.append(dict(name=name, node=node, mat=mat, wear=wear, dens=dens, share=share,
                               bevel=bevel, dust=dust, nisl=0, seed=len(self.parts)))
        self.cur = len(self.parts) - 1

    def island(self, dens=1.):
        p = self.parts[self.cur]
        key = f"{p['share']}/{p['nisl']}" if p['share'] else f"#{self.cur}/{p['nisl']}"
        p['nisl'] += 1
        self.islands.append(dict(key=key, dens=p['dens'] * dens))
        return len(self.islands) - 1

    def verts(self, P):
        P = np.asarray(P, float).reshape(-1, 3)
        base = self.nv
        self.V.append(P)
        self.nv += len(P)
        return base

    def tris(self, T, uv, isl, area=None):
        T = np.asarray(T, int).reshape(-1, 3)
        if not len(T):
            return
        self.T.append(T)
        self.UV.append(np.asarray(uv, float).reshape(-1, 3, 2))
        self.ISL.append(np.broadcast_to(isl, len(T)).copy())
        self.PART.append(np.full(len(T), self.cur))
        self.GA.append(np.full(len(T), -1.) if area is None else np.broadcast_to(area, len(T)).astype(float))

    def grid(self, idx, uv, isl, P, flip=False, poles=()):
        """idx (ni,nj) vertex ids, uv (ni,nj,2). Quads face dj x di."""
        ni, nj = idx.shape
        T, U, G = [], [], []
        for i in range(ni - 1):
            for j in range(nj - 1):
                c = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]
                if flip:
                    c = c[::-1]
                p = [P[idx[a]] for a in c]
                pole = [k for k in range(4) if c[k] in poles]
                if pole[0] % 2 == 0 if pole else np.linalg.norm(p[0] - p[2]) < np.linalg.norm(p[1] - p[3]):
                    ts = ((0, 1, 2), (0, 2, 3))
                else:
                    ts = ((0, 1, 3), (1, 2, 3))
                g = .5 * np.linalg.norm(np.cross(p[2] - p[0], p[3] - p[1]))
                for t in ts:
                    q = [p[k] for k in t]
                    if np.linalg.norm(np.cross(q[1] - q[0], q[2] - q[0])) < 1e-11:
                        continue
                    T.append([idx[c[k]] for k in t])
                    U.append([uv[c[k]] for k in t])
                    G.append(g)
        self.tris(T, U, isl, np.array(G))

    # ---- shapes
    def lathe(self, prof, o, a, ref, segs, hard=(), uvbreak=(), sectors=1, th0=0., dens=None, closed=False, warp=None):
        """Revolve (along, radius) points. Outside lies on the outer side when 'along' grows."""
        prof = [tuple(p) for p in prof] + ([tuple(prof[0])] if closed else [])
        o, a = np.asarray(o, float), unit(a)
        ex = unit(np.asarray(ref, float) - a * np.dot(ref, a))
        ey = np.cross(a, ex)
        th = th0 + np.arange(segs + 1) / segs * 2 * np.pi
        n = len(prof)
        cuts = sorted(set(hard) | set(uvbreak) | {0, n - 1})
        ring = {}

        def emit(i):
            al, r = prof[i]
            m = 1 if r < 1e-9 else segs
            P = o + al * a + r * (np.cos(th[:m, None]) * ex + np.sin(th[:m, None]) * ey)
            if warp is not None and m > 1:
                P = warp(P)
            b = self.verts(P)
            return np.full(segs + 1, b) if m == 1 else b + np.r_[np.arange(segs), 0]
        for s in range(len(cuts) - 1):
            i0, i1 = cuts[s], cuts[s + 1]
            rows = []
            for i in range(i0, i1 + 1):
                fresh = i not in ring or (i == i0 and i in hard)
                if closed and i == n - 1 and 0 not in hard:
                    ring[i] = ring[0]
                elif fresh:
                    ring[i] = emit(i)
                rows.append(ring[i])
            idx = np.array(rows)
            pr = np.array(prof[i0:i1 + 1])
            d = np.r_[0, np.cumsum(np.hypot(*np.diff(pr, axis=0).T))]
            allP = np.concatenate(self.V)
            dn = 1. if dens is None else dens[s]
            if abs(pr[-1, 1] - pr[0, 1]) > 1.2 * np.abs(np.diff(pr[:, 0])).sum():
                rho = pr[0, 1] + np.sign(pr[-1, 1] - pr[0, 1]) * d
                if rho.min() < 0:
                    rho = rho - rho.min()
                uv = np.stack([rho[:, None] * np.cos(th), rho[:, None] * np.sin(th)], -1)
                self.grid(idx, uv, self.island(dn), allP)
            else:
                k = segs // sectors
                rm = pr[:, 1].max()
                for c in range(sectors):
                    sl = slice(c * k, (c + 1) * k + 1 if c < sectors - 1 else segs + 1)
                    uv = np.stack(np.broadcast_arrays((th[sl] - th[sl][0]) * rm, d[:, None]), -1)
                    self.grid(idx[:, sl], uv, self.island(dn), allP)

    def sweep(self, P, caps=(True, True), hard=(), vbreak=(), runs=None, wire=None):
        """Skin closed sections P (ni,nj,3), each running counter-clockwise about the path. vbreak/hard: section indices that split UVs/normals."""
        ni, nj = P.shape[:2]
        dl = np.linalg.norm(np.diff(P.mean(1), axis=0), axis=1)
        u = np.r_[0, np.cumsum(dl)]
        Q = np.concatenate([P, P[:, :1]], 1)
        v = np.r_[0, np.cumsum(np.linalg.norm(np.diff(Q, axis=1), axis=2).mean(0))]
        cuts = sorted(set(hard) | set(vbreak))
        base = self.verts(P)
        ids = base + np.arange(ni * nj).reshape(ni, nj)
        cols = {j: ids[:, j] for j in range(nj)}
        chunks = [(0, ni - 1)]
        if runs:
            chunks, s = [], 0
            for i in range(1, ni):
                if u[i] - u[s] > runs or i == ni - 1:
                    e = i if u[i] - u[s] <= runs * 1.02 else i - 1
                    chunks.append((s, e))
                    if e != i and i == ni - 1:
                        chunks.append((e, i))
                    s = e
        order = cuts if cuts else [0]
        for c, j0 in enumerate(order):
            j1 = order[(c + 1) % len(order)]
            js = list(range(j0, (j1 if j1 > j0 else j1 + nj) + 1))
            col = []
            for k, j in enumerate(js):
                jm = j % nj
                if k == len(js) - 1 and jm in hard:
                    b = self.verts(P[:, jm])
                    col.append(b + np.arange(ni))
                else:
                    col.append(cols[jm])
            idx = np.array(col).T
            vv = np.array([v[j] if j < nj else v[-1] + v[j - nj] for j in js]) - v[j0]
            allP = np.concatenate(self.V)
            for s, e in chunks:
                uv = np.stack(np.broadcast_arrays((u[s:e + 1] - u[s])[:, None], vv), -1)
                isl = wire if wire is not None else self.island()
                self.grid(idx[s:e + 1], uv, isl, allP)
        for end, on in zip((0, ni - 1), caps):
            if not on:
                continue
            R = P[end]
            c0 = R.mean(0)
            b = self.verts(R)
            e1 = unit(R[0] - c0)
            nrm = unit(np.cross(R[0] - c0, R[nj // 4] - c0))
            e2 = np.cross(nrm, e1)
            uvc = np.stack([(R - c0) @ e1, (R - c0) @ e2], -1)
            T = [(0, k, k + 1) for k in range(1, nj - 1)]
            if end == 0:
                T = [t[::-1] for t in T]
            ar = .5 * abs(np.sum(uvc[:, 0] * np.roll(uvc[:, 1], -1) - uvc[:, 1] * np.roll(uvc[:, 0], -1)))
            isl = wire if wire is not None else self.island()
            uvt = uvc[np.array(T)] * (0 if wire is not None else 1) + (np.array([.01, .004]) if wire is not None else 0)
            self.tris(b + np.array(T), uvt, isl, ar)

    def tube(self, path, r, sides=8, caps=(True, True), closed=False, runs=None, wire=None, roll=0., vbreak=()):
        path = np.asarray(path, float)
        n = len(path)
        r = np.broadcast_to(r, n)
        t = np.gradient(path, axis=0)
        if closed:
            t[0] = t[-1] = path[1] - path[-2]
        t = unit(t)
        k = np.zeros((n, 3))
        a = UP if abs(t[0][2]) < .9 else X
        k[0] = unit(a - t[0] * (a @ t[0]))
        for i in range(1, n):
            k[i] = unit(k[i - 1] - t[i] * (k[i - 1] @ t[i]))
        b = np.cross(t, k)
        th = roll + np.arange(sides) / sides * 2 * np.pi
        # mitre so bends keep their section
        P = path[:, None] + r[:, None, None] * (np.cos(th)[None, :, None] * k[:, None] + np.sin(th)[None, :, None] * b[:, None])
        self.sweep(P, caps=caps, runs=runs, wire=wire, vbreak=vbreak)

    def box(self, c, size, R=np.eye(3), ch=0.):
        """Axis box in frame R (columns). ch > 0 adds a real chamfer."""
        c, h, R = np.asarray(c, float), np.asarray(size, float) / 2, np.asarray(R, float)
        if ch <= 0:
            for ax in range(3):
                for s in (1, -1):
                    a1, a2 = (ax + 1) % 3, (ax + 2) % 3
                    q = np.zeros((4, 3))
                    q[:, ax] = s * h[ax]
                    q[:, a1] = np.array([-1, 1, 1, -1]) * h[a1]
                    q[:, a2] = np.array([-1, -1, 1, 1]) * h[a2]
                    if s < 0:
                        q = q[::-1]
                    b = self.verts(c + q @ R.T)
                    uv = q[:, [a1, a2]]
                    self.tris([(b, b + 1, b + 2), (b, b + 2, b + 3)], uv[[0, 1, 2, 0, 2, 3]], self.island())
            return
        ids = {}
        pts = {}
        for sx in (1, -1):
            for sy in (1, -1):
                for sz in (1, -1):
                    sg = np.array([sx, sy, sz])
                    for ax in range(3):
                        q = sg * (h - ch)
                        q[ax] = sg[ax] * h[ax]
                        pts[(ax, sx, sy, sz)] = q
        keys = list(pts)
        b = self.verts(c + np.array([pts[k] for k in keys]) @ R.T)
        ids = {k: b + i for i, k in enumerate(keys)}
        isl = {(ax, s): self.island() for ax in range(3) for s in (1, -1)}

        def face(ks, own):
            ax = own[0]
            a1, a2 = (ax + 1) % 3, (ax + 2) % 3
            q = np.array([pts[k] for k in ks])
            n = np.cross(q[1] - q[0], q[2] - q[0])
            if n @ q.mean(0) < 0:
                ks, q = ks[::-1], q[::-1]
            ar = np.linalg.norm(n) * (1 if len(ks) == 4 else .5)
            for t in ((0, 1, 2), (0, 2, 3))[:len(ks) - 2]:
                self.tris([[ids[ks[k]] for k in t]], [q[k][[a1, a2]] for k in t], isl[own], ar)
        for ax in range(3):
            a1, a2 = (ax + 1) % 3, (ax + 2) % 3
            for s in (1, -1):
                def key(axis, u, v):
                    g = [0, 0, 0]
                    g[ax], g[a1], g[a2] = s, u, v
                    return (axis, *g)
                face([key(ax, -1, -1), key(ax, 1, -1), key(ax, 1, 1), key(ax, -1, 1)], (ax, s))
                for u in (1, -1):
                    face([key(ax, u, -1), key(ax, u, 1), key(a1, u, 1), key(a1, u, -1)], (ax, s))
        for k in [k for k in keys if k[0] == 0]:
            g = k[1:]
            face([(0, *g), (1, *g), (2, *g)], (2, g[2]))

    def prism(self, poly, h, o, ex, ey, ch=0., base=True):
        """Extrude a star-shaped CCW polygon by h along ex x ey; ch chamfers the far rim."""
        poly = np.asarray(poly, float)
        o, ex, ey = np.asarray(o, float), unit(ex), unit(ey)
        ez = np.cross(ex, ey)
        if np.sum(poly[:, 0] * np.roll(poly[:, 1], -1) - poly[:, 1] * np.roll(poly[:, 0], -1)) < 0:
            poly = poly[::-1]
        n = len(poly)
        w = lambda q, z: o + q[:, :1] * ex + q[:, 1:] * ey + z * ez
        ar = .5 * abs(np.sum(poly[:, 0] * np.roll(poly[:, 1], -1) - poly[:, 1] * np.roll(poly[:, 0], -1)))
        fan = np.array([(0, k, k + 1) for k in range(1, n - 1)])
        top = poly
        if ch > 0:
            e = unit(np.roll(poly, -1, 0) - poly)
            nr = np.stack([-e[:, 1], e[:, 0]], -1)
            m = unit(nr + np.roll(nr, 1, 0))
            top = poly + m * ch / np.maximum((m * nr).sum(1), .35)[:, None]
        if base:
            b0 = self.verts(w(poly, 0))
            self.tris(b0 + fan[:, ::-1], poly[fan[:, ::-1]], self.island(), ar)
        i1 = self.island()
        b1 = self.verts(w(top, h))
        self.tris(b1 + fan, top[fan], i1, ar)
        if ch > 0:
            b2 = self.verts(w(poly, h - ch))
            for k in range(n):
                l = (k + 1) % n
                self.tris([(b2 + k, b2 + l, b1 + l), (b2 + k, b1 + l, b1 + k)],
                          [poly[k], poly[l], top[l], poly[k], top[l], top[k]], i1)
        sidei, u = self.island(), 0.
        for k in range(n):
            l = (k + 1) % n
            d = np.linalg.norm(poly[l] - poly[k])
            b = self.verts(np.concatenate([w(poly[[k, l]], 0), w(poly[[l, k]], h - ch)]))
            uv = np.array([(u, 0), (u + d, 0), (u + d, h - ch), (u, h - ch)])
            self.tris([(b, b + 1, b + 2), (b, b + 2, b + 3)], uv[[0, 1, 2, 0, 2, 3]], sidei)
            u += d

    def bolt(self, p, a, r=.007, h=.006, node='head', mat='zinc'):
        self.part('bolt', node, mat, wear=.5, dens=1.6, share='bolt', bevel=.0012)
        ref = X if abs(np.dot(unit(a), X)) < .9 else UP
        p, a = np.asarray(p, float), unit(a)
        self.hex(p, a, ref, r, h)

    def hex(self, p, a, ref, r, h):
        ex = unit(ref - a * np.dot(ref, a))
        th = np.arange(6) * np.pi / 3
        self.prism(np.stack([np.cos(th), np.sin(th)], 1) * r, h + .001, p - a * .001, ex, np.cross(a, ex), base=False)

    def finish(self):
        V, T = np.concatenate(self.V), np.concatenate(self.T)
        UV, ISL, PART, GA = map(np.concatenate, (self.UV, self.ISL, self.PART, self.GA))
        p = V[T]
        fn = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        A = .5 * np.linalg.norm(fn, axis=1)
        fn = unit(fn)
        w = np.where(GA > 0, GA, A)
        acc = np.zeros_like(V)
        for k in range(3):
            e1, e2 = unit(p[:, (k + 1) % 3] - p[:, k]), unit(p[:, (k + 2) % 3] - p[:, k])
            ang = np.arccos(np.clip((e1 * e2).sum(1), -1, 1))
            np.add.at(acc, T[:, k], fn * (w * ang)[:, None])
        N = unit(acc)[T]
        return dict(V=V, T=T, UV=UV, ISL=ISL, PART=PART, N=N, FN=fn)


# ------------------------------------------------------------------ curves
def catmull(P, n=12):
    P = np.asarray(P, float)
    Q = np.concatenate([[2 * P[0] - P[1]], P, [2 * P[-1] - P[-2]]])
    out = []
    for i in range(1, len(Q) - 2):
        p0, p1, p2, p3 = Q[i - 1:i + 3]
        d = [max(np.linalg.norm(b - a), 1e-6) ** .5 for a, b in ((p0, p1), (p1, p2), (p2, p3))]
        t0, t1, t2, t3 = 0, d[0], d[0] + d[1], sum(d)
        for t in np.linspace(t1, t2, n, endpoint=False):
            A1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            A2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            A3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            B1 = (t2 - t) / (t2 - t0) * A1 + (t - t0) / (t2 - t0) * A2
            B2 = (t3 - t) / (t3 - t1) * A2 + (t - t1) / (t3 - t1) * A3
            out.append((t2 - t) / (t2 - t1) * B1 + (t - t1) / (t2 - t1) * B2)
    return np.array(out + [P[-1]])


def thin(P, tol, longest=.25, turn=20.):
    """Drop samples while the polyline stays within tol of the curve and turns gently."""
    keep, i = [0], 0
    tg = unit(np.gradient(P, axis=0))
    cosmax = math.cos(math.radians(turn))
    while i < len(P) - 1:
        j = i + 1
        while j + 1 < len(P):
            a, b = P[i], P[j + 1]
            L = np.linalg.norm(b - a)
            q = P[i:j + 2] - a
            d = unit(b - a)
            if L > longest or tg[i] @ tg[j + 1] < cosmax or np.linalg.norm(q - (q @ d)[:, None] * d, axis=1).max() > tol:
                break
            j += 1
        keep.append(j)
        i = j
    return P[keep]


def arc_corner(a, c, b, r, n):
    """Points rounding corner c between a and b with radius r."""
    u, v = unit(a - c), unit(b - c)
    half = math.acos(np.clip(u @ v, -1, 1)) / 2
    d = r / math.tan(half)
    o = c + unit(u + v) * r / math.sin(half)
    p, q = c + u * d - o, c + v * d - o
    w = math.acos(np.clip(unit(p) @ unit(q), -1, 1))
    s = np.linspace(0, 1, n)
    return np.array([o + (math.sin((1 - t) * w) * p + math.sin(t * w) * q) / math.sin(w) for t in s])


# ------------------------------------------------------------------ sandbag
LEG_AZ = (-168., -48., 72.)
BAG_AZ, BAG_R = LEG_AZ[0], .335
NT, NS, HT, HS = 96, 40, .52, .225
NECK = (42, 54)


@njit(cache=True, fastmath=True)
def _bag(X, V, E, L, C, M, tri, lobe, target, legz, steps, sub, iters, out):
    n = len(X)
    dt = 1 / 60 / sub
    P0, vol, ztop = np.zeros(2), np.zeros(2), np.zeros(2)
    F, Q = np.zeros((n, 3)), np.zeros((n, 3))
    for st in range(steps * sub):
        F[:] = 0
        vol[:] = 0
        ztop[:] = -9
        for k in range(len(tri)):
            m = lobe[k]
            if m < 0:
                continue
            a, b, c = tri[k, 0], tri[k, 1], tri[k, 2]
            ztop[m] = max(ztop[m], X[a, 2], X[b, 2], X[c, 2])
            vol[m] += (X[a, 0] * (X[b, 1] * X[c, 2] - X[b, 2] * X[c, 1]) + X[a, 1] * (X[b, 2] * X[c, 0] - X[b, 0] * X[c, 2])
                       + X[a, 2] * (X[b, 0] * X[c, 1] - X[b, 1] * X[c, 0])) / 6
        ramp = min(1., (st + 1) / (40. * sub))
        for m in range(2):
            P0[m] = min(max(P0[m] + 9e5 * (target * ramp - vol[m]), -2500.), 9000.)
        for k in range(len(tri)):
            m = lobe[k]
            if m < 0:
                continue
            a, b, c = tri[k, 0], tri[k, 1], tri[k, 2]
            p = max(40., P0[m] + 1600 * 9.81 * (ztop[m] - (X[a, 2] + X[b, 2] + X[c, 2]) / 3)) / 6
            ux, uy, uz = X[b, 0] - X[a, 0], X[b, 1] - X[a, 1], X[b, 2] - X[a, 2]
            vx, vy, vz = X[c, 0] - X[a, 0], X[c, 1] - X[a, 1], X[c, 2] - X[a, 2]
            fx, fy, fz = (uy * vz - uz * vy) * p, (uz * vx - ux * vz) * p, (ux * vy - uy * vx) * p
            for q in (a, b, c):
                F[q, 0] += fx
                F[q, 1] += fy
                F[q, 2] += fz
        for i in range(n):
            s = 0.
            for d in range(3):
                Q[i, d] = X[i, d]
                V[i, d] = (V[i, d] + dt * (F[i, d] / .0016 - (9.81 if d == 2 else 0.))) * .982
                s += V[i, d] ** 2
            s = min(1., 2.5 / (np.sqrt(s) + 1e-9))
            for d in range(3):
                V[i, d] *= s
                X[i, d] += dt * V[i, d]
        for it in range(iters):
            for k in range(len(E)):
                i, j = E[k, 0], E[k, 1]
                dx, dy, dz = X[i, 0] - X[j, 0], X[i, 1] - X[j, 1], X[i, 2] - X[j, 2]
                l = np.sqrt(dx * dx + dy * dy + dz * dz) + 1e-9
                w = (l - L[k]) / l * .5 * C[k]
                if l < L[k]:
                    w *= M[k]
                X[i, 0] -= w * dx
                X[i, 1] -= w * dy
                X[i, 2] -= w * dz
                X[j, 0] += w * dx
                X[j, 1] += w * dy
                X[j, 2] += w * dz
            for i in range(n):
                if X[i, 2] < .003:
                    X[i, 2] = .003
                    X[i, 0] += .4 * (Q[i, 0] - X[i, 0])
                    X[i, 1] += .4 * (Q[i, 1] - X[i, 1])
                dy, dz = X[i, 1], X[i, 2] - legz
                r = np.sqrt(dy * dy + dz * dz) + 1e-9
                legr = .0445 - .035 * X[i, 0]
                if r < legr:
                    X[i, 1] += dy / r * (legr - r)
                    X[i, 2] += dz / r * (legr - r)
                    X[i, 0] += .5 * (Q[i, 0] - X[i, 0])
                    X[i, 1] += .5 * (Q[i, 1] - X[i, 1])
        for i in range(n):
            for d in range(3):
                V[i, d] = (X[i, d] - Q[i, d]) / dt
    out[0], out[1] = vol[0], vol[1]
    return X


def sandbag():
    """Two sewn pouches of dry sand joined by a flat neck, dropped over a leg.
    Local frame: x out along the leg, y across it. Returns the two panel grids."""
    cached = WORK / 'bag.npy'
    if cached.exists():
        return np.load(cached)
    r = np.random.default_rng(7)
    top = np.arange((NT + 1) * (NS + 1)).reshape(NT + 1, NS + 1)
    bot = top.copy()
    n = top.size
    for i in range(NT + 1):
        for j in range(NS + 1):
            if 0 < i < NT and 0 < j < NS and not NECK[0] <= i <= NECK[1]:
                bot[i, j] = n
                n += 1
    s, t = np.linspace(-HS / 2, HS / 2, NS + 1), np.linspace(-HT / 2, HT / 2, NT + 1)
    P = np.zeros((n, 3))
    for g, z in ((bot, -.004), (top, .004)):
        P[g.ravel()] = np.stack([np.tile(s, NT + 1), np.repeat(t, NS + 1), np.full(top.size, z)], 1)
    P[:, 2] += .278 + r.normal(0, .0006, n)
    # start already folded over the leg so the lobes do not swing
    k = np.clip(np.abs(P[:, 1]) - .035, 0, None)
    ang = np.clip(k / .05, 0, 1.25)
    y = np.sign(P[:, 1]) * (np.minimum(np.abs(P[:, 1]), .035) + k * np.cos(ang))
    P[:, 2] -= k * np.sin(ang) * .8
    P[:, 1] = y
    P[:, 0] += .012 * np.sign(P[:, 1]) * np.abs(P[:, 1]) / .3
    E, L, C, M = [], [], [], []
    ds, dt = HS / NS, HT / NT
    for g in (top, bot):
        for di, dj, c, m in ((1, 0, 1., .35), (0, 1, 1., .35), (1, 1, .5, .15), (1, -1, .5, .15), (2, 0, .05, 1.), (0, 2, .05, 1.), (4, 0, .006, 1.), (0, 4, .006, 1.)):
            for i in range(0, NT + 1 - di):
                for j in range(max(0, -dj), NS + 1 - max(0, dj)):
                    E.append((g[i, j], g[i + di, j + dj]))
                    # stitched edges are drawn up, which is what puckers the cloth beside them
                    seam = (di == 0 and i in (0, NT, *NECK)) or (dj == 0 and j in (0, NS))
                    L.append(math.hypot(di * dt, dj * ds) * (.925 if seam else 1.))
                    C.append(c)
                    M.append(m)
    order = np.random.default_rng(3).permutation(len(E))
    E, L, C, M = np.array(E)[order], np.array(L)[order], np.array(C)[order], np.array(M)[order]
    tri, lobe = [], []
    for g, flip in ((top, False), (bot, True)):
        for i in range(NT):
            for j in range(NS):
                a, b, c, d = g[i, j], g[i, j + 1], g[i + 1, j + 1], g[i + 1, j]
                q = [(a, b, c), (a, c, d)]
                m = 0 if i < NECK[0] else 1 if i >= NECK[1] else -1
                tri += [x[::-1] for x in q] if flip else q
                lobe += [m, m]
    out = np.zeros(2)
    Xs = _bag(P, np.zeros_like(P), E, L, C, M, np.array(tri), np.array(lobe), .00138, .2155, 260, 5, 8, out)
    print('sandbag litres', (out * 1000).round(2), 'z', Xs[:, 2].min().round(3), Xs[:, 2].max().round(3))
    np.save(cached, np.stack([Xs[top], Xs[bot]]))
    return Xs[top], Xs[bot]


# ------------------------------------------------------------------ the machine
def drum_warp(P):
    """Rolled sheet is never round: slow ovality and a few shallow dents."""
    q = P - [0, 0, AXLE]
    th = np.arctan2(q[:, 2], q[:, 1])
    d = .0014 * np.sin(2 * th + .7) + .0009 * np.sin(5 * th + 1.9 + 4 * q[:, 0])
    for a, x, w, h in ((2.05, -.06, .10, .0018), (3.62, .05, .13, .0026), (4.4, -.12, .09, .002), (.8, .1, .12, .0026)):
        da = (th - a + np.pi) % (2 * np.pi) - np.pi
        d -= h * np.exp(-((da * .46 / w) ** 2 + ((q[:, 0] - x) / w) ** 2))
    e = unit(np.stack([0 * th, q[:, 1], q[:, 2]], 1))
    return P + e * d[:, None]


def spiral(r0, r1, pitch, x_of_r, tol, turn, phase=0.):
    turns = (r1 - r0) / pitch
    th = np.linspace(0, turns * 2 * np.pi, int(turns * 160))
    r = r0 + pitch * th / (2 * np.pi)
    P = np.stack([x_of_r(r), r * np.cos(th + phase), r * np.sin(th + phase) + AXLE], 1)
    return thin(P, tol, turn=turn)


def build():
    b = Builder()
    C = np.array([0, 0, AXLE])
    ring = lambda deg: np.array([0, math.cos(math.radians(deg)), math.sin(math.radians(deg))])

    # ---- drum: one closed section, lip to lip
    lip = lambda cx, ang: [(cx + .0115 * math.cos(math.radians(a)), .4715 + .0115 * math.sin(math.radians(a))) for a in ang]
    rib = lambda c: [(c - .015, .461), (c - .006, .4672), (c + .006, .4672), (c + .015, .461)]
    prof = [(-.2085, .4565)] + lip(-.2085, (212, 154, 96, 38)) + [(-.1955, .461)] + rib(-.160) + rib(.160) + [(.1955, .461)] + lip(.2085, (142, 84, 26, -32)) + [(.2085, .4565)]
    b.part('drum', 'head', 'enamel', wear=.5, dens=1.45, bevel=.002)
    n = len(prof)
    b.lathe(prof, C, X, Y, 42, uvbreak=(n - 1,), sectors=2, th0=math.pi / 2, closed=True, warp=drum_warp, dens=(1., .50))

    wire = 'wire'
    b.part('wire', 'head', 'wire', dens=1.0, share=wire)
    wi = b.island()
    RUN = .8
    b.V.append(np.zeros((0, 3)))
    # ---- front guard
    xf = lambda r: -.2235 - .034 * (1 - np.clip(r / .462, 0, 1) ** 2)
    b.tube(spiral(.056, .4655, .0390, xf, .00135, 16.), .0026, 3, runs=RUN, wire=wi)
    for k in range(8):
        a = ring(k * 45 + 22.5)
        P = [C + X * (xf(r) + .0045) + a * r for r in (.03, .25, .470)]
        b.tube(P, .0029, 4, runs=RUN, wire=wi, caps=(False, True))
    # ---- rear guard, open round the motor
    xr = lambda r: .2235 + .010 * (1 - np.clip(r / .462, 0, 1) ** 2)
    b.tube(spiral(.150, .4655, .0550, xr, .0021, 20., 1.), .0026, 3, runs=RUN, wire=wi)
    for k in range(6):
        a = ring(k * 60)
        b.tube([C + X * (xr(r) + .0045) + a * r for r in (.146, .470)], .0028, 4, runs=RUN, wire=wi)
    th = np.linspace(0, 2 * np.pi, 19)
    b.tube(np.stack([0 * th + xr(.146) + .002, .147 * np.cos(th), .147 * np.sin(th) + AXLE], 1), .0036, 4, caps=(False, False), closed=True, runs=RUN, wire=wi)

    b.part('badge', 'head', 'enamel', wear=.7, dens=1.6, bevel=.0015)
    b.lathe([(-.006, .050), (0, .054), (.004, .052), (.0085, .040), (.010, 0)], C + X * xf(.05), -X, Y, 16)
    # clips that pinch the guards to the lips
    for side, count, off in ((-1, 8, 22.5), (1, 6, 0)):
        for k in range(count):
            a = ring(k * 360 / count + off)
            tg = np.cross(X, a)
            c = C + X * side * .2235 + a * .470
            b.part('clip', 'head', 'zinc', wear=.6, dens=1.4, share='clip', bevel=.001)
            b.box(c + X * side * .004, (.0035, .034, .020), np.stack([X, a, tg], 1))
            b.bolt(c + X * side * .0055 - a * .008, X * side, .0055, .005)

    # ---- trunnions on the drum flanks
    for s in (-1, 1):
        b.part('trunnion', 'head', 'enamel', wear=.55, dens=1.2, bevel=.002)
        b.lathe([(.440, .068), (.4655, .068), (.4685, .065), (.4685, .027), (.503, .027)], C, Y * s, -UP, 14 if s < 0 else 10, hard=(1, 3))
        for k in range(4 if s < 0 else 0):
            a = math.radians(45 + 90 * k)
            b.bolt(C + Y * s * .4685 + .050 * (math.cos(a) * X + math.sin(a) * UP), Y * s, .0065, .0055)

    # ---- lifting handle on the crown, worn bright
    b.part('handle', 'head', 'enamel', wear=1., dens=1.6, bevel=.002)
    zt = AXLE + .458
    a0, a1, c0, c1 = (np.array(p) for p in ((-.105, 0, zt), (.105, 0, zt), (-.093, 0, 1.742), (.093, 0, 1.742)))
    b.tube(np.concatenate([[a0], arc_corner(a0, c0, c1, .030, 4), arc_corner(c0, c1, a1, .030, 4), [a1]]), .0085, 8, caps=(False, False))
    for x in (-.105, .105):
        b.part('foot', 'head', 'enamel', wear=.8, dens=1.4, bevel=.002)
        b.box((x, 0, AXLE + .4625), (.040, .062, .008))

    # ---- motor
    m0, m1 = .150, .405
    b.part('motor', 'head', 'motor', wear=.4, dens=1.25, bevel=.0025)
    b.lathe([(m0 - .026, .026), (m0 - .026, .060), (m0 - .018, .070), (m0 - .010, .092), (m0 + .012, .096), (m0 + .012, .080), (m1, .080)],
            C, X, -UP, 20, hard=(1, 5), uvbreak=(3,))
    b.part('cowl', 'head', 'motor', wear=.5, dens=1.35, bevel=.0025)
    b.lathe([(m1 - .012, .098), (m1 - .012, .104), (m1 + .062, .104), (m1 + .072, .100), (m1 + .077, .091), (m1 + .077, 0)],
            C, X, -UP, 20, hard=(1,), uvbreak=(4,))
    b.part('shaft', 'head', 'steel', wear=.2, dens=.8)
    b.lathe([(BLADE_X + .04, .017), (m0 - .02, .017)], C, X, UP, 8)
    jb = 137.
    for k in range(26):
        a = k * 360 / 26
        if abs((a - jb + 180) % 360 - 180) < 26:
            continue
        e = ring(a)
        tg = np.cross(X, e)
        b.part('fin', 'head', 'motor', wear=.7, dens=1.1, share=f'fin{int(a // 45)}', bevel=.0012)
        q = lambda x, r, w: C + X * x + e * r + tg * w
        x0, x1 = m0 + .014, m1 - .008
        S = np.array([[q(x, .078, -.0026), q(x, .1015, -.0014), q(x, .1015, .0014), q(x, .078, .0026)] for x in (x0, x1)])
        for u, v in ((0, 1), (1, 2), (2, 3)):
            bb = b.verts([S[0, u], S[0, v], S[1, v], S[1, u]])
            wv = np.linalg.norm(S[0, u] - S[0, v])
            uv = np.array([(0, 0), (0, wv), (x1 - x0, wv), (x1 - x0, 0)])
            b.tris([(bb, bb + 1, bb + 2), (bb, bb + 2, bb + 3)], uv[[0, 1, 2, 0, 2, 3]], b.island())
        bb = b.verts(S[1])
        b.tris([(bb + 3, bb + 2, bb + 1), (bb + 3, bb + 1, bb)], np.array([(0, 0), (.0235, .001), (.0235, .004), (0, .0052)])[[3, 2, 1, 3, 1, 0]], b.island())
    # spider: four flat arms from the motor flange to the drum
    for k in range(4):
        e = ring(45 + 90 * k)
        tg = np.cross(X, e)
        b.part('spider', 'head', 'enamel', wear=.45, dens=.9, share=f'spider{k // 2}', bevel=.002)
        b.box(C + X * .150 + e * .270, (.034, .376, .008), np.stack([X, e, tg], 1))
        b.bolt(C + X * .118 + e * .4605, e, .0075, .006)
    # junction box, lid, gland
    e, xj = ring(jb), .285
    tg = np.cross(X, e)
    R = np.stack([X, e, tg], 1)
    b.part('jbox', 'head', 'motor', wear=.65, dens=1.5, bevel=.003)
    b.box(C + X * xj + e * .116, (.108, .050, .084), R, ch=.004)
    b.box(C + X * xj + e * .1445, (.116, .009, .092), R, ch=.0022)
    g0 = C + X * xj + tg * .042 + e * .116
    b.part('gland', 'head', 'brass', wear=.5, dens=1.6, bevel=.0012)
    b.lathe([(0, .0150), (.012, .0150), (.012, .0125), (.024, .0125), (.031, .0085)], g0, tg, X, 6, hard=(1, 2))
    # ---- flex from the gland to the yoke; the joint is taped at the pivot so the head can tilt
    ya = -.527
    flex = catmull([g0 + tg * .020, g0 + tg * .055, (.300, -.300, 1.075), (.290, -.440, 1.020), (.200, -.545, 1.030),
                    (.095, -.560, 1.085), (.040, -.543, 1.128), (.030, -.534, 1.100)], 14)
    b.part('flex', 'head', 'rubber', wear=.2, dens=.8)
    b.tube(thin(flex, .0016, .2, 24.), .0062, 6, caps=(False, False), runs=.6)

    # ---- blades (local +x spin, leading edge upstream)
    st = np.array([.058, .090, .140, .205, .275, .345, .400, .426, .435])
    ch = np.array([.096, .116, .158, .204, .232, .232, .204, .156, .096])
    tw = np.radians([54, 50, 44.5, 38, 32.5, 28, 25, 24, 23.5])
    tk = np.array([.021, .0175, .014, .011, .009, .0072, .0058, .0048, .0036])
    cm = np.array([.02, .04, .065, .08, .085, .082, .07, .055, .04])
    cu = np.array([0, .035, .13, .32, .58, .82, 1.])
    cl = np.array([.70, .30, .05])
    half = lambda u: 2.6 * (.2969 * np.sqrt(u) - .126 * u - .3516 * u ** 2 + .2843 * u ** 3 - .06 * u ** 4) / 1.0
    for k in range(6):
        er = ring(90 + 60 * k)
        et = np.cross(X, er)
        S = []
        for r, c, a, t, m in zip(st, ch, tw, tk, cm):
            le = et * math.cos(a) + X * math.sin(a)
            ns = X * math.cos(a) - et * math.sin(a)
            arc = lambda u: 4 * m * c * u * (1 - u) * (1.12 - .24 * u)
            up = [(u, arc(u) + max(t * half(u), .0011)) for u in cu]
            dn = [(u, arc(u) - max(t * half(u), .0011)) for u in cl]
            sec = up + [(1., arc(1.) - .0011)] + dn
            S.append([C + X * BLADE_X + er * r + le * (.44 - u) * c + ns * h for u, h in sec])
        b.part('blade', 'blades', 'cast', wear=.6, dens=1.25, share=f'blade{k % 2}', bevel=.0025, dust=.5)
        b.sweep(np.array(S), caps=(False, True), vbreak=(0, 7), hard=(6, 7))
    b.part('hub', 'blades', 'cast', wear=.5, dens=1.2, bevel=.004, dust=.5)
    b.lathe([(-.062, 0), (-.060, .030), (-.050, .046), (-.036, .050), (-.036, .068), (-.030, .073), (.040, .073), (.045, .068), (.045, .017)],
            C + X * BLADE_X, X, UP, 16, hard=(3, 7), uvbreak=(4, 6))
    for k in range(6):
        b.bolt(C + X * (BLADE_X - .036) + .059 * ring(60 + 60 * k), -X, .006, .006, node='blades')

    # ---- yoke
    zb = .655
    A, B_, C_, D = (np.array(p) for p in ((0, ya, AXLE), (0, ya, zb), (0, -ya, zb), (0, -ya, AXLE)))
    path = np.concatenate([[A], arc_corner(A, B_, C_, .17, 7), arc_corner(B_, C_, D, .17, 7), [D]])
    b.part('yoke', 'stand', 'enamel', wear=.6, dens=1.15, bevel=.002)
    b.tube(path, .0240, 10, caps=(False, False), vbreak=(0,), runs=1.0)
    for s in (-1, 1):
        b.part('boss', 'stand', 'enamel', wear=.7, dens=1.2, bevel=.003)
        b.lathe([(-.0245, .020), (-.0245, .044), (-.0205, .048), (.0205, .048), (.0245, .044), (.0245, .018)], (0, s * -ya, AXLE), Y * s, -UP, 14 if s < 0 else 10, hard=(1, 4), uvbreak=(2, 3))
        b.part('knob', 'stand', 'black', wear=.9, dens=1.7, bevel=.002)
        b.lathe([(.024, .022), (.031, .022), (.031, .037), (.034, .0405), (.0615, .0405), (.0655, .036), (.0655, .0)],
                (0, s * -ya, AXLE), Y * s, -UP, 20 if s < 0 else 12, hard=(1, 2, 5), uvbreak=(3, 4))
        b.bolt((0, s * (.527 + .0655), AXLE), Y * s, .012, .007, node='stand')
    b.part('tape', 'stand', 'tape', wear=.2, dens=1.2)
    b.lathe([(-.045, .0245), (-.043, .0315), (.030, .0320), (.034, .0245)], (.006, ya - .002, 1.090), UP, X, 10)

    # ---- column
    b.part('socket', 'stand', 'enamel', wear=.5, dens=1.1, bevel=.004)
    b.lathe([(.578, .027), (.578, .035), (.582, .039), (.664, .039)], (0, 0, 0), UP, Y, 14, hard=(1,))
    for s in (-1, 1):
        b.part('gusset', 'stand', 'enamel', wear=.5, dens=1.)
        b.prism([(0, 0), (.055, .044), (0, .044)][::1], .006, (-.003, s * .038, .588), Y * s, UP) if s > 0 else \
            b.prism([(0, 0), (0, .044), (-.055, .044)][::-1], .006, (-.003, -.038, .588), Y, UP)
    b.part('post', 'stand', 'steel', wear=.3, dens=.9)
    b.lathe([(.47, .0265), (.585, .0265)], (0, 0, 0), UP, Y, 14)
    b.part('column', 'stand', 'enamel', wear=.45, dens=1.1, bevel=.003)
    b.lathe([(.28, .038), (.462, .038)], (0, 0, 0), UP, Y, 16)
    b.part('collar', 'stand', 'enamel', wear=.7, dens=1.2, bevel=.002)
    b.lathe([(.448, .038), (.448, .046), (.452, .050), (.496, .050), (.500, .046), (.500, .0265)], (0, 0, 0), UP, Y, 16, hard=(1, 4))
    ln = azimuth(-150)
    b.part('lockknob', 'stand', 'black', wear=.9, dens=1.6, bevel=.0015)
    b.lathe([(.046, .011), (.070, .011), (.070, .027), (.073, .030), (.096, .030), (.099, .027), (.099, 0)], (0, 0, .474), ln, UP, 12, hard=(1, 2, 5))

    # ---- turtle base
    b.part('shell', 'stand', 'enamel', wear=.4, dens=1.2, bevel=.008)
    b.lathe([(.140, 0), (.140, .150), (.150, .163), (.186, .163), (.222, .138), (.250, .090), (.270, .060), (.296, .050), (.320, .050), (.324, .046), (.324, .038)],
            (0, 0, 0), UP, X, 20, hard=(1, 9), uvbreak=(4, 6))
    oct_ = np.array([(1, .55), (.62, 1), (-.62, 1), (-1, .55), (-1, -.55), (-.62, -1), (.62, -1), (1, -.55)])
    for i, az in enumerate(LEG_AZ):
        d = azimuth(az)
        sd = np.cross(UP, d)
        b.part('leg', 'stand', 'enamel', wear=.55, dens=1.1, bevel=.006)
        S = []
        for r, z, w, h in ((.09, .200, .124, .096), (.165, .206, .100, .084), (.24, .213, .078, .070), (.34, .217, .066, .060), (.44, .214, .062, .054), (.520, .2065, .068, .046)):
            S.append([d * r + UP * z + sd * q[0] * w / 2 + UP * q[1] * h / 2 for q in oct_])
        b.sweep(np.array(S), caps=(False, False), vbreak=(5,))
        k = d * .520
        b.part('pad', 'stand', 'enamel', wear=.7, dens=1.15, bevel=.005)
        b.lathe([(.1835, .036), (.1835, .050), (.224, .051), (.230, .045), (.230, .020), (.242, .017), (.242, 0)], k, UP, -d, 12, hard=(1, 4, 5))
        # caster, each swivelled its own way
        f = azimuth((205, 118, 12)[i])
        q = np.cross(UP, f)
        w0 = k + f * .038 + UP * .078
        b.part('race', 'stand', 'zinc', wear=.4, dens=1., share=f'race{i % 2}')
        b.lathe([(.163, .034), (.166, .037), (.184, .037)], k, UP, f, 12)
        b.part('crown', 'stand', 'zinc', wear=.4, dens=1.1, share='crown', bevel=.002)
        b.box(k + f * .010 + UP * .1610, (.080, .070, .006), np.stack([f, q, UP], 1))
        for s in (-1, 1):
            b.part('fork', 'stand', 'zinc', wear=.5, dens=1.1, share=f'fork{s}', bevel=.0015)
            poly = [(-.028, .162), (.012, .068), (.038, .061), (.052, .070), (.049, .162)]
            b.prism(poly[::1], .004, k + q * s * .033 + q * (.004 if s < 0 else 0), f, UP)
            b.bolt(w0 + q * s * .0332, q * s, .010, .006, node='stand')
        b.part('tyre', 'stand', 'rubber', wear=.4, dens=1.15, share=f'tyre{i % 2}', bevel=.002)
        tp = [(-.0215, .052), (-.0225, .066), (-.014, .0765), (.014, .0765), (.0225, .066), (.0215, .052)]
        b.lathe(tp, w0, q, f, 20, uvbreak=(2, 3))
        b.part('rim', 'stand', 'cast', wear=.5, dens=1.1, share='rim', bevel=.002)
        for s in (-1, 1):
            b.lathe([(.020, .053), (.0145, .048), (.0145, .021), (.028, .016)], w0, q * s, f, 10)
        b.part('brake', 'stand', 'zinc', wear=.9, dens=1.2, share='brake', bevel=.0015)
        S = []
        for a, z, w in ((.030, .168, .034), (.098, .164, .034), (.124, .143, .040), (.150, .138, .050)):
            c = k + f * a + UP * z
            S.append([c + q * w / 2, c + q * w / 2 + UP * .005, c - q * w / 2 + UP * .005, c - q * w / 2])
        b.sweep(np.array(S), hard=(0, 1, 2, 3))

    # ---- hook and cable
    hy = -.285
    b.part('hook', 'stand', 'zinc', wear=.8, dens=1.)
    b.tube(catmull([(0, hy + .01, .636), (0, hy + .008, .605), (0, hy - .012, .586), (0, hy - .060, .586), (0, hy - .078, .604)], 2), .0055, 5)
    run = [(.0305, ya, 1.090), (.0305, ya, .96), (.0305, ya, .84), (.0305, -.472, .708), (.0305, -.380, .660), (.029, -.310, .652)]
    coil, turns, ns = [], 3, 40
    rr = np.random.default_rng(11)
    wob = rr.uniform(-1, 1, (turns + 1, 4))
    for i in range(int((turns - .80) * ns)):
        a = i / ns
        k, f = int(a), a % 1
        w = wob[k] * (1 - f) + wob[k + 1] * f
        ph = 2 * np.pi * (a + .06)
        up = .5 + .5 * math.cos(ph)
        rx, rz = .124 + .013 * w[0], .163 + .013 * w[1]
        x = rx * math.sin(ph) * (1 - .22 * up) + .010 * w[2] * (1 - up)
        z = .5975 - rz * (1 - math.cos(ph)) + (.0135 * (k % 2) * up ** 6)
        y = hy - .010 - .0135 * a + (1 - up) * (.012 * w[3] + .010)
        coil.append((x, y, z))
    tail = [(.130, -.325, .300), (.137, -.332, .160), (.160, -.340, .045), (.235, -.335, .0085), (.370, -.290, .0065), (.540, -.205, .0065), (.690, -.150, .004), (.790, -.130, -.016)]
    cable = np.concatenate([catmull(run + [coil[0]], 10)[:-1], coil, catmull([coil[-1]] + tail, 10)[1:]])
    cable = catmull(cable[::2], 4)
    b.part('cable', 'stand', 'rubber', wear=.2, dens=.8)
    b.tube(thin(cable, .0014, .2, 20.), .0062, 5, caps=(False, False), runs=.6)

    # ---- sandbag
    top, bot = sandbag()
    d = azimuth(BAG_AZ)
    sd = np.cross(UP, d)
    F = np.stack([d, sd, UP], 1)
    w = lambda P: P @ F.T + d * BAG_R
    top, bot = w(top), w(bot)
    ti = np.array([0, 3, 7, 12, 18, 24, 30, 36, 42, 46, 50, 54, 60, 66, 72, 78, 84, 89, 93, 96])
    si = np.array([0, 4, 11, 20, 29, 36, 40])
    b.part('bag', 'stand', 'canvas', wear=.4, dens=1.9, bevel=.0)
    ids = {}
    # both panels share the border, so a corner quad must split through its corner or the two panels coincide
    poles = [(i, j) for i in (0, *np.searchsorted(ti, NECK), len(ti) - 1) for j in (0, len(si) - 1)]
    for g, flip in ((top, False), (bot, True)):
        L = g[np.ix_(ti, si)]
        idx = np.zeros(L.shape[:2], int)
        for i in range(len(ti)):
            for j in range(len(si)):
                key = tuple(L[i, j].round(7))
                if key not in ids:
                    ids[key] = b.verts(L[i, j])
                idx[i, j] = ids[key]
        uv = np.stack(np.meshgrid(ti / NT * HT, si / NS * HS, indexing='ij'), -1)
        allP = np.concatenate(b.V)
        if flip:
            h = [k for k in range(len(ti) - 1) if not NECK[0] <= ti[k] < NECK[1]]
            under = [b.island(.45), b.island(.45)]
            for k in h:
                isl = under[int(ti[k] >= NECK[1])]
                b.grid(idx[k:k + 2], uv[k:k + 2], isl, allP, flip=True, poles=[(i - k, j) for i, j in poles])
        else:
            b.grid(idx, uv, b.island(), allP, poles=poles)
    # webbing handle sewn to the neck
    nz = top[(NECK[0] + NECK[1]) // 2, :, 2].max() - .003
    c = top[(NECK[0] + NECK[1]) // 2].mean(0)
    b.part('strap', 'stand', 'web', wear=.3, dens=1.2, bevel=.001)
    pts = catmull([(-.092, .001), (-.070, .002), (-.045, .022), (0, .037), (.045, .023), (.070, .002), (.092, -.002)], 2)
    S = [[np.array([c[0], c[1], nz]) + d * u + UP * (h + e) + sd * v * .017 for v, e in ((1, -.0014), (1, .0014), (-1, .0014), (-1, -.0014))] for u, h in pts]
    b.sweep(np.array(S), hard=(0, 1, 2, 3))

    g = b.finish()
    g['parts'], g['islands'] = b.parts, b.islands
    g['bag'] = (top, bot)
    return g


# ------------------------------------------------------------------ bpy helpers
def reset():
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = 'CYCLES'
    s.render.threads_mode, s.render.threads = 'FIXED', 2
    return bpy, s


def to_object(bpy, name, g, mask, uv=None, origin=(0, 0, 0)):
    T = g['T'][mask]
    used, inv = np.unique(T, return_inverse=True)
    me = bpy.data.meshes.new(name)
    me.from_pydata((g['V'][used] - origin).tolist(), [], inv.reshape(-1, 3).tolist())
    if uv is not None:
        me.uv_layers.new(name='UVMap').data.foreach_set('uv', uv[mask].reshape(-1).astype(np.float32))
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.normals_split_custom_set(g['N'][mask].reshape(-1, 3).tolist())
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.location = origin
    return o


# ------------------------------------------------------------------ UV packing
def pack(g):
    """Pack one copy of every shared island with Blender, then map the copies onto it."""
    bpy, _ = reset()
    isl, keys = g['ISL'], [i['key'] for i in g['islands']]
    first, size = {}, {}
    for i, k in enumerate(keys):
        f = isl == i
        if not f.any():
            continue
        ext = np.ptp(g['UV'][f].reshape(-1, 2), axis=0).sum()
        if ext > size.get(k, -1):
            size[k], first[k] = ext, i
    # wires share one strip that must span the longest run
    master = np.isin(isl, list(first.values()))
    wi = first['wire/0']
    ws = isl == wi
    master &= ~ws
    F = np.nonzero(master)[0]
    dens = np.array([i['dens'] for i in g['islands']])
    q = (g['UV'][F] * dens[isl[F]][:, None, None]).reshape(-1, 2)
    # split normals must not split an island, so corners join by place and UV rather than by vertex id
    keyv = np.concatenate([np.repeat(isl[F], 3)[:, None], (g['V'][g['T'][F]].reshape(-1, 3) * 1e6).round().astype(int), (q * 1e5).round().astype(int)], 1)
    _, inv = np.unique(keyv, axis=0, return_inverse=True)
    nv = inv.max() + 1
    pos = np.zeros((nv + 4, 3))
    pos[inv, :2] = q
    span = g['UV'][ws].reshape(-1, 2).max(0) * dens[wi]
    rect = np.array([(0, 0), (span[0], 0), (span[0], span[1]), (0, span[1])])
    pos[nv:, :2] = rect
    pos[:, 2] = np.arange(nv + 4) * 1e-3
    faces = inv.reshape(-1, 3).tolist() + [[nv, nv + 1, nv + 2], [nv, nv + 2, nv + 3]]
    me = bpy.data.meshes.new('uv')
    me.from_pydata(pos.tolist(), [], faces)
    allq = np.concatenate([q, rect[[0, 1, 2, 0, 2, 3]]])
    me.uv_layers.new(name='UVMap').data.foreach_set('uv', allq.reshape(-1).astype(np.float32))
    o = bpy.data.objects.new('uv', me)
    bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.pack_islands(rotate=True, rotate_method='AXIS_ALIGNED', scale=True, margin_method='ADD', margin=3.0 / SIZE, shape_method='CONCAVE')
    bpy.ops.object.mode_set(mode='OBJECT')
    r = np.zeros(len(me.loops) * 2, np.float32)
    o.data.uv_layers[0].data.foreach_get('uv', r)
    r = r.reshape(-1, 3, 2).astype(float)
    uv = np.zeros_like(g['UV'])
    fit = {}

    def affine(src, dst):
        A = np.c_[src, np.ones(len(src))]
        return np.linalg.lstsq(A, dst, rcond=None)[0]
    for k, i in first.items():
        if i == wi:
            fit[k] = affine(rect[[0, 1, 2, 0, 2, 3]] / dens[wi], r[-2:].reshape(-1, 2))
        else:
            f = isl[F] == i
            fit[k] = affine(g['UV'][F][f].reshape(-1, 2), r[:-2][f].reshape(-1, 2))
    for i, k in enumerate(keys):
        f = isl == i
        if f.any():
            uv[f] = (np.c_[g['UV'][f].reshape(-1, 2), np.ones(f.sum() * 3)] @ fit[k]).reshape(-1, 3, 2)
    wire_m = np.zeros(len(isl), bool)
    wire_m[np.nonzero(ws)[0]] = True
    g['PUV'], g['MASTER'], g['WIRE'] = uv, master, wire_m
    g['WIRE_RECT'] = r[-2:]
    g['WIRE_SPAN'] = span / dens[wi]
    a = np.abs(np.cross(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]))[master].sum() / 2
    print(f'uv fill {a:.2f}  range {uv.min():.3f} {uv.max():.3f}')
    return g


def stage_geo():
    g = build()
    c = np.bincount(g['PART'], minlength=len(g['parts']))
    by = {}
    for p, n in zip(g['parts'], c):
        by[p['name']] = by.get(p['name'], 0) + int(n)
    print('tris', len(g['T']), dict(sorted(by.items(), key=lambda x: -x[1])))
    print('bounds', g['V'].min(0).round(3), g['V'].max(0).round(3))
    pack(g)
    np.save(WORK / 'geo.npy', g, allow_pickle=True)


def load_geo():
    return np.load(WORK / 'geo.npy', allow_pickle=True).item()


# ------------------------------------------------------------------ Cycles bakes
BAKES = {
    # name: (size divisor, samples). emission is long AO / inward AO (edges) / short AO, and the bevelled normal
    'occ': (2, 10),
    'nrm': (1, 6),
}


def stage_bake():
    g = load_geo()
    bpy, s = reset()
    s.render.use_persistent_data = False
    uv = g['PUV'].copy()
    uv[~g['MASTER']] += 3.          # copies keep casting occlusion but are rasterised off the sheet
    node = np.array([p['node'] for p in g['parts']])[g['PART']]
    bev = np.array([p['bevel'] for p in g['parts']])[g['PART']]
    obs = {}
    for n in ('stand', 'head', 'blades'):
        m = node == n
        o = obs[n] = to_object(bpy, n, g, m, uv)
        o.data.attributes.new('bev', 'FLOAT', 'FACE').data.foreach_set('value', bev[m].astype(np.float32))
    ground = bpy.data.meshes.new('ground')
    ground.from_pydata([(-3, -3, 0), (3, -3, 0), (3, 3, 0), (-3, 3, 0)], [], [(0, 1, 2, 3)])
    bpy.context.collection.objects.link(bpy.data.objects.new('ground', ground))
    mats = {}
    for name, (div, spp) in BAKES.items():
        img = bpy.data.images.new(name, SIZE // div, SIZE // div, float_buffer=True, alpha=False)
        img.colorspace_settings.name = 'Non-Color'
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        N, L = nt.nodes.new, nt.links.new
        out, em, tex = N('ShaderNodeOutputMaterial'), N('ShaderNodeEmission'), N('ShaderNodeTexImage')
        L(em.outputs[0], out.inputs[0])
        tex.image = img
        nt.nodes.active = tex
        if name == 'occ':
            mix = N('ShaderNodeCombineColor')
            for ch, dist, inside in ((0, .5, False), (1, .007, True), (2, .045, False)):
                ao = N('ShaderNodeAmbientOcclusion')
                ao.samples, ao.inside, ao.only_local = 12, inside, inside
                ao.inputs['Distance'].default_value = dist
                L(ao.outputs['AO'], mix.inputs[ch])
            L(mix.outputs[0], em.inputs[0])
        else:
            at, bv, mad = N('ShaderNodeAttribute'), N('ShaderNodeBevel'), N('ShaderNodeVectorMath')
            at.attribute_name = 'bev'
            bv.samples = 10
            L(at.outputs['Fac'], bv.inputs['Radius'])
            mad.operation = 'MULTIPLY_ADD'
            mad.inputs[1].default_value = mad.inputs[2].default_value = (.5, .5, .5)
            L(bv.outputs[0], mad.inputs[0])
            L(mad.outputs[0], em.inputs[0])
        s.cycles.samples = spp
        s.cycles.use_denoising = False
        s.cycles.use_adaptive_sampling = False
        for k, (n, o) in enumerate(obs.items()):
            o.data.materials.clear()
            o.data.materials.append(m)
            # the blades turn, so they may not leave a shadow on the head
            obs['blades'].hide_render = n == 'head'
            for q in obs.values():
                q.select_set(q is o)
            bpy.context.view_layer.objects.active = o
            # a margin would spill over islands already baked for the previous object
            bpy.ops.object.bake(type='EMIT', use_clear=k == 0, margin=0)
        obs['blades'].hide_render = False
        px = np.zeros(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(px)
        np.save(WORK / f'bake_{name}.npy', px.reshape(img.size[1], img.size[0], 4)[..., :3])
        print('baked', name, flush=True)


# ------------------------------------------------------------------ texture-space raster and noise
@njit(cache=True)
def _raster(uv, face, bar, size, rim=.6):
    for f in range(len(uv)):
        a, b, c = uv[f, 0] * size - .5, uv[f, 1] * size - .5, uv[f, 2] * size - .5
        d = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(d) < 1e-12:
            continue
        x0, x1 = int(np.floor(min(a[0], b[0], c[0]))), int(np.ceil(max(a[0], b[0], c[0])))
        y0, y1 = int(np.floor(min(a[1], b[1], c[1]))), int(np.ceil(max(a[1], b[1], c[1])))
        for y in range(max(y0, 0), min(y1, size - 1) + 1):
            for x in range(max(x0, 0), min(x1, size - 1) + 1):
                v = ((x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])) / d
                w = ((b[0] - a[0]) * (y - a[1]) - (x - a[0]) * (b[1] - a[1])) / d
                m = min(v, w, 1 - v - w)
                # a half-texel rim is kept where no triangle covers the centre
                if m > -1e-6 or (face[y, x] < 0 and m > -rim / np.sqrt(abs(d))):
                    face[y, x] = f
                    bar[y, x, 0], bar[y, x, 1] = v, w


@njit(cache=True, inline='always')
def _h(i, j, k, s):
    n = (i * 374761393 + j * 668265263 + k * 2147483647 + s * 1274126177) & 0xffffffff
    n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff
    n = ((n ^ (n >> 16)) * 2654435761) & 0xffffffff
    return n ^ (n >> 15)


@njit(cache=True, inline='always')
def _fade(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


@njit(cache=True, parallel=True, fastmath=True)
def vnoise(P, f, seed, octaves):
    """Gradient-noise fbm, about -1..1."""
    out = np.zeros(len(P), np.float32)
    for q in prange(len(P)):
        amp, fr, tot, acc = 1., f, 0., 0.
        for o in range(octaves):
            x, y, z = P[q, 0] * fr + 17.3 * o, P[q, 1] * fr + 5.1 * o, P[q, 2] * fr + 9.7 * o
            i, j, k = int(np.floor(x)), int(np.floor(y)), int(np.floor(z))
            fx, fy, fz = x - i, y - j, z - k
            u, v, w = _fade(fx), _fade(fy), _fade(fz)
            s = 0.
            for a in range(2):
                for b in range(2):
                    for c in range(2):
                        h = _h(i + a, j + b, k + c, seed + o)
                        g = ((h & 1023) / 511.5 - 1) * (fx - a) + (((h >> 10) & 1023) / 511.5 - 1) * (fy - b) + (((h >> 20) & 1023) / 511.5 - 1) * (fz - c)
                        s += g * (u if a else 1 - u) * (v if b else 1 - v) * (w if c else 1 - w)
            acc += amp * s
            tot += amp
            amp *= .52
            fr *= 2.03
        out[q] = acc / tot * 1.7
    return out


@njit(cache=True, parallel=True, fastmath=True)
def cells(P, f, seed):
    """Worley F1, F2 and a per-cell random value."""
    out = np.zeros((len(P), 3), np.float32)
    for q in prange(len(P)):
        x, y, z = P[q, 0] * f, P[q, 1] * f, P[q, 2] * f
        i, j, k = int(np.floor(x)), int(np.floor(y)), int(np.floor(z))
        d1, d2, r = 9., 9., 0.
        for a in range(-1, 2):
            for b in range(-1, 2):
                for c in range(-1, 2):
                    h = _h(i + a, j + b, k + c, seed)
                    dx, dy, dz = i + a + (h & 1023) / 1023 - x, j + b + ((h >> 10) & 1023) / 1023 - y, k + c + ((h >> 20) & 1023) / 1023 - z
                    d = dx * dx + dy * dy + dz * dz
                    if d < d1:
                        d2, d1, r = d1, d, (h >> 7 & 255) / 255
                    elif d < d2:
                        d2 = d
        out[q, 0], out[q, 1], out[q, 2] = np.sqrt(d1), np.sqrt(d2), r
    return out


@njit(cache=True, parallel=True, fastmath=True)
def strokes(q, S, W):
    """Coverage of thin scratches: q (n,2), S segments (m,4), W half-widths."""
    out = np.zeros(len(q), np.float32)
    for i in prange(len(q)):
        best = 0.
        for k in range(len(S)):
            ax, ay, bx, by = S[k]
            dx, dy = bx - ax, by - ay
            t = ((q[i, 0] - ax) * dx + (q[i, 1] - ay) * dy) / (dx * dx + dy * dy)
            t = min(max(t, 0.), 1.)
            d = np.hypot(q[i, 0] - ax - t * dx, q[i, 1] - ay - t * dy)
            best = max(best, (1 - d / (W[k] * (1 - .6 * abs(2 * t - 1)))))
        out[i] = best
    return out


def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def bilinear(img, u, v):
    h, w = img.shape[:2]
    x, y = np.clip(u * w - .5, 0, w - 1.001), np.clip(v * h - .5, 0, h - 1.001)
    i, j = x.astype(int), y.astype(int)
    fx, fy = x - i, y - j
    if img.ndim == 3:
        fx, fy = fx[:, None], fy[:, None]
    return (img[j, i] * (1 - fx) + img[j, i + 1] * fx) * (1 - fy) + (img[j + 1, i] * (1 - fx) + img[j + 1, i + 1] * fx) * fy


# ------------------------------------------------------------------ stencil lettering, drawn here
def stencil(lines, px=.00025, cap=.058, gap=.022, sp=.0078):
    """Cut-card capitals with bridges. Returns coverage (row 0 at the bottom), metres per pixel."""
    from PIL import Image, ImageDraw, ImageFilter
    H, t, c = 232, 44, 30
    W = {'A': 132, '4': 132, '1': 66, 'W': 206, 'I': 44, 'N': 150, 'D': 128, '0': 128, '2': 126, '/': 104, ' ': 52}

    def oct_(d, x0, y0, x1, y1, c, corners, fill):
        tl, tr, br, bl = (c if k in corners else 0 for k in ('tl', 'tr', 'br', 'bl'))
        d.polygon([(x0 + tl, y0), (x1 - tr, y0), (x1, y0 + tr), (x1, y1 - br), (x1 - br, y1), (x0 + bl, y1), (x0, y1 - bl), (x0, y0 + tl)], fill=fill)

    def glyph(ch):
        w = W[ch]
        im = Image.new('L', (w, H), 0)
        d = ImageDraw.Draw(im)
        R = lambda *b, f=255: d.rectangle([b[0], b[1], b[2] - 1, b[3] - 1], fill=f)
        br = 13
        if ch in 'D0':
            k = ('tr', 'br') if ch == 'D' else ('tl', 'tr', 'br', 'bl')
            oct_(d, 0, 0, w - 1, H - 1, c + 8, k, 255)
            oct_(d, t, t - 4, w - 1 - t, H - 1 - t + 4, 16, k, 0)
            if ch == '0':
                R(w // 2 - br // 2, 0, w // 2 + br // 2 + 1, H, f=0)
            else:
                R(t + 2, 0, t + 2 + br, H, f=0)
        elif ch == 'A':
            oct_(d, 0, 0, w - 1, H - 1, c + 8, ('tl', 'tr'), 255)
            R(t, t - 4, w - t, 118, f=0)
            R(t, 156, w - t, H, f=0)
            R(w // 2 - br // 2, 0, w // 2 + br // 2 + 1, t, f=0)
            R(t, 118, t + br, 156, f=0)
        elif ch == '4':
            d.polygon([(66, 0), (w - 1, 0), (w - 1, H - 1), (w - 1 - t, H - 1), (w - 1 - t, 186), (0, 186), (0, 128)], fill=255)
            d.polygon([(w - 1 - t, 52), (w - 1 - t, 148), (40, 148)], fill=0)
            R(w - 1 - t - br, 148, w - 1 - t, 187, f=0)
        elif ch == '1':
            d.polygon([(16, 0), (w - 1, 0), (w - 1, H - 1), (16, H - 1), (16, 56), (0, 56), (0, 22)], fill=255)
        elif ch == 'I':
            R(0, 0, w, H)
        elif ch == 'N':
            R(0, 0, t - 2, H)
            R(w - t + 2, 0, w, H)
            d.polygon([(0, 0), (t + 4, 0), (w - 1, H - 1), (w - t - 4, H - 1)], fill=255)
        elif ch == 'W':
            m, q = w / 2, 40
            for x0, x1, y0 in ((0, 44, 0), (m - q / 2, 44, 58), (m - q / 2, w - q - 44, 58), (w - q, w - q - 44, 0)):
                d.polygon([(x0, y0), (x0 + q, y0), (x1 + q, H - 1), (x1, H - 1)], fill=255)
        elif ch == '2':
            oct_(d, 0, 0, w - 1, 150, c + 4, ('tl', 'tr'), 255)
            R(t, t, w - t, 151, f=0)
            R(0, 74, t, 151, f=0)
            d.polygon([(w - t, 96), (w - 1, 96), (w - 1, 118), (t + 6, H - t), (t + 6, H - 1), (0, H - 1), (0, H - t - 12)], fill=255)
            R(0, H - t, w, H)
        elif ch == '/':
            d.polygon([(w - 40, 0), (w - 1, 0), (39, H - 1), (0, H - 1)], fill=255)
        return im
    k = cap / H
    g = int(sp / k)
    rows = []
    for ln in lines:
        w = sum(W[c_] for c_ in ln) + g * (len(ln) - 1)
        im = Image.new('L', (w, H), 0)
        x = 0
        for c_ in ln:
            im.paste(glyph(c_), (x, 0))
            x += W[c_] + g
        rows.append(im)
    gp, pad = int(gap / k), 40
    sheet = Image.new('L', (max(r.width for r in rows) + 2 * pad, len(rows) * H + (len(rows) - 1) * gp + 2 * pad), 0)
    for i, r in enumerate(rows):
        sheet.paste(r, (pad, pad + i * (H + gp)))
    sheet = sheet.filter(ImageFilter.GaussianBlur(2.2))
    return np.asarray(sheet, np.float32)[::-1] / 255, k, pad


# ------------------------------------------------------------------ painting
def stage_paint():
    from PIL import Image
    g = load_geo()
    size = SIZE
    F = np.nonzero(g['MASTER'] | g['WIRE'])[0]
    face = np.full((size, size), -1, np.int32)
    bar = np.zeros((size, size, 2), np.float32)
    _raster(g['PUV'][F], face, bar, size)
    ok = face >= 0
    fi = F[face[ok]]
    w = np.c_[1 - bar[ok].sum(1), bar[ok]][:, :, None]
    T = g['T'][fi]
    P = (g['V'][T] * w).sum(1)
    N = unit((g['N'][fi] * w).sum(1))
    Q = (g['UV'][fi] * w).sum(1)
    yy, xx = np.nonzero(ok)
    uu, vv = (xx + .5) / size, (yy + .5) / size
    part = g['PART'][fi]
    pr = g['parts']
    name = np.array([p['name'] for p in pr])[part]
    mat = np.array([p['mat'] for p in pr])[part]
    wearp = np.array([p['wear'] for p in pr])[part]
    isl = g['ISL'][fi]
    wire = g['WIRE'][fi]
    n = len(P)
    print('texels', n, f'{n / size ** 2:.2f}')

    def baked(fn):
        z = np.load(WORK / fn)
        k = len(z)
        hit = np.full((k, k), -1, np.int32)
        _raster(g['PUV'][g['MASTER']], hit, np.zeros((k, k, 2), np.float32), k, 0.)
        near = ndimage.distance_transform_edt(hit < 0, return_distances=False, return_indices=True)
        z = z[near[0], near[1]]
        return z[ok] if k == size else bilinear(z, uu, vv)
    occ = baked('bake_occ.npy')
    nb = unit(baked('bake_nrm.npy') * 2 - 1)
    ao, edge, crev = occ[:, 0].copy(), 1 - occ[:, 1], 1 - occ[:, 2]
    soft = np.isin(mat, ('canvas',)) | wire
    nb[wire] = N[wire]
    ao[wire], edge[wire], crev[wire] = .92, .4, 0
    if (mat == 'canvas').any():
        top, bot = g['bag']
        for G, k in ((top, 0), (bot, 1)):
            nr = unit(np.cross(np.gradient(G, axis=1), np.gradient(G, axis=0)))
            if k:
                nr = -nr
            m = np.nonzero(mat == 'canvas')[0]
            m = m[(isl[m] > isl[m].min()) == bool(k)]
            nb[m] = unit(bilinear(nr.transpose(1, 0, 2), (Q[m, 0] / HT * NT + .5) / (NT + 1), (Q[m, 1] / HS * NS + .5) / (NS + 1)))
            edge[m] = 0
    # wires repeat along one strip, so their noise lives in strip space
    S = P.copy()
    S[wire] = np.c_[Q[wire], np.zeros(wire.sum())] * [1, 1.6, 1] + 7
    seed = np.array([p['seed'] for p in pr])[part]
    S = S + (seed % 7)[:, None] * .37

    n0, n1, n2, n3 = vnoise(S, 3., 1, 3), vnoise(S, 14., 2, 4), vnoise(S, 60., 3, 4), vnoise(S, 220., 4, 2)
    col, rough, metal, H = np.zeros((n, 3)), np.full(n, .5), np.zeros(n), np.zeros(n)
    dustk = np.ones(n)

    def lay(m, a, c=None, r=None, mt=None):
        """Blend a layer with coverage a over the texels in m."""
        a = np.broadcast_to(a, m.shape if m.dtype != bool else (int(m.sum()),))
        if c is not None:
            c = np.asarray(c, float)
            col[m] = col[m] * (1 - a[:, None]) + (c if c.ndim == 2 else c[None]) * a[:, None]
        if r is not None:
            rough[m] = rough[m] * (1 - a) + r * a
        if mt is not None:
            metal[m] = metal[m] * (1 - a) + mt * a
    up = np.clip(N[:, 2], 0, 1)

    # ---- hammered enamel, chipped through primer to steel
    m = np.isin(mat, ('enamel', 'motor'))
    c1 = cells(S[m] + n3[m, None] * .0006, 150., 11)
    c2 = cells(S[m], 88., 12)
    ham = np.minimum(c1[:, 0], .8) ** 2 * .9 + np.minimum(c2[:, 0], .8) ** 2 * .35
    base = np.where((mat[m] == 'motor')[:, None], [[.062, .072, .066]], [[.066, .084, .069]])
    tone = 1 + .16 * n0[m] + .10 * n1[m] + .16 * (c1[:, 2] - .5) + .22 * (ham - .3)
    col[m] = base * tone[:, None]
    fade = np.clip(up[m] * .55 + .25 * n0[m], 0, .6)
    lay(m, fade, base * 1.65 + [[.012, .010, .008]])
    rough[m] = .31 + .10 * n1[m] + .06 * n2[m] + .16 * fade + .05 * (ham - .3)
    metal[m] = .22
    h = -ham * .00062
    lipm = np.zeros(n)
    d = name == 'drum'
    rad = np.hypot(P[:, 1], P[:, 2] - AXLE)
    lipm[d] = ss(.4635, .475, rad[d]) * (np.abs(P[d, 0]) > .195)
    # sheet metal is thinner than the edge probe, so only its lips and rib crests may count as edges
    edge[d] = ss(.4655, .4685, rad[d]) * (np.abs(P[d, 0]) < .195) * .42
    expo = np.clip(edge * 1.5, 0, 1) * (.55 + .9 * wearp) + lipm * (.76 + .30 * n0)
    expo *= 1 - ss(.08, .28, crev) * ~d         # inside corners are welded, not rubbed
    grain = np.where(lipm > .01, .85 * n1 + .45 * n2 + .18 * n3, .55 * n1 + .62 * n2 + .35 * n3)
    drive = expo[m] + .42 * grain[m] - .02
    cc = cells(S[m] + n2[m, None] * .004, 26., 21)
    stray = ss(.10, .06, cc[:, 0]) * (cc[:, 2] > .62) * ss(-.2, .3, n1[m])
    hand = np.isin(name[m], ('handle',)) * (.34 + .25 * n1[m] + .42 * ss(1.695, 1.735, P[m, 2]))
    drive = np.maximum(drive + hand, stray * .9)
    prim = ss(.60, .68, drive)
    bare = ss(.70, .78, drive)
    lay(m, prim * .9, [.20, .19, .17], .62, 0.)
    steel = np.array([.40, .385, .36]) * (1 + .25 * n2[m] + .15 * n3[m])[:, None]
    lay(m, bare, steel, np.clip(.34 + .16 * n2[m] + .1 * n3[m], .2, .7), 1.)
    rust = bare * ss(.05, .5, n1[m] * .8 + n2[m] * .7 + .35 * crev[m] - .15 - .18 * (np.isin(name[m], ('handle',)))) * .85
    lay(m, rust, np.array([.115, .058, .030]) * (1 + .5 * n3[m])[:, None], .82, .1)
    h += -.00016 * prim - .00006 * bare + rust * n3[m] * .0001
    H[m] = h

    # ---- drum: weld, stencil, scratches, plate, streaks
    phi = np.arctan2(P[:, 2] - AXLE, -P[:, 1])      # elevation on the camera flank
    outer = d & ((N * np.c_[0 * rad, P[:, 1], P[:, 2] - AXLE]).sum(1) > 0) & (np.abs(P[:, 0]) < .197)
    o = np.nonzero(outer)[0]
    s_ = phi[o] * .461
    x = P[o, 0]
    wl = s_ - .461 * math.radians(47) + .0012 * np.sin(x * 40)
    bead = np.exp(-(wl / .0044) ** 2)
    rip = .5 + .5 * np.cos(2 * np.pi * (x / .0052 + (wl / .0044) ** 2 * .22))
    H[o] += bead * (.0014 + .0007 * rip) * (1 + .3 * n2[o])
    lay(o, np.exp(-(wl / .012) ** 2) * .28, [.050, .055, .048], .5)
    lay(o, ss(.52, .8, bead * (rip * .5 + .55) + .4 * n2[o]) * .85, [.46, .43, .39], .42, .9)
    txt, k, pad = stencil(['A41 /', 'WIND 02'])
    tu = (x + .1285) / k + pad
    tv = (s_ - .461 * math.radians(20.5)) / k + pad
    ink = bilinear(txt, tu / txt.shape[1], tv / txt.shape[0]) * ((tu > 1) & (tu < txt.shape[1] - 1) & (tv > 1) & (tv < txt.shape[0] - 1))
    from scipy.ndimage import gaussian_filter
    fog = gaussian_filter(txt, 16)
    fogv = bilinear(fog, tu / txt.shape[1], tv / txt.shape[0]) * ((tu > 1) & (tu < txt.shape[1] - 1) & (tv > 1) & (tv < txt.shape[0] - 1))
    r2 = np.random.default_rng(5)
    segs, wid = [], []
    for _ in range(150):
        a, l = r2.normal(0, .5) + (0 if r2.random() < .7 else 1.4), r2.gamma(2, .022)
        cx, cy = r2.uniform(-.19, .19), r2.uniform(-.7, .7)
        segs.append((cx - l * math.cos(a), cy - l * math.sin(a), cx + l * math.cos(a), cy + l * math.sin(a)))
        wid.append(r2.uniform(.0007, .0016))
    sc = np.clip(strokes(np.c_[x, s_ + n2[o] * .002], np.array(segs), np.array(wid)), 0, 1)
    worn = ss(.22, .9, n1[o] * .5 + n2[o] * .75 + n3[o] * .35)
    ina = ss(.35, .6, ink) * (1 - .6 * worn) * (1 - .55 * ss(.2, .6, sc))
    b_ = np.zeros(n)
    b_[m] = prim
    ina *= 1 - b_[o]
    lay(o, np.clip(fogv * .10 * (1 + n3[o]), 0, 1), [.55, .53, .46], .7)
    lay(o, ina * .93, np.array([.62, .59, .50]) * (1 + .10 * n2[o])[:, None], .66 + .08 * n2[o], 0.)
    H[o] += ina * .00005
    lay(o, ss(.1, .6, sc) * .55, [.22, .225, .21], .45)
    lay(o, ss(.72, .95, sc) * ss(-.1, .4, n1[o]), [.45, .43, .40], .4, .9)
    H[o] -= ss(.1, .7, sc) * .00008
    # rating plate, two rivets
    px, ps = (x - .088) / .040, (s_ + .185) / .026
    bx = np.maximum(np.abs(px) - 1, 0) * .040 + np.maximum(np.abs(ps) - 1, 0) * .026
    pl = ss(.0007, .0001, bx)
    lay(o, pl, np.array([.50, .50, .48]) * (1 + .12 * n2[o])[:, None], .40 + .1 * n1[o], .95)
    fld = pl * (np.abs(px) < .92) * (np.abs(ps) < .88)
    row = np.floor((ps + .88) / .22)
    bars = (np.abs(((ps + .88) / .22) % 1 - .5) < .27) & (np.sin(px * 31 + row * 2.4) + .8 * np.sin(px * 67 + row) > -.35) & (np.abs(px) < .78) & (row > 0)
    lay(o, fld * .88, [.018, .019, .018], .5, 0.)
    lay(o, fld * bars * .9, [.46, .46, .44], .45, .8)
    H[o] += pl * .0007
    for sx in (-1, 1):
        rv = ss(.0034, .0022, np.hypot(x - .088 - sx * .035, s_ + .185))
        lay(o, rv, [.5, .5, .5], .35, 1.)
        H[o] += rv * .0008
    # rust weeping from the lips and the trunnion bolts
    str_ = np.zeros(len(o))
    for sx, s0, ln, wd in ((-.05, -.05, .10, .004), (.036, -.036, .13, .005), (-.036, -.036, .08, .004), (.168, .16, .12, .005), (-.171, -.05, .16, .006), (.172, -.21, .1, .004), (-.168, .33, .09, .004)):
        dn = s0 - s_
        str_ = np.maximum(str_, np.exp(-((x - sx + .002 * np.sin(dn * 60)) / (wd * (1 + dn * 6))) ** 2) * ss(0, .004, dn) * np.exp(-np.clip(dn, 0, 9) / ln * 1.6))
    lay(o, str_ * .5 * (1 + n2[o]).clip(0, 1.5), [.13, .070, .036], .6)

    # ---- fan cowl inlet
    m = (name == 'cowl') & (N[:, 0] > .9)
    r_ = rad[m]
    an = np.arctan2(P[m, 2] - AXLE, P[m, 1])
    ringm = ss(.0030, .0022, np.abs((r_ - .026) % .0115 - .00575)) * (r_ > .026) * (r_ < .083)
    ringm *= ss(.0024, .0034, np.abs(((an / (np.pi / 3)) % 1 - .5) * np.pi / 3 * r_))
    lay(m, ringm, [.006, .006, .006], .9, 0.)
    ao[m] *= 1 - .75 * ringm
    H[m] -= ringm * .0012

    # ---- cast aluminium
    for i in np.unique(isl[name == 'blade']):
        j = isl == i
        v = Q[j, 1]
        edge[j] = ss(.014, .002, np.minimum(v, v.max() - v)) + ss(.415, .433, rad[j]) * .6 if v.max() > .02 else .8
    m = mat == 'cast'
    lay(m, 1., np.array([.52, .52, .505]) * (1 + .10 * n1[m] + .12 * n2[m] + .10 * n3[m])[:, None], np.clip(.46 + .12 * n1[m] + .08 * n2[m] + .06 * n3[m], .26, .8), 1.)
    pit = cells(S[m], 330., 31)
    H[m] += (n3[m] * .00020 + n2[m] * .00025 + ss(.35, .1, pit[:, 0]) * -.00022) * (1 - np.clip(edge[m], 0, 1) * .7)
    rb = rad[m]
    bl = name[m] == 'blade'
    streak = vnoise(np.c_[rb * 4, np.arctan2(P[m, 2] - AXLE, P[m, 1]) * 11, P[m, 0] * 6], 1., 41, 3)
    film = np.clip(.34 + .07 * streak + .42 * n1[m] + .15 * n0[m] - 1.2 * np.clip(rb - .30, 0, 1) + .5 * crev[m], 0, .85) * np.where(bl, 1., .75)
    lay(m, film * .62, [.105, .102, .094], .60, .5)
    lay(m, ss(.35, .8, edge[m] + .3 * n2[m]) * .8, [.62, .62, .61], .30, 1.)

    # ---- plated steel and wire
    m = np.isin(mat, ('zinc', 'wire'))
    lay(m, 1., np.array([.47, .475, .47]) * (1 + .16 * n1[m] + .14 * n2[m])[:, None], np.clip(.40 + .14 * n1[m] + .08 * n2[m], .2, .8), 1.)
    lay(m, ss(.05, .55, n1[m] + .4 * n2[m]) * .6, [.36, .36, .35], .66, .45)
    ru = ss(.22, .58, .75 * n2[m] + .5 * n1[m] + .3 * n3[m] + .35 * crev[m])
    lay(m, ru * .85, np.array([.155, .072, .034]) * (1 + .5 * n3[m])[:, None], .8, .12)
    H[m] += ru * n3[m] * .00012

    # ---- post
    m = mat == 'steel'
    sc = vnoise(np.c_[P[m, 2] * 900, P[m, 0] * 6, P[m, 1] * 6], 1., 51, 2)
    lay(m, 1., [.60, .60, .59], np.clip(.20 + .10 * np.abs(sc) + .10 * n1[m], .12, .6), 1.)
    lay(m, ss(.0, .7, n1[m] + (.505 - P[m, 2]) * 14) * .5, [.10, .085, .06], .5, .3)

    # ---- blackened steel knobs, diamond knurl
    m = mat == 'black'
    lay(m, 1., np.array([.030, .030, .031]) * (1 + .3 * n1[m])[:, None], .46 + .1 * n1[m], .55)
    kn = np.zeros(n)
    q = Q[m] / .0036
    kn[m] = np.abs(((q[:, 0] + q[:, 1]) % 1) - .5) + np.abs(((q[:, 0] - q[:, 1]) % 1) - .5)
    f0 = np.nonzero(m)[0]
    rim = np.zeros(n, bool)
    for nm, axis_o, ax, rr, lo, hi in (('knob', (0, 0, AXLE), Y, .0390, .034 + .527, .0615 + .527), ('lockknob', (0, 0, .474), azimuth(-150), .0288, .073, .096)):
        j = f0[name[f0] == nm]
        v = P[j] - axis_o
        al = np.abs(v @ ax)
        rim[j[(np.linalg.norm(v - (v @ ax)[:, None] * ax, axis=1) > rr) & (al > lo + .001) & (al < hi - .001)]] = True
    H[rim] += kn[rim] * .0007
    wr = np.zeros(n)
    wr[m] = ss(.45, .85, np.clip(edge[m] * 1.4, 0, 1) * .8 + .4 * n1[m] + .3 * n2[m] + rim[m] * (kn[m] - .45) * .9)
    lay(m, wr[m] * .9, [.50, .49, .47], .34, 1.)

    # ---- rubber
    m = mat == 'rubber'
    lay(m, 1., np.array([.024, .0235, .023]) * (1 + .25 * n1[m])[:, None], .66 + .10 * n1[m] + .05 * n2[m], 0.)
    j = np.nonzero(name == 'tyre')[0]
    H[j] += n3[j] * .00010
    for k in range(3):
        kk = azimuth(LEG_AZ[k]) * .520
        w0 = kk + azimuth((205, 118, 12)[k]) * .038 + UP * .078
        t = j[np.linalg.norm(P[j] - w0, axis=1) < .1]
        q = np.cross(UP, azimuth((205, 118, 12)[k]))
        rt = np.linalg.norm(P[t] - w0 - ((P[t] - w0) @ q)[:, None] * q, axis=1)
        tread = ss(.0755, .0768, rt)
        lay(t, np.clip(tread * (.62 + .5 * n1[t]) + .22 + .3 * n1[t], 0, .9), [.115, .095, .066], .88)
        H[t] += -.0006 * ss(.0009, .0003, np.abs(rt - .0705)) + .0004 * ss(.0009, .0003, np.abs(rt - .058))
        dustk[t] = .4

    # ---- canvas, webbing, tape, brass
    m = np.nonzero(mat == 'canvas')[0]
    a, b = Q[m, 0], Q[m, 1]
    wv = np.sin(2 * np.pi * a / .0026) * np.sin(2 * np.pi * b / .0026)
    slub = vnoise(np.c_[a * 40, b * 700, 0 * a], 1., 61, 2) + vnoise(np.c_[a * 700, b * 40, 0 * a + 3], 1., 62, 2)
    e = np.minimum(np.minimum(b, HS - b), np.minimum(a, HT - a))
    ne = np.minimum(np.abs(a - NECK[0] / NT * HT), np.abs(a - NECK[1] / NT * HT))
    along = np.where(np.minimum(b, HS - b) < np.minimum(a, HT - a), a, b)
    puck = np.sin(along * 2 * np.pi / .017 + 2.5 * n1[m]) * np.exp(-e / .011) + .8 * np.sin(b * 2 * np.pi / .019 + 2 * n1[m]) * np.exp(-ne / .010)
    H[m] = wv * .00012 + slub * .00012 + puck * .0011 + ss(.0085, .0075, e) * .0012 + n1[m] * .0012 + n2[m] * .0003
    lay(m, 1., np.array([.265, .232, .168]) * (1 + .10 * n0[m] + .13 * n1[m] + .10 * slub + .10 * wv)[:, None], .90, 0.)
    st = (ss(.0011, .0006, np.abs(e - .0095)) + ss(.0011, .0006, np.abs(ne - .003))).clip(0, 1) * ((along if True else 0) % .0056 < .0038)
    lay(m, st * .8, [.40, .37, .29], .8)
    lay(m, ss(.0022, .0010, np.abs(e - .0095)) * (1 - st) * .35, [.09, .078, .055], .95)
    low = ss(.17, .03, P[m, 2])
    lay(m, np.clip(low * .55 + .5 * n1[m] * low + .28 * n0[m], 0, .75), [.135, .112, .076], .95)
    tv_ = n1[m] * .5 + n0[m] * .5
    tide = ss(.10, .13, tv_) * np.exp(-np.clip(tv_ - .13, 0, 1) * 14) * .30
    lay(m, tide, [.10, .083, .055])
    lay(m, ss(.2, .7, crev[m]) * .5, [.10, .085, .06])
    dustk[m] = .5
    dustk[np.isin(name, ('cable', 'flex', 'strap'))] = .4
    m = mat == 'web'
    lay(m, 1., np.array([.030, .030, .030]) * (1 + .4 * n1[m])[:, None], .78, 0.)
    H[m] = np.sin(Q[m, 1] * 2 * np.pi / .0036) * .0003
    lay(m, ss(.3, .8, edge[m] + .5 * n2[m]) * .5, [.10, .095, .085], .85)
    m = mat == 'tape'
    lay(m, 1., np.array([.024, .024, .025]) * (1 + .3 * n1[m])[:, None], .56 + .12 * n1[m], 0.)
    zz = P[m, 2] + .006 * np.arctan2(P[m, 1] + .529, P[m, 0]) / np.pi
    H[m] = ((zz / .020) % 1) * .0011 + n2[m] * .0005
    m = mat == 'brass'
    lay(m, 1., np.array([.45, .36, .19]) * (1 + .2 * n1[m])[:, None], .42 + .1 * n2[m], 1.)
    lay(m, np.clip(.4 + .5 * n1[m], 0, .7), [.12, .09, .05], .6, .4)

    # ---- dust settles on top, packs into corners, is rinsed off in runs; mud below the axles
    lat = np.where(np.abs(N[:, 1]) > np.abs(N[:, 0]), P[:, 0], P[:, 1])
    run = vnoise(np.c_[lat * 75, P[:, 2] * 5, seed * 3.7], 1., 71, 3)
    dust = np.clip(ss(.35, 1., N[:, 2]) * (.50 + .55 * n1 + .25 * n2) + ss(.18, .75, crev) * (.62 + .5 * n1) + .10 + .16 * n1, 0, .88)
    side = 1 - np.abs(N[:, 2])
    dust *= 1 - .75 * side * ss(-.1, .5, run)
    dust *= dustk * (1 - .85 * np.isin(name, ('handle',))) * np.where(wire, .35, 1) * np.where(name == 'blade', .35, 1)
    dust *= 1 - .6 * ss(.4, .8, expo)
    dc = np.array([.215, .180, .125]) * (1 + .12 * n2)[:, None]
    al = np.arange(n)
    lay(al, dust * .72, dc, .90, 0.)
    H *= 1 - .45 * dust
    warp = np.stack([n2, vnoise(S, 60., 83, 3), vnoise(S, 60., 84, 3)], 1) * .009
    sp = cells(S + warp, 120., 81)
    hgt = np.clip(1 - P[:, 2] / .30, 0, 1) * ~wire
    mud = ss(.55, .25, sp[:, 0] / (.10 + .75 * sp[:, 2] * hgt + .30 * n1).clip(.02)) * ss(-.15, .35, n0 + .5 * n1) * (hgt > 0)
    mud = np.maximum(mud, ss(.55, .9, hgt + .55 * n1 + .25 * n2 - .12))
    mud *= np.where(mat == 'canvas', .55, 1)
    lay(al, mud * .85, np.array([.098, .076, .050]) * (1 + .22 * n2)[:, None], .92, 0.)
    H += mud * (.0003 + n3 * .00018)

    # ---- height to normal, then into the frame three.js derives from the UVs
    def field(a, fill=0.):
        z = np.full((size, size), fill, np.float32)
        z[ok] = a
        return z
    near = ndimage.distance_transform_edt(~ok, return_distances=False, return_indices=True)
    pad_ = lambda z: z[near[0], near[1]]
    islf = field(isl, -1)
    HH = pad_(field(H))
    ii = pad_(islf)
    du = (np.roll(HH, -1, 1) - np.roll(HH, 1, 1)) * .5 * ((np.roll(ii, -1, 1) == ii) & (np.roll(ii, 1, 1) == ii))
    dv = (np.roll(HH, -1, 0) - np.roll(HH, 1, 0)) * .5 * ((np.roll(ii, -1, 0) == ii) & (np.roll(ii, 1, 0) == ii))
    hu, hv = du[ok] * size, dv[ok] * size
    p0 = g['V'][T[:, 0]]
    e1, e2 = g['V'][T[:, 1]] - p0, g['V'][T[:, 2]] - p0
    d1, d2 = g['PUV'][fi, 1] - g['PUV'][fi, 0], g['PUV'][fi, 2] - g['PUV'][fi, 0]
    A2 = np.linalg.norm(np.cross(e1, e2), axis=1)[:, None]
    q1, q0 = np.cross(e2, N), np.cross(N, e1)
    Tn = q1 * d1[:, :1] + q0 * d2[:, :1]
    Bn = q1 * d1[:, 1:] + q0 * d2[:, 1:]
    grad = (hu[:, None] * Tn + hv[:, None] * Bn) / A2
    gl = np.linalg.norm(grad, axis=1, keepdims=True)
    grad *= np.minimum(1, 1.1 / np.maximum(gl, 1e-9))
    bad = (nb * N).sum(1) < .15
    nb[bad] = N[bad]
    want = unit(nb - grad)
    k = 1 / np.sqrt(np.maximum((Tn ** 2).sum(1), (Bn ** 2).sum(1)))[:, None]
    M = np.stack([Tn * k, Bn * k, N], -1)
    loc = np.linalg.solve(M, want[:, :, None])[:, :, 0]
    loc[:, 2] = np.maximum(loc[:, 2], .15)
    loc = unit(loc)

    srgb = lambda c: np.where(c <= .0031308, c * 12.92, 1.055 * np.clip(c, 1e-9, 1) ** (1 / 2.4) - .055)

    def save(rgb, fn, **kw):
        im = np.stack([pad_(field(np.clip(rgb[:, c], 0, 1))) for c in range(3)], -1)
        im = Image.fromarray((im[::-1] * 255 + .5).astype(np.uint8))
        im.save(WORK / fn, 'WEBP', method=6, **kw)
        print(fn, (WORK / fn).stat().st_size // 1024, 'KB')
    ao_ = np.clip(.04 + .96 * np.clip(ao, 0, 1) ** .9, 0, 1) * (1 - .35 * np.clip(crev, 0, 1))
    save(srgb(np.clip(col, .004, .9)), 'albedo.webp', quality=Q_ALBEDO)
    save(loc * .5 + .5, 'normal.webp', quality=Q_NORMAL)
    save(np.stack([ao_, np.clip(rough, .12, .97), np.clip(metal, 0, 1)], -1), 'orm.webp', quality=Q_ORM)


Q_ALBEDO, Q_NORMAL, Q_ORM = 82, 78, 70


# ------------------------------------------------------------------ export
def stage_export():
    g = load_geo()
    bpy, s = reset()
    mat = bpy.data.materials.new('windmachine')
    mat.use_nodes = True
    nt = mat.node_tree
    mat.use_backface_culling = True
    bs = nt.nodes['Principled BSDF']

    def tex(fn, data):
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(str(WORK / fn))
        if data:
            t.image.colorspace_settings.name = 'Non-Color'
        return t
    a, nm, orm = tex('albedo.webp', False), tex('normal.webp', True), tex('orm.webp', True)
    nt.links.new(a.outputs[0], bs.inputs['Base Color'])
    n2 = nt.nodes.new('ShaderNodeNormalMap')
    nt.links.new(nm.outputs[0], n2.inputs['Color'])
    nt.links.new(n2.outputs[0], bs.inputs['Normal'])
    sep = nt.nodes.new('ShaderNodeSeparateColor')
    nt.links.new(orm.outputs[0], sep.inputs[0])
    nt.links.new(sep.outputs[1], bs.inputs['Roughness'])
    nt.links.new(sep.outputs[2], bs.inputs['Metallic'])
    gt = bpy.data.node_groups.new('glTF Material Output', 'ShaderNodeTree')
    gt.interface.new_socket('Occlusion', in_out='INPUT', socket_type='NodeSocketFloat')
    gn = nt.nodes.new('ShaderNodeGroup')
    gn.node_tree = gt
    nt.links.new(sep.outputs[0], gn.inputs[0])
    node = np.array([p['node'] for p in g['parts']])[g['PART']]
    # mesh nodes sit under empties: quantisation may offset a mesh node, never a pivot
    org = {'stand': (0, 0, 0), 'head': (0, 0, AXLE), 'blades': (BLADE_X, 0, AXLE)}
    piv = {}
    for k, o in org.items():
        e = piv[k] = bpy.data.objects.new(k, None)
        bpy.context.collection.objects.link(e)
        me = to_object(bpy, k + '_mesh', g, node == k, g['PUV'], np.array(o))
        me.data.materials.append(mat)
        me.location = (0, 0, 0)
        me.parent = e
        e.location = o
    piv['blades'].parent = piv['head']
    piv['blades'].location = (BLADE_X, 0, 0)
    raw = WORK / 'raw.glb'
    bpy.ops.export_scene.gltf(filepath=str(raw), export_format='GLB', export_yup=True, export_image_format='AUTO',
                              export_tangents=False, export_animations=False, export_extras=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    cli = os.environ.get('WM_GLTF_TRANSFORM', 'gltf-transform')
    subprocess.run([cli, 'quantize', str(raw), str(OUT), '--quantize-position', '14', '--quantize-normal', '8', '--quantize-texcoord', '14'], check=True)
    print(f'{OUT} {OUT.stat().st_size / 1024:.0f} KB, {len(g["T"])} triangles')


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    stages = sys.argv[1:] or ['geo', 'bake', 'paint', 'export']
    for s in stages:
        globals()['stage_' + s]()


if __name__ == '__main__':
    main()
