"""Settled cloth to finished garment: overlays, collars, turned hems, parts."""
import numpy as np
from meshing import vertex_normals, boundary_loops
from overlay import Carrier

# part ids, shared with the browser and the stills
SHELL, TRIM, COLLAR, RIB, TAPE, LINING, HARDWARE, LABEL = range(8)


def orient(x, f, part, npan):
    """Face every panel outward. Mirrored panels arrive inside out."""
    f = f.copy()
    for p in range(npan):
        m = part[f[:, 0]] == p
        q = x[f[m]]
        n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
        c = q.mean(1)
        ax = x[part == p].mean(0)
        o = c - ax
        # a sleeve faces away from its own axis; a body panel from the spine
        if np.abs(ax[0]) < 0.13:
            o = c - np.array([0, 0, -0.01])
        o[:, 1] = 0
        if (n * o).sum() < 0:
            f[m] = f[m][:, ::-1]
    return f


def turned_edges(x, n, f, w, thick=0.0034, depth=0.026):
    """Give every open edge thickness and a facing you can see inside."""
    wf = w[f]
    m = w.max() + 1
    X = np.zeros((m, 3)); X[w] = x
    N = np.zeros((m, 3)); N[w] = n
    loops = boundary_loops(wf)
    edge = np.concatenate([np.array(l) for l in loops])
    from scipy.spatial import cKDTree
    d, _ = cKDTree(X[edge]).query(X)
    V, F, src, mp = [], [], [], {}

    def vert(key, make):
        if key not in mp:
            mp[key] = len(V)
            p, nn, s = make()
            V.append(p - nn * thick)
            src.append(s)
        return mp[key]

    def corner(i):
        return vert(i, lambda: (X[i], N[i], (i, i, 0.0)))

    def cut(i, j):
        a, b = (i, j) if i < j else (j, i)
        t = (depth - d[a]) / (d[b] - d[a])
        return vert((a, b), lambda: (X[a] * (1 - t) + X[b] * t, N[a] * (1 - t) + N[b] * t, (a, b, t)))
    for t3 in wf:
        s = d[t3] < depth
        if s.all():
            F.append([corner(i) for i in t3[::-1]])
        elif s.any():
            poly = []
            for q in range(3):
                i, j = t3[q], t3[(q + 1) % 3]
                if s[q]:
                    poly.append(corner(i))
                if s[q] != s[(q + 1) % 3]:
                    poly.append(cut(i, j))
            poly = poly[::-1]
            for q in range(1, len(poly) - 1):
                F.append([poly[0], poly[q], poly[q + 1]])
    V, F = np.array(V), np.array(F)
    # rim: join outer edge to the facing
    e = {}
    for t in wf:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            e[(a, b)] = 1
    rim = [(a, b) for (a, b) in e if (b, a) not in e]
    return V, F, src, rim


def edge_distance(g, flat, f, part, w):
    """Distance from every shell vertex to the nearest seam and the nearest
    open edge, in pattern space. It is piecewise linear, so a shader can draw a
    crisp seam from it at any distance without a texture."""
    n = len(flat)
    wf = w[f]
    cnt = {}
    for t in wf:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            cnt[(min(a, b), max(a, b))] = cnt.get((min(a, b), max(a, b)), 0) + 1
    seam, hem = np.full(n, 1.0), np.full(n, 1.0)
    for i, p in enumerate(g.panels):
        o = g.off[p.name]
        q = p.flat
        for nm, idx in p.idx.items():
            wi = w[np.array(idx) + o]
            open_ = cnt.get((min(wi[0], wi[1]), max(wi[0], wi[1])), 0) == 1
            a, b = q[idx[:-1]], q[idx[1:]]
            ab = b - a
            t = np.clip(np.einsum('nmk,mk->nm', q[:, None] - a[None], ab) / np.maximum((ab ** 2).sum(1), 1e-12), 0, 1)
            d = np.linalg.norm(q[:, None] - (a[None] + t[..., None] * ab[None]), axis=2).min(1)
            tgt = hem if open_ else seam
            tgt[o:o + len(q)] = np.minimum(tgt[o:o + len(q)], d)
    return seam, hem


def finish(g, x, flat, f, part, w, h):
    f = orient(x, f, part, len(g.panels))
    m = w.max() + 1
    X = np.zeros((m, 3)); X[w] = x
    N = vertex_normals(X, w[f])
    n = N[w]
    verts, faces, kinds, uvs = [x], [f], [], []
    seam, hem = edge_distance(g, flat, f, part, w)
    # how each vertex follows the shell: a panel and a place on it, or a source vertex
    pans, places, srcs = [part], [flat[:, :2]], [np.full(len(x), -1)]
    first = np.zeros(m, int); first[w] = np.arange(len(x))
    index = {p.name: i for i, p in enumerate(g.panels)}
    pk = np.array([p.part for p in g.panels])
    kinds.append(pk[part])
    # pattern space is the texture space: grain runs down every piece
    off = np.array([[(i * 0.37) % 1.0, (i * 0.61) % 1.0] for i in range(len(g.panels))])
    uvs.append(flat[:, :2] + off[part])
    total = len(x)
    carriers = {}
    for i, p in enumerate(g.panels):
        s = part == i
        o = g.off[p.name]
        fm = part[f[:, 0]] == i
        carriers[p.name] = Carrier(flat[s, :2], f[fm] - o, x[s], n[s])

    def put(v, fc, uv, kind, panel=None, q=None, src=None):
        nonlocal total
        pans.append(np.full(len(v), index[panel] if panel else -1))
        places.append(np.broadcast_to(q, (len(v), 2)) if panel else np.zeros((len(v), 2)))
        srcs.append(np.full(len(v), -1) if src is None else np.asarray(src))
        verts.append(v); faces.append(fc + total)
        kinds.append(np.full(len(v), kind)); uvs.append(uv)
        total += len(v)

    V, F, src, rim = turned_edges(x, n, f, w)
    uv_w = np.zeros((m, 2)); uv_w[w] = flat[:, :2]
    src = np.array(src)
    a, b, tt = src[:, 0].astype(int), src[:, 1].astype(int), src[:, 2:3]
    put(V, F, uv_w[a] * (1 - tt) + uv_w[b] * tt, TRIM, src=first[np.where(tt[:, 0] < 0.5, a, b)])
    ring_v, ring_f, ring_uv, ring_s = [], [], [], []
    k = 0
    for a, b in rim:
        ring_v += [X[a], X[b], X[b] - N[b] * 0.0034, X[a] - N[a] * 0.0034]
        ring_uv += [uv_w[a], uv_w[b], uv_w[b], uv_w[a]]
        ring_s += [first[a], first[b], first[b], first[a]]
        ring_f += [(k, k + 2, k + 1), (k, k + 3, k + 2)]
        k += 4
    put(np.array(ring_v), np.array(ring_f), np.array(ring_uv), TRIM, src=ring_s)

    if not hasattr(g, 'pin'):
        # woven label, inside the back neck
        u_, v_ = np.meshgrid(np.linspace(-1, 1, 7), np.linspace(-1, 1, 3), indexing='ij')
        q = np.stack([u_.ravel() * 0.034, 1.492 + v_.ravel() * 0.011], 1)
        p_, _ = carriers['back'](q, np.full(len(q), -0.0036))
        fc = np.array([(i * 3 + j, (i + 1) * 3 + j, (i + 1) * 3 + j + 1) for i in range(6) for j in range(2)]
                      + [(i * 3 + j, (i + 1) * 3 + j + 1, i * 3 + j + 1) for i in range(6) for j in range(2)])
        qf = p_[fc]
        if np.cross(qf[:, 1] - qf[:, 0], qf[:, 2] - qf[:, 0])[:, 2].sum() < 0:
            fc = fc[:, ::-1]
        put(p_, fc, np.stack([(1 + u_.ravel()) / 2, (1 + v_.ravel()) / 2], 1), LABEL, 'back', q)
    if hasattr(g, 'dress'):
        g.dress(carriers, X, N, w, put, h)
    return dict(x=np.concatenate(verts), f=np.concatenate(faces), kind=np.concatenate(kinds),
                uv=np.concatenate(uvs), pan=np.concatenate(pans), place=np.concatenate(places), src=np.concatenate(srcs),
                seam=np.r_[seam, np.ones(total - len(x))], hem=np.r_[hem, np.ones(total - len(x))], shell_n=len(x), shell_f=len(f), weld=w, flat=flat, part=part,
                names=np.array([p.name for p in g.panels]))
