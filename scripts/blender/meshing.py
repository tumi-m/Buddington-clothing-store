"""Turn signed distance fields into clean, even triangle meshes."""
import numpy as np
from skimage.measure import marching_cubes


def polygonise(f, lo, hi, h):
    ax = [np.arange(lo[i], hi[i], h) for i in range(3)]
    g = np.stack(np.meshgrid(*ax, indexing='ij'), -1)
    v, fc, _, _ = marching_cubes(f(g), 0, spacing=(h, h, h))
    return v + np.array(lo), fc[:, ::-1]


def isotropic(v, f, edge, iters=10):
    """Even triangles of roughly `edge` metres. Cloth folds follow edge flow, so
    a biased grid would print itself into every wrinkle."""
    import gpytoolbox as g
    v, _, _, f = g.remove_duplicate_vertices(v, faces=f, epsilon=1e-6)
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]
    return g.remesh_botsch(v, f.astype(np.int32), i=iters, h=edge, project=True)


def vertex_normals(v, f):
    n = np.zeros_like(v)
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for k in range(3):
        np.add.at(n, f[:, k], fn)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def compact(v, f):
    """Drop unreferenced vertices. Returns v, f and the old index of each vertex."""
    used = np.unique(f)
    remap = -np.ones(len(v), int)
    remap[used] = np.arange(len(used))
    return v[used], remap[f], used


def boundary_loops(f):
    """Ordered vertex loops around every hole."""
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    u, c = np.unique(e, axis=0, return_counts=True)
    nxt = {}
    for a, b in u[c == 1]:
        nxt.setdefault(a, []).append(b)
        nxt.setdefault(b, []).append(a)
    loops, seen = [], set()
    for s in list(nxt):
        if s in seen:
            continue
        loop, prev, cur = [s], None, s
        seen.add(s)
        while True:
            cand = [x for x in nxt[cur] if x != prev and x not in seen]
            if not cand:
                break
            prev, cur = cur, cand[0]
            seen.add(cur)
            loop.append(cur)
        loops.append(loop)
    return sorted(loops, key=len, reverse=True)
