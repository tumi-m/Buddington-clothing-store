"""Draped garment to browser asset. python export.py <drape.npz> <pattern> <out.bin>

A garment ships as a detailed mesh plus a coarse cage cut from the same flat
pattern. The browser simulates only the cage; the mesh follows it with four
weights a vertex, so every pressed detail survives the wind.
"""
import gzip, json, sys
import numpy as np
from numba import njit
from scipy.spatial import cKDTree
import scipy.sparse as sp
import tailor
from drape import weld
from overlay import Carrier
from meshing import vertex_normals

CAGE_EDGE = 0.052


@njit(cache=True, fastmath=True)
def _depth(P, F, W, H, zb):
    for t in range(F.shape[0]):
        a, b, c = F[t]
        x0, y0, x1, y1, x2, y2 = P[a, 0], P[a, 1], P[b, 0], P[b, 1], P[c, 0], P[c, 1]
        ar = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if abs(ar) < 1e-9: continue
        for y in range(max(0, int(min(y0, y1, y2))), min(H - 1, int(max(y0, y1, y2)) + 1) + 1):
            for x in range(max(0, int(min(x0, x1, x2))), min(W - 1, int(max(x0, x1, x2)) + 1) + 1):
                w1 = ((x + .5 - x0) * (y2 - y0) - (y + .5 - y0) * (x2 - x0)) / ar
                w2 = ((x1 - x0) * (y + .5 - y0) - (y1 - y0) * (x + .5 - x0)) / ar
                w0 = 1 - w1 - w2
                if w0 < -0.01 or w1 < -0.01 or w2 < -0.01: continue
                z = w0 * P[a, 2] + w1 * P[b, 2] + w2 * P[c, 2]
                if z > zb[y, x]: zb[y, x] = z


def occlusion(v, n, f, dirs=96, res=420):
    """Sky visibility for both faces of the cloth, from many depth maps."""
    i = np.arange(dirs) + 0.5
    y = 1 - 2 * i / dirs
    r = np.sqrt(1 - y * y)
    th = np.pi * (1 + 5 ** 0.5) * i
    D = np.stack([r * np.cos(th), y, r * np.sin(th)], 1)
    c = (v.min(0) + v.max(0)) / 2
    s = res * 0.96 / np.linalg.norm(v.max(0) - v.min(0))
    out = np.zeros((2, len(v)))
    tot = np.zeros((2, len(v)))
    for d in D:
        up = np.array([0, 1.0, 0]) if abs(d[1]) < 0.9 else np.array([1.0, 0, 0])
        a = np.cross(up, d); a /= np.linalg.norm(a)
        b = np.cross(d, a)
        q = v - c
        P = np.stack([q @ a * s + res / 2, q @ b * s + res / 2, q @ d], 1)
        zb = np.full((res, res), -9.0)
        _depth(P, f, res, res, zb)
        ix, iy = np.clip(P[:, 0].astype(int), 0, res - 1), np.clip(P[:, 1].astype(int), 0, res - 1)
        vis = P[:, 2] > zb[iy, ix] - 0.010
        cs = n @ d
        # light from below is weaker, as it is over ground
        sky = 0.45 + 0.55 * (0.5 + 0.5 * d[1])
        for k, sg in enumerate((1, -1)):
            wgt = np.clip(cs * sg, 0, 1) * sky
            tot[k] += wgt
            out[k] += wgt * vis
    return out / np.maximum(tot, 1e-6)


def smooth_normals(x, f, w, shell_f):
    n = vertex_normals(x, f)
    m = w.max() + 1
    X = np.zeros((m, 3)); X[w] = x[:len(w)]
    n[:len(w)] = vertex_normals(X, w[f[:shell_f]])[w]
    # where two pieces of a facing or the ends of a band meet, the light runs on
    q = cKDTree(x[len(w):]).query_pairs(1e-6, output_type='ndarray') + len(w)
    if len(q):
        q = q[(n[q[:, 0]] * n[q[:, 1]]).sum(1) > 0.8]
        one = n.copy()
        np.add.at(n, q[:, 0], one[q[:, 1]]); np.add.at(n, q[:, 1], one[q[:, 0]])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    return n


def bind(d, name):
    """Cut the cage, place it on the drape and weight every vertex to it."""
    g = getattr(tailor, name)(CAGE_EDGE)
    cx, cflat, cf, cpart, csew = g.assemble()
    cw = weld(len(cx), csew)
    m = cw.max() + 1
    n_sh = int(d['shell_n'])
    part, flat, x, f = d['part'], d['flat'][:, :2], d['x'], d['f'][:int(d['shell_f'])]
    pos = np.zeros((len(cx), 3))
    rows, cols, vals = [], [], []
    q_pan, q_at = d['pan'], d['place']
    for i, p in enumerate(g.panels):
        s = part == i
        o = np.flatnonzero(s)[0]
        fm = part[f[:, 0]] == i
        fine = Carrier(flat[s], f[fm] - o, x[:n_sh][s], x[:n_sh][s] * 0)
        co = g.off[p.name]
        t, b = fine.bary(p.flat)
        pos[co:co + len(p.flat)] = np.einsum('nk,nkc->nc', b, fine.x[fine.f[t]])
        coarse = Carrier(p.flat, p.f, pos[co:co + len(p.flat)], pos[co:co + len(p.flat)] * 0)
        v = np.flatnonzero(q_pan == i)
        t, b = coarse.bary(q_at[v])
        b = np.clip(b, 0, None); b /= b.sum(1, keepdims=True)
        for k in range(3):
            rows.append(v); cols.append(cw[p.f[t][:, k] + co]); vals.append(b[:, k])
    cnt = np.bincount(cw, minlength=m)
    C = np.stack([np.bincount(cw, pos[:, k], m) / cnt for k in range(3)], 1)
    # which panels each cage point belongs to, for garments that hold by panel
    g.on = {p.name: np.bincount(cw, cpart == i, m) > 0 for i, p in enumerate(g.panels)}
    CF = cw[cf]
    CF = CF[(CF[:, 0] != CF[:, 1]) & (CF[:, 1] != CF[:, 2]) & (CF[:, 0] != CF[:, 2])]
    N = len(x)
    W = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), (N, m))
    # spread each weight to its neighbours so the cage's facets never print through
    e = np.unique(np.sort(np.r_[CF[:, [0, 1]], CF[:, [1, 2]], CF[:, [2, 0]]], 1), axis=0)
    A = sp.csr_matrix((np.ones(len(e) * 2), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (m, m))
    deg = np.asarray(A.sum(1)).ravel()
    S = sp.diags(np.full(m, 0.62)) + sp.diags(0.38 / np.maximum(deg, 1)) @ A
    W = W @ S
    src = d['src']
    v = np.flatnonzero(src >= 0)
    lil = W.tolil()
    W = sp.vstack([W[:n_sh], sp.csr_matrix((N - n_sh, m))]).tocsr() if False else W
    pick = sp.csr_matrix((np.ones(len(v)), (v, src[v])), (N, N))
    W = W + pick @ W
    free = np.flatnonzero((q_pan < 0) & (src < 0))
    if len(free):
        dist, idx = cKDTree(x[:n_sh]).query(x[free], k=10)
        g_ = np.exp(-(dist / (dist[:, :1] + 0.016)) ** 2)
        g_ /= g_.sum(1, keepdims=True)
        near = sp.csr_matrix((g_.ravel(), (np.repeat(free, 10), idx.ravel())), (N, N))
        W = W + near @ W
    W = W.toarray()
    top = np.argpartition(-W, 4, axis=1)[:, :4]
    tw = np.take_along_axis(W, top, 1)
    # fade the smallest kept weight against the largest dropped one: no pops
    tw = np.maximum(tw - np.take_along_axis(W, np.argpartition(-W, 5, axis=1)[:, 4:5], 1) * 0.0, 0)
    tw /= tw.sum(1, keepdims=True)
    pairs = np.zeros((0, 2), int)
    if hasattr(g, 'buttons'):
        q = tailor.button(g, 1, -1, g.buttons)
        pairs = np.unique(cw[q], axis=0)
        pairs = pairs[pairs[:, 0] != pairs[:, 1]]      # already one layer
    return g, C, CF, top, tw, pairs


def pack(path, name):
    d = np.load(path)
    x, f, w = d['x'], d['f'], d['weld']
    n = smooth_normals(x, f, w, int(d['shell_f']))
    ao = occlusion(x, n, f)
    g, C, CF, top, tw, pairs = bind(d, name)
    lo, hi = x.min(0) - 1e-4, x.max(0) + 1e-4
    N = len(x)
    assert N < 65536
    pos = np.zeros((N, 4), '<u2'); pos[:, :3] = np.round((x - lo) / (hi - lo) * 65535)
    nrm = np.zeros((N, 4), 'i1'); nrm[:, :3] = np.round(n * 127)
    uv = d['uv']; uv0 = uv.min(0); uvs = (uv.max(0) - uv0).max()
    uvq = np.round((uv - uv0) / uvs * 65535).astype('<u2')
    data = np.stack([np.round(ao[0] * 255), np.round(ao[1] * 255), np.clip(d['seam'] / 0.064, 0, 1) * 255,
                     np.clip(d['hem'] / 0.064, 0, 1) * 255], 1).astype('u1')
    wq = np.round(tw * 255).astype(int)
    wq[np.arange(N), wq.argmax(1)] += 255 - wq.sum(1)
    # what holds a garment up: its neck and shoulders, or its waistband
    if hasattr(g, 'pin'):
        hold = np.clip((C[:, 1] - 1.035) / 0.03, 0, 1)
    elif hasattr(g, 'hold'):
        hold = g.hold(C)
    else:
        hold = np.clip((C[:, 1] - 1.455) / 0.05, 0, 1) * np.clip((0.150 - np.abs(C[:, 0])) / 0.05, 0, 1)
    parts = [('position', pos), ('normal', nrm), ('uv', uvq), ('bones', top.astype('<u2')), ('weights', wq.astype('u1')),
             ('data', data), ('kind', np.c_[d['kind'], 0 * d['kind'], 0 * d['kind'], 0 * d['kind']].astype('u1')),
             ('index', f.astype('<u2')), ('cage', C.astype('<f4')), ('cageTris', CF.astype('<u2')),
             ('pairs', pairs.astype('<u2')), ('hold', np.round(hold * 255).astype('u1'))]
    meta, blob = {}, b''
    for nm, a in parts:
        blob += b'\0' * (-len(blob) % 4)
        meta[nm] = [len(blob), int(a.shape[0]), int(a.shape[1]) if a.ndim > 1 else 1, a.dtype.str.strip('<|')]
        blob += a.tobytes()
    head = json.dumps(dict(v=1, lo=[round(float(q), 6) for q in lo], hi=[round(float(q), 6) for q in hi],
                           uv=[float(uv0[0]), float(uv0[1]), float(uvs)], arrays=meta), separators=(',', ':')).encode()
    head += b' ' * (-(len(head) + 8) % 4)
    raw = b'BUDD' + len(head).to_bytes(4, 'little') + head + blob
    return raw, dict(verts=N, tris=len(f), cage=len(C), cageTris=len(CF), pairs=len(pairs), raw=len(raw))


if __name__ == '__main__':
    raw, info = pack(sys.argv[1], sys.argv[2])
    z = gzip.compress(raw, 9, mtime=0)
    open(sys.argv[3], 'wb').write(z)
    print(sys.argv[2], info, 'gz', len(z))
