"""Sew and settle a garment. python drape.py <name> [edge_mm] [out.npz]"""
import sys, time
import numpy as np
import tailor
from body import arm_capsules
from solver import run, body_grid, edges_and_bends, fair, LO, H

FABRIC = {  # stretch, bend, stand-off from the body (m)
    'melton': (1.0, 0.20, 0.0075), 'mohair': (1.0, 0.13, 0.006), 'shell': (1.0, 0.085, 0.006),
    'waxed': (1.0, 0.17, 0.006), 'merino': (0.70, 0.12, 0.0075), 'fleece': (0.85, 0.14, 0.0075),
    'twill': (1.0, 0.12, 0.005),
}


def weld(n, sew):
    """Union sewn vertices. Returns the group index of every vertex."""
    p = np.arange(n)

    def find(i):
        while p[i] != i:
            p[i] = p[p[i]]
            i = p[i]
        return i
    for a, b in sew:
        p[find(a)] = find(b)
    r = np.array([find(i) for i in range(n)])
    _, g = np.unique(r, return_inverse=True)
    return g


def drape(name, h=0.014, frames=(120, 330), wind=(0, 0, 0), log=print):
    t = time.time()
    g = getattr(tailor, name)(h)
    x, flat, f, part, sew = g.assemble()
    fab = FABRIC[g.fabric]
    grid = body_grid(g.body) if hasattr(g, 'body') else body_grid()
    e, el, b, bl = edges_and_bends(f, flat)
    if hasattr(g, 'rest'):
        # ribs and elastic: the cloth remembers being shorter than it was cut
        el = el * g.rest(flat, part, e)
        bl = bl * g.rest(flat, part, b)
    # Cloth is never cut or sewn perfectly even. A percent or two of slow
    # variation in the pattern is where a garment's small folds come from.
    rng = np.random.default_rng(3)
    ph = rng.uniform(0, 6.28, (7, 3))
    fq = rng.normal(0, 26, (7, 2))
    amp = 0.0075 * getattr(g, 'uneven', 1.0)
    ease = lambda q: 1 + amp * sum(np.sin(q[:, 0] * a + q[:, 1] * c + p_[0]) for (a, c), p_ in zip(fq, ph))
    el = el * ease(flat[e].mean(1))
    bl = bl * ease(flat[b].mean(1))
    p = rng.permutation(len(e)); e, el = e[p], el[p]
    p = rng.permutation(len(b)); b, bl = b[p], bl[p]
    stiff = g.stiff(flat, part) if hasattr(g, 'stiff') else np.ones(len(x))
    bk = np.clip(fab[1] * np.minimum(stiff[b[:, 0]], stiff[b[:, 1]]), 0, 0.95)
    btn = tailor.button(g, 1, -1, g.buttons) if hasattr(g, 'buttons') else np.zeros((0, 2), np.int64)
    anc, anc_p, anc_k = g.anchors() if hasattr(g, 'anchors') else (np.zeros(0, np.int64), np.zeros((0, 3)), np.zeros((0, 3)))
    lap, lap_gap = g.laps() if hasattr(g, 'laps') else (np.zeros((0, 2), np.int64), np.zeros(0))
    # basting: loose tacks that keep the wrap even while the cloth settles
    bst = tailor.button(g, 1, -1, g.baste) if hasattr(g, 'baste') else np.zeros((0, 2), np.int64)
    btn = np.r_[btn, bst]
    base = dict(grid=grid, lo=LO, h=H, iters=getattr(g, 'iters', 18), dt=1 / 90, anc_p=anc_p, anc_k=anc_k)
    up, down = arm_capsules(tailor.RAISED), arm_capsules(getattr(g, 'arms', 0.0))
    log(name, 'verts', len(x), 'tris', len(f), 'seam pairs', len(sew), round(time.time() - t, 1), 's')
    s1 = np.r_[sew, btn]
    x = run(x, np.ones(len(x)), e=e, el=el, ek=np.full(len(e), fab[0]), b=b, bl=bl, bk=bk, sew=s1,
            sew_gap=np.r_[np.zeros(len(sew)), np.full(len(btn), 0.010)], tris=f, thick=np.full(len(x), fab[2]),
            frames=frames[0], gravity=1.2, friction=0.2, damp=0.94, sew_from=80, self_r=0.0, wind=np.zeros(3), anc=anc, arm0=up, arm1=up, lower_at=0, lower_for=1, lap=lap, lap_gap=lap_gap, **base)
    gap = np.linalg.norm(x[sew[:, 0]] - x[sew[:, 1]], axis=1).max()
    w = weld(len(x), sew)
    m = w.max() + 1
    cnt = np.bincount(w, minlength=m)
    X = np.stack([np.bincount(w, x[:, k], m) / cnt for k in range(3)], 1)
    th = np.full(m, fab[2])
    lift = g.lift(flat, part) if hasattr(g, 'lift') else np.zeros(len(x))
    np.maximum.at(th, w, fab[2] + lift)
    we, wb_ = w[e], w[b]
    k1, k2 = we[:, 0] != we[:, 1], wb_[:, 0] != wb_[:, 1]
    # seams carry two turnings, so they fold less willingly than the field
    seam_b = []
    seam_l = []
    wf = w[f]
    ed = {}
    for t3, q3 in zip(wf, flat[f][:, :, :2]):
        for i, j, k_ in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            if t3[i] > t3[j]:
                i, j = j, i
            # where the far corner sits: along the shared edge, and away from it
            d = q3[j] - q3[i]
            d = d / (np.linalg.norm(d) + 1e-12)
            r = q3[k_] - q3[i]
            ed.setdefault((t3[i], t3[j]), []).append((t3[k_], r @ d, abs(r[0] * d[1] - r[1] * d[0])))
    have = {(min(a, c), max(a, c)) for a, c in wb_}
    for v in ed.values():
        if len(v) == 2 and v[0][0] != v[1][0]:
            p_ = (min(v[0][0], v[1][0]), max(v[0][0], v[1][0]))
            if p_ not in have:
                seam_b.append(p_)
                seam_l.append(np.hypot(v[0][1] - v[1][1], v[0][2] + v[1][2]))
    seam_b = np.array(seam_b, np.int64).reshape(-1, 2)
    B = np.r_[wb_[k2], seam_b]
    BL = np.r_[bl[k2], np.array(seam_l)]
    BK = np.r_[bk[k2], np.full(len(seam_b), min(0.6, fab[1] * 1.1))]
    bw = w[btn]
    log('  sewn', round(time.time() - t, 1), 's  widest gap before weld mm', round(gap * 1000, 1))
    inv = np.ones(m)
    if hasattr(g, 'pin'):
        inv[np.unique(w[g.pin(flat)])] = 0
    X = run(X, inv, e=we[k1], el=el[k1], ek=np.full(k1.sum(), fab[0]), b=B, bl=BL, bk=BK, sew=bw,
            sew_gap=np.full(len(bw), 0.009), tris=wf, thick=th, frames=frames[1], gravity=getattr(g, 'gravity', 9.8), friction=0.4,
            damp=0.985, sew_from=1, self_r=min(0.0095, h * 0.68), wind=np.array(wind, float), anc=w[anc] if len(anc) else anc,
            arm0=up, arm1=down, lower_at=30, lower_for=130, lap=w[lap] if len(lap) else lap, lap_gap=lap_gap, **base)
    st = np.linalg.norm(X[we[k1][:, 0]] - X[we[k1][:, 1]], axis=1) / el[k1]
    if hasattr(g, 'press'):
        ok = (wf[:, 0] != wf[:, 1]) & (wf[:, 1] != wf[:, 2]) & (wf[:, 0] != wf[:, 2])
        X = fair(X, wf[ok], flat[f[ok]][:, :, :2], g.press)
    log('  settled', round(time.time() - t, 1), 's  stretch p99', round(np.percentile(st, 99), 3))
    return g, X[w], flat, f, part, w


if __name__ == '__main__':
    nm = sys.argv[1]
    h = float(sys.argv[2]) / 1000 if len(sys.argv) > 2 else 0.014
    out = sys.argv[3] if len(sys.argv) > 3 else f'/tmp/{nm}.npz'
    g, x, flat, f, part, w = drape(nm, h)
    from finish import finish
    np.savez(out, **finish(g, x, flat, f, part, w, h))
