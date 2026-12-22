"""A small XPBD cloth solver for draping sewn garments on the body field.

Blender's own solver manages about two frames a second on a coat; this settles
the same mesh in a few seconds, because the body is a distance field (one
lookup per vertex) and because nothing here needs to be interactive.
"""
import numpy as np
from numba import njit
from body import core_sdf

LO = np.array([-0.62, 0.00, -0.42])
HI = np.array([0.62, 1.80, 0.42])
H = 0.01


def body_grid(sdf=core_sdf):
    ax = [np.arange(LO[i], HI[i] + H, H) for i in range(3)]
    g = np.stack(np.meshgrid(*ax, indexing='ij'), -1)
    return sdf(g).astype(np.float32)


@njit(cache=True, fastmath=True)
def _sample(g, lo, h, x, y, z):
    fx, fy, fz = (x - lo[0]) / h, (y - lo[1]) / h, (z - lo[2]) / h
    i, j, k = int(fx), int(fy), int(fz)
    if i < 0 or j < 0 or k < 0 or i >= g.shape[0] - 1 or j >= g.shape[1] - 1 or k >= g.shape[2] - 1:
        return 1.0
    a, b, c = fx - i, fy - j, fz - k
    s = 0.0
    for di in (0, 1):
        for dj in (0, 1):
            for dk in (0, 1):
                w = (a if di else 1 - a) * (b if dj else 1 - b) * (c if dk else 1 - c)
                s += w * g[i + di, j + dj, k + dk]
    return s


@njit(cache=True, fastmath=True)
def run(x, inv_m, e, el, ek, b, bl, bk, sew, grid, lo, h, tris,
        frames, iters, dt, gravity, wind, thick, friction, damp, sew_from, self_r, sew_gap, anc, anc_p, anc_k, arm0, arm1, lower_at, lower_for, lap, lap_gap):
    n = x.shape[0]
    v = np.zeros_like(x)
    p = x.copy()
    ne, nb, ns = e.shape[0], b.shape[0], sew.shape[0]
    ncell = 1 << 16
    head = np.full(ncell, -1, np.int64)
    nxt = np.empty(n, np.int64)
    arms = arm0.copy()
    for fr in range(frames):
        # the arm comes down on an eased path between two poses
        u = min(1.0, max(0.0, (fr - lower_at) / max(1, lower_for)))
        u = u * u * (3 - 2 * u)
        for q in range(arms.shape[0]):
            for c in range(8):
                arms[q, c] = arm0[q, c] * (1 - u) + arm1[q, c] * u
        # aerodynamic force per triangle, so wind presses faces it can see
        f = np.zeros_like(x)
        if wind[0] != 0 or wind[1] != 0 or wind[2] != 0:
            for t in range(tris.shape[0]):
                i0, i1, i2 = tris[t]
                ax, ay, az = x[i1, 0] - x[i0, 0], x[i1, 1] - x[i0, 1], x[i1, 2] - x[i0, 2]
                bx, by, bz = x[i2, 0] - x[i0, 0], x[i2, 1] - x[i0, 1], x[i2, 2] - x[i0, 2]
                nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
                ln = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-12
                wx = wind[0] - (v[i0, 0] + v[i1, 0] + v[i2, 0]) / 3
                wy = wind[1] - (v[i0, 1] + v[i1, 1] + v[i2, 1]) / 3
                wz = wind[2] - (v[i0, 2] + v[i1, 2] + v[i2, 2]) / 3
                q = (nx * wx + ny * wy + nz * wz) / ln * 0.5 / 3
                for i in (i0, i1, i2):
                    f[i, 0] += nx * q; f[i, 1] += ny * q; f[i, 2] += nz * q
        gs = gravity * min(1.0, fr / 60.0)
        for i in range(n):
            if inv_m[i] == 0: continue
            v[i, 1] -= gs * dt
            for c in range(3):
                v[i, c] = (v[i, c] + f[i, c] * inv_m[i] * dt) * damp
                p[i, c] = x[i, c] + v[i, c] * dt
        sew_len = max(0.0, 1.0 - fr / max(1, sew_from))
        for it in range(iters):
            for s in range(ns):
                i, j = sew[s]
                dx, dy, dz = p[j, 0] - p[i, 0], p[j, 1] - p[i, 1], p[j, 2] - p[i, 2]
                d = np.sqrt(dx * dx + dy * dy + dz * dz)
                w = inv_m[i] + inv_m[j]
                if d < 1e-9 or w == 0: continue
                # close at a bounded rate so panels arrive instead of snapping
                if d <= sew_gap[s]: continue
                target = max(sew_gap[s], d - (0.004 + 0.05 * (1 - sew_len)))
                c = (d - target) / d / w * 0.9
                p[i, 0] += dx * c * inv_m[i]; p[i, 1] += dy * c * inv_m[i]; p[i, 2] += dz * c * inv_m[i]
                p[j, 0] -= dx * c * inv_m[j]; p[j, 1] -= dy * c * inv_m[j]; p[j, 2] -= dz * c * inv_m[j]
            for s in range(anc.shape[0]):
                i = anc[s]
                for c in range(3):
                    p[i, c] += (anc_p[s, c] - p[i, c]) * anc_k[s, c]
            # one front lies over the other and may never pass through it
            for s in range(lap.shape[0]):
                i, j = lap[s]
                w = inv_m[i] + inv_m[j]
                c = lap_gap[s] - (p[i, 2] - p[j, 2])
                if c > 0 and w > 0:
                    p[i, 2] += c * inv_m[i] / w; p[j, 2] -= c * inv_m[j] / w
            for s in range(ne):
                i, j = e[s]
                dx, dy, dz = p[j, 0] - p[i, 0], p[j, 1] - p[i, 1], p[j, 2] - p[i, 2]
                d = np.sqrt(dx * dx + dy * dy + dz * dz) + 1e-12
                w = inv_m[i] + inv_m[j]
                if w == 0: continue
                k = ek[s]
                if d < el[s]: k *= 0.55
                c = (d - el[s]) / d / w * k
                p[i, 0] += dx * c * inv_m[i]; p[i, 1] += dy * c * inv_m[i]; p[i, 2] += dz * c * inv_m[i]
                p[j, 0] -= dx * c * inv_m[j]; p[j, 1] -= dy * c * inv_m[j]; p[j, 2] -= dz * c * inv_m[j]
            for s in range(nb):
                i, j = b[s]
                dx, dy, dz = p[j, 0] - p[i, 0], p[j, 1] - p[i, 1], p[j, 2] - p[i, 2]
                d = np.sqrt(dx * dx + dy * dy + dz * dz) + 1e-12
                w = inv_m[i] + inv_m[j]
                if w == 0: continue
                c = (d - bl[s]) / d / w * bk[s]
                p[i, 0] += dx * c * inv_m[i]; p[i, 1] += dy * c * inv_m[i]; p[i, 2] += dz * c * inv_m[i]
                p[j, 0] -= dx * c * inv_m[j]; p[j, 1] -= dy * c * inv_m[j]; p[j, 2] -= dz * c * inv_m[j]
            if self_r > 0 and it % 4 == 0:
                head[:] = -1
                for i in range(n):
                    a, bb, c3 = int(np.floor(p[i, 0] / self_r)), int(np.floor(p[i, 1] / self_r)), int(np.floor(p[i, 2] / self_r))
                    q2 = ((a * 73856093) ^ (bb * 19349663) ^ (c3 * 83492791)) & (ncell - 1)
                    nxt[i] = head[q2]; head[q2] = i
                r2 = self_r * self_r
                for i in range(n):
                    a, bb, c3 = int(np.floor(p[i, 0] / self_r)), int(np.floor(p[i, 1] / self_r)), int(np.floor(p[i, 2] / self_r))
                    for da in (-1, 0, 1):
                        for db in (-1, 0, 1):
                            for dc in (-1, 0, 1):
                                q2 = (((a + da) * 73856093) ^ ((bb + db) * 19349663) ^ ((c3 + dc) * 83492791)) & (ncell - 1)
                                j = head[q2]
                                while j >= 0:
                                    if j > i:
                                        dx, dy, dz = p[j, 0] - p[i, 0], p[j, 1] - p[i, 1], p[j, 2] - p[i, 2]
                                        d2 = dx * dx + dy * dy + dz * dz
                                        if 1e-12 < d2 < r2:
                                            w = inv_m[i] + inv_m[j]
                                            if w > 0:
                                                d = np.sqrt(d2)
                                                c = (d - self_r) / d / w * 0.4
                                                p[i, 0] += dx * c * inv_m[i]; p[i, 1] += dy * c * inv_m[i]; p[i, 2] += dz * c * inv_m[i]
                                                p[j, 0] -= dx * c * inv_m[j]; p[j, 1] -= dy * c * inv_m[j]; p[j, 2] -= dz * c * inv_m[j]
                                    j = nxt[j]
            for i in range(n):
                if inv_m[i] == 0: continue
                d = _sample(grid, lo, h, p[i, 0], p[i, 1], p[i, 2]) - thick[i]
                if d < 0:
                    g = 0.004
                    gx = _sample(grid, lo, h, p[i, 0] + g, p[i, 1], p[i, 2]) - _sample(grid, lo, h, p[i, 0] - g, p[i, 1], p[i, 2])
                    gy = _sample(grid, lo, h, p[i, 0], p[i, 1] + g, p[i, 2]) - _sample(grid, lo, h, p[i, 0], p[i, 1] - g, p[i, 2])
                    gz = _sample(grid, lo, h, p[i, 0], p[i, 1], p[i, 2] + g) - _sample(grid, lo, h, p[i, 0], p[i, 1], p[i, 2] - g)
                    ln = np.sqrt(gx * gx + gy * gy + gz * gz) + 1e-12
                    gx /= ln; gy /= ln; gz /= ln
                    p[i, 0] -= gx * d; p[i, 1] -= gy * d; p[i, 2] -= gz * d
                    mx, my, mz = p[i, 0] - x[i, 0], p[i, 1] - x[i, 1], p[i, 2] - x[i, 2]
                    mn = mx * gx + my * gy + mz * gz
                    p[i, 0] -= (mx - mn * gx) * friction
                    p[i, 1] -= (my - mn * gy) * friction
                    p[i, 2] -= (mz - mn * gz) * friction
                # arms, mirrored: a sleeve only ever meets its own side
                sx = 1.0 if p[i, 0] >= 0 else -1.0
                px = p[i, 0] * sx
                best, bx, by, bz = 0.0, 0.0, 0.0, 0.0
                for q in range(arms.shape[0]):
                    ax, ay, az = arms[q, 3] - arms[q, 0], arms[q, 4] - arms[q, 1], arms[q, 5] - arms[q, 2]
                    qx, qy, qz = px - arms[q, 0], p[i, 1] - arms[q, 1], p[i, 2] - arms[q, 2]
                    t = (qx * ax + qy * ay + qz * az) / (ax * ax + ay * ay + az * az)
                    t = min(1.0, max(0.0, t))
                    qx -= ax * t; qy -= ay * t; qz -= az * t
                    ln = np.sqrt(qx * qx + qy * qy + qz * qz) + 1e-12
                    d = ln - (arms[q, 6] * (1 - t) + arms[q, 7] * t) - thick[i]
                    if d < best:
                        best, bx, by, bz = d, qx / ln, qy / ln, qz / ln
                if best < 0:
                    bx *= sx
                    p[i, 0] -= bx * best; p[i, 1] -= by * best; p[i, 2] -= bz * best
                    mx, my, mz = p[i, 0] - x[i, 0], p[i, 1] - x[i, 1], p[i, 2] - x[i, 2]
                    mn = mx * bx + my * by + mz * bz
                    fk = friction * 0.5
                    p[i, 0] -= (mx - mn * bx) * fk
                    p[i, 1] -= (my - mn * by) * fk
                    p[i, 2] -= (mz - mn * bz) * fk
        vm = 0.0
        for i in range(n):
            for c in range(3):
                v[i, c] = (p[i, c] - x[i, c]) / dt
                x[i, c] = p[i, c]
            s2 = v[i, 0] ** 2 + v[i, 1] ** 2 + v[i, 2] ** 2
            if s2 > 9.0:
                s2 = 3.0 / np.sqrt(s2)
                v[i, 0] *= s2; v[i, 1] *= s2; v[i, 2] *= s2
            vm = max(vm, v[i, 0] ** 2 + v[i, 1] ** 2 + v[i, 2] ** 2)
    return x


def edges_and_bends(f, flat):
    """Stretch edges, plus one bend link across every interior edge. Rest
    lengths come from the flat pattern: that is what cloth remembers."""
    e = {}
    for t in f:
        for a, b, c in ((t[0], t[1], t[2]), (t[1], t[2], t[0]), (t[2], t[0], t[1])):
            e.setdefault((min(a, b), max(a, b)), []).append(c)
    ed = np.array(list(e.keys()), np.int64)
    bd = np.array([v for v in e.values() if len(v) == 2], np.int64)
    L = lambda q: np.linalg.norm(flat[q[:, 0]] - flat[q[:, 1]], axis=1)
    return ed, L(ed), bd, L(bd)


def fair(x, f, q, steps=6, lam=0.50, mu=-0.53):
    """Press out ripples shorter than a few stitches without shrinking the cut.
    `q` is each triangle laid flat (nf, 3, 2): weighted by the pattern itself the
    pressing sees folds, not the accidents of the mesh. Cloth is moved in and out
    only: slid along itself it would drag seams and weave about. An open edge is
    smoothed along itself, so hems stay hems."""
    import scipy.sparse as sp
    n = len(x)
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    u, c = np.unique(e, axis=0, return_counts=True)
    rim = np.zeros(n, bool)
    rim[u[c == 1].ravel()] = True
    u = u[c == 1]
    A = sp.csr_matrix((np.ones(2 * len(u)), (np.r_[u[:, 0], u[:, 1]], np.r_[u[:, 1], u[:, 0]])), (n, n))
    A = sp.diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1)) @ A

    a = np.abs(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])) + 1e-12        # twice the area
    i, j, v = [], [], []
    for k in range(3):
        p, r, s = q[:, k], q[:, (k + 1) % 3], q[:, (k + 2) % 3]
        cot = np.clip(((r - p) * (s - p)).sum(1) / a, 0.02, 4) / 2
        i += [f[:, (k + 1) % 3], f[:, (k + 2) % 3]]; j += [f[:, (k + 2) % 3], f[:, (k + 1) % 3]]; v += [cot, cot]
    L = sp.csr_matrix((np.concatenate(v), (np.concatenate(i), np.concatenate(j))), (n, n))
    d = np.asarray(L.sum(1)).ravel()
    mass = np.bincount(f.ravel(), np.repeat(a / 6, 3), n)
    reach = np.median(mass / d)
    t = np.minimum(reach / mass, 1 / d)[:, None]
    L, d = L.tocsr(), d[:, None]
    for _ in range(steps):
        c = np.cross(x[f[:, 1]] - x[f[:, 0]], x[f[:, 2]] - x[f[:, 0]])
        N = np.stack([np.bincount(f.ravel(), np.repeat(c[:, k], 3), n) for k in range(3)], 1)
        N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
        for k in (lam, mu):
            g = t * (L @ x - d * x)
            x = x + k * np.where(rim[:, None], A @ x - x, N * (g * N).sum(1, keepdims=True))
    return x
