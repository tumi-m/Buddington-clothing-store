"""Drafts for each piece. Metres; pattern v is height off the floor for bodies."""
import numpy as np
from body import SHOULDER, arm_capsules, core_sdf, smin
from overlay import patch, strip
from pattern import Panel, Garment, bez, line, length, mirror_x, resample

RAISED = 36.0  # degrees the arms are lifted while a garment is sewn


# ── Placement ────────────────────────────────────────────────────────────────
def on_torso(front, side=0, lift=0.0, A=0.212, B=0.172, R=0.185, zc=-0.004):
    def place(q):
        th = q[:, 0] / R
        s = 1 if front else -1
        return np.stack([(A + lift) * np.sin(th), q[:, 1], s * (B + lift) * np.cos(th) + zc], 1)
    return place


def on_arm(side, r0, r1, drop=0.0):
    """Wrap a sleeve round the arm. u>0 is the front of the sleeve."""
    arm = arm_capsules(RAISED)
    pts = np.r_[arm[:, :3], arm[-1:, 3:6]]
    d0 = (pts[1] - pts[0]) / np.linalg.norm(pts[1] - pts[0])
    pts = np.r_[[SHOULDER + [0.028, 0.050, 0]], pts[1:], [pts[-1] + d0 * 0.2]]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]

    def place(q):
        d = np.clip(-q[:, 1] + drop, 0, s[-1])
        c = np.stack([np.interp(d, s, pts[:, k]) for k in range(3)], 1)
        k = np.clip(np.searchsorted(s, d, side='right') - 1, 0, len(pts) - 2)
        t = (pts[k + 1] - pts[k]) / np.linalg.norm(pts[k + 1] - pts[k], axis=1, keepdims=True)
        o = np.array([1.0, 0, 0]) - t * t[:, :1]
        o /= np.linalg.norm(o, axis=1, keepdims=True)
        w = np.cross(o, t)
        w *= np.sign(w[:, 2:3])
        r = np.interp(d, [0, 0.15, s[-1]], [r0, r0, r1])[:, None]
        half = np.interp(-q[:, 1], place.v, place.w)
        th = q[:, 0] / half * np.pi * 0.985
        p = c + r * (np.cos(th)[:, None] * o + np.sin(th)[:, None] * w)
        return p * np.array([side, 1, 1])
    return place


# ── Blocks ───────────────────────────────────────────────────────────────────
def sleeve(g, h, side, arm_b, arm_f, L, cuff, cap=0.150, ease=1.03, r=(0.070, 0.056), nb=None, nf=None, name='sleeve', part=0):
    """One-piece sleeve whose cap is solved to fit the armhole it is sewn into."""
    def half(w):
        return bez((0, 0), (w * 0.42, 0.004), (w * 0.50, -cap), (w, -cap))

    def fit(target):
        lo, hi = 0.05, 0.40
        for _ in range(40):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if length(half(m)) < target else (lo, m)
        return (lo + hi) / 2
    wb, wf = fit(arm_b * ease), fit(arm_f * ease)
    cb = cuff / 2
    capF, capB = half(wf), half(wb) * [-1, 1]
    under_f = bez((wf, -cap), (wf - 0.02, -cap - L * 0.35), (cb + 0.012, -L * 0.75), (cb, -L))
    under_b = bez((-wb, -cap), (-wb + 0.02, -cap - L * 0.35), (-cb - 0.012, -L * 0.75), (-cb, -L))
    pl = on_arm(side, *r)
    pl.v = [0, cap, L]
    pl.w = [max(wb, wf), max(wb, wf), cb]
    nu = int(round(length(under_f) / h)) + 1
    # counter-clockwise from the crown: back cap, back seam, cuff, front seam, front cap
    p = Panel(f'{name}{side:+d}', dict(capB=capB, underB=under_b, cuff=line((-cb, -L), (cb, -L)),
                                       underF=under_f[::-1], capF=capF[::-1]), pl, h,
              dict(capB=nb, capF=nf, underB=nu, underF=nu), part)
    g.add(p)
    g.sew(p, 'underB', p, 'underF', flip=True)
    return p


def bodice(nsp, tip, under, hem, back_neck, scoop_b=0.022, scoop_f=0.036):
    """Shared curves for the right half (x > 0)."""
    nsp, tip, under, hem = map(np.asarray, (nsp, tip, under, hem))
    arm = lambda s: bez(tip, tip - [s, 0.09], (tip[0] - s * 0.6, under[1] + 0.012), under)
    return dict(
        shoulder=bez(nsp, nsp + (tip - nsp) * 0.33 - [0, 0.002], nsp + (tip - nsp) * 0.66 - [0, 0.002], tip),
        arm_b=arm(scoop_b), arm_f=arm(scoop_f),
        side=line(under, hem),
        neck_b=bez((0, back_neck), (nsp[0] * 0.55, back_neck), (nsp[0] * 0.92, back_neck + 0.004), nsp))


def reflect(q, a, b):
    a, b = np.asarray(a), np.asarray(b)
    d = (b - a) / np.linalg.norm(b - a)
    r = q - a
    return a + 2 * (r @ d)[:, None] * d - r



def nets(k, h, *names):
    return [int(round(length(k[c]) / h)) + 1 for c in names]


def back_panel(g, k, hem_x, hem_y, n, h, lift=0.0):
    n_sh, n_ab, n_sd, n_nb = n
    return g.add(Panel('back', dict(
        neckR=k['neck_b'][::-1], neckL=mirror_x(k['neck_b'])[::-1], shL=mirror_x(k['shoulder'])[::-1],
        armL=mirror_x(k['arm_b'])[::-1], sideL=mirror_x(k['side'])[::-1], hem=line((-hem_x, hem_y), (hem_x, hem_y)),
        sideR=k['side'][::-1], armR=k['arm_b'][::-1], shR=k['shoulder'][::-1]), on_torso(False, lift=lift), h,
        dict(neckR=n_nb, neckL=n_nb, shL=n_sh, shR=n_sh, armL=n_ab, armR=n_ab, sideL=n_sd, sideR=n_sd)))


def neck_stay(g, back, nsp_x=0.080, y=(1.524, 1.538), rz=0.062, zc=-0.016, shoulder=0.030):
    """A tailor tapes the back neck so the garment hangs from it. So do we."""
    def anchors():
        o = g.off['back']
        idx, pos, k = [], [], []
        for nm, s in (('neckR', 1), ('neckL', -1)):
            for i in back.idx[nm]:
                a = min(abs(back.flat[i, 0]) / nsp_x, 1.0)
                th = a * np.pi * 0.52
                idx.append(o + i)
                pos.append([s * nsp_x * np.sin(th), y[0] + (y[1] - y[0]) * a ** 2, zc - rz * np.cos(th)])
                k.append([0.35] * 3)
        for p in g.panels:
            # A ribbed hem grips the hip and stays level.
            if hasattr(g, 'grip') and 'hem' in p.idx:
                q = p.x[p.idx['hem']]
                idx += [g.off[p.name] + i for i in p.idx['hem']]
                pos += [[a[0] * 0.92, a[1] + g.grip, a[2] * 0.92] for a in q]
                k += [[0.02, 0.25, 0.02]] * len(q)
        return np.array(idx, np.int64), np.array(pos), np.array(k)
    g.anchors = anchors


def split_fronts(g, k, opening, hem_x, hem_y, over, n, h, back, sleeve_args):
    """Two overlapping fronts, each sewn to the back and to its sleeve."""
    n_sh, n_ab, n_af, n_sd = n
    foot = opening[-1]
    fronts = {}
    for s in (1, -1):
        base = on_torso(True, lift=0.022 if s > 0 else 0.006)
        p = g.add(Panel(f'front{s:+d}', dict(
            shoulder=k['shoulder'][::-1], neck=opening, edge=line(foot, (-over, hem_y)),
            hem=line((-over, hem_y), (hem_x, hem_y)), side=k['side'][::-1], arm=k['arm_f'][::-1]),
            lambda q, s=s, base=base: base(q) * np.array([s, 1, 1]), h, dict(shoulder=n_sh, arm=n_af, side=n_sd)))
        fronts[s] = p
        S = 'R' if s > 0 else 'L'
        g.sew(p, 'shoulder', back, 'sh' + S, flip=s < 0)
        g.sew(p, 'side', back, 'side' + S, flip=s < 0)
        sl = sleeve(g, h, s, length(k['arm_b']), length(k['arm_f']), nb=n_ab, nf=n_af, **sleeve_args)
        g.sew(sl, 'capB', back, 'arm' + S, flip=s > 0)
        g.sew(sl, 'capF', p, 'arm')
    g.fronts, g.back = fronts, back
    neck_stay(g, back, abs(back.flat[back.idx['neckR'][0], 0]))
    g.lift = lambda flat, part: np.where(part == g.panels.index(fronts[1]), 0.009 * np.clip(1 - (flat[:, 0] - 0.05) / 0.06, 0, 1), 0)
    g.stiff = lambda flat, part: np.where(np.isin(part, [g.panels.index(fronts[1]), g.panels.index(fronts[-1])]) & (flat[:, 0] < 0.07), 2.6, 1.0)
    return fronts


def full_front(g, k, neck_f, hem_x, hem_y, n, h, back, sleeve_args):
    """One uncut front, for knits and hoodies."""
    n_sh, n_ab, n_af, n_sd, n_nf = n
    p = g.add(Panel('front', dict(
        neckL=mirror_x(neck_f), neckR=neck_f, shR=k['shoulder'], armR=k['arm_f'], sideR=k['side'],
        hem=line((hem_x, hem_y), (-hem_x, hem_y)), sideL=mirror_x(k['side']), armL=mirror_x(k['arm_f']),
        shL=mirror_x(k['shoulder'])), on_torso(True, lift=0.006), h,
        dict(neckL=n_nf, neckR=n_nf, shR=n_sh, shL=n_sh, armR=n_af, armL=n_af, sideR=n_sd, sideL=n_sd)))
    for s in (1, -1):
        S = 'R' if s > 0 else 'L'
        g.sew(p, 'sh' + S, back, 'sh' + S, flip=True)
        g.sew(p, 'side' + S, back, 'side' + S, flip=True)
        sl = sleeve(g, h, s, length(k['arm_b']), length(k['arm_f']), nb=n_ab, nf=n_af, **sleeve_args)
        g.sew(sl, 'capB', back, 'arm' + S, flip=s > 0)
        g.sew(sl, 'capF', p, 'arm' + S, flip=s > 0)
    g.front, g.back = p, back
    neck_stay(g, back, abs(back.flat[back.idx['neckR'][0], 0]))
    return p


def button(g, f_over, f_under, q):
    """Pairs of vertices that hold two overlapping fronts together."""
    a, b = g.fronts[f_over], g.fronts[f_under]
    out = []
    for p in q:
        i = np.argmin(np.linalg.norm(a.flat - p, axis=1))
        j = np.argmin(np.linalg.norm(b.flat - [-p[0], p[1]], axis=1))
        out.append((g.off[a.name] + i, g.off[b.name] + j))
    return np.array(out, np.int64)


# ── Dressing: everything pressed on after the cloth has settled ──────────────
def grid_faces(nu, nv, closed_u=False):
    f = []
    for i in range(nu if closed_u else nu - 1):
        for j in range(nv - 1):
            a, b = i * nv + j, ((i + 1) % nu) * nv + j
            f += [(a, b, b + 1), (a, b + 1, a + 1)]
    return np.array(f)


def thick_sheet(P, t, closed=False):
    """Grid of points (nu, nv, 3) turned into a sheet with rounded edges."""
    nu, nv = P.shape[:2]
    if closed:
        du = (np.roll(P, -1, 0) - np.roll(P, 1, 0)) / 2
    else:
        du = np.gradient(P, axis=0)
    dv = np.gradient(P, axis=1)
    n = np.cross(du, dv)
    n /= np.linalg.norm(n, axis=2, keepdims=True) + 1e-12
    A, B = (P + n * t / 2).reshape(-1, 3), (P - n * t / 2).reshape(-1, 3)
    f = grid_faces(nu, nv, closed)
    k = nu * nv
    if closed:
        w = []
        for i in range(nu):
            j = (i + 1) % nu
            for r, q, turn in ((i * nv, j * nv, 1), (i * nv + nv - 1, j * nv + nv - 1, 0)):
                w += [(r, q + k, q), (r, r + k, q + k)] if turn else [(r, q, q + k), (r, q + k, r + k)]
        L = np.arange(nu) * np.linalg.norm(np.diff(P[:, nv // 2], axis=0), axis=1).mean()
        M = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P[0], axis=0), axis=1))]
        uv = np.stack(np.meshgrid(L, M, indexing='ij'), -1).reshape(-1, 2)
        return np.r_[A, B], np.r_[f, f[:, ::-1] + k, np.array(w)], np.r_[uv, uv]
    ring = [i * nv for i in range(nu)] + [(nu - 1) * nv + j for j in range(1, nv)] + \
           [i * nv + nv - 1 for i in range(nu - 2, -1, -1)] + [j for j in range(nv - 2, 0, -1)]
    w = []
    for i, r in enumerate(ring):
        q = ring[(i + 1) % len(ring)]
        w += [(r, q + k, q), (r, r + k, q + k)]
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P[:, nv // 2], axis=0), axis=1))]
    M = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P[nu // 2], axis=0), axis=1))]
    uv = np.stack(np.meshgrid(L, M, indexing='ij'), -1).reshape(-1, 2)
    return np.r_[A, B], np.r_[f, f[:, ::-1] + k, np.array(w)], np.r_[uv, uv]


def disc(c, n, r, t):
    """A sewn button: raised rim, dished centre."""
    n = n / np.linalg.norm(n)
    u = np.cross(n, [0, 1, 0.1]); u /= np.linalg.norm(u)
    v = np.cross(n, u)
    prof = [(0, t * 0.62), (r * 0.55, t * 0.62), (r * 0.70, t * 0.98), (r * 0.90, t), (r, t * 0.62), (r * 0.97, 0)]
    m = 20
    th = np.linspace(0, 2 * np.pi, m, endpoint=False)
    P = np.array([[c + n * z + rr * (np.cos(a) * u + np.sin(a) * v) for rr, z in prof] for a in th])
    f = grid_faces(m, len(prof), True)
    P = P.reshape(-1, 3)
    q = P[f]
    if (np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]) @ n).sum() < 0:
        f = f[:, ::-1]
    return P, f, np.zeros((len(P), 2))


def lay(carriers, put, panel, outline, h, kind, **kw):
    c = carriers[panel]
    v, uv, f = patch(c, np.asarray(outline, float), h, **kw)
    q = v[f]
    _, n = c(uv[f].mean(1), np.zeros(len(f)))
    if (np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]) * n).sum() < 0:
        f = f[:, ::-1]
    put(v, f, uv + 0.23, kind, panel, uv)


def neck_leaf(carriers, put, front_in, front_out, back_in, back_out, stand, t=0.0042, roll=0.0055, tilt=0.35, kind=2, n=26, rows=(5, 5, 9)):
    """A collar: rises off the neck seam, rolls over, falls onto the cloth.
    `*_in` run along the neck edge and `*_out` along the leaf's outer edge, both
    in pattern space from the front end to centre back."""
    nf, nb = int(n * 0.62), n - int(n * 0.62)
    side = []
    for s in (1, -1):
        fp = carriers.get(f'front{s:+d}') or carriers['front']
        flip = np.array([1, 1]) if f'front{s:+d}' in carriers else np.array([s, 1])
        a, _ = fp(resample(np.asarray(front_in, float), nf) * flip, np.zeros(nf))
        e, _ = fp(resample(np.asarray(front_out, float), nf) * flip, np.full(nf, 0.0062))
        b, _ = carriers['back'](resample(np.asarray(back_in, float), nb + 1)[1:] * [s, 1], np.zeros(nb))
        d, _ = carriers['back'](resample(np.asarray(back_out, float), nb + 1)[1:] * [s, 1], np.full(nb, 0.0062))
        side.append((np.r_[a, b], np.r_[e, d]))
    B = np.r_[side[0][0], side[1][0][::-1][1:]]
    E = np.r_[side[0][1], side[1][1][::-1][1:]]
    for q in (B, E):
        for _ in range(3):
            q[1:-1] = q[1:-1] * 0.5 + (q[:-2] + q[2:]) * 0.25
    m = len(B)
    u = np.abs(np.linspace(-1, 1, m))
    st = np.interp(1 - u, [0, 0.35, 0.62, 1], stand)[:, None]
    ax = np.array([0, 0, -0.035])
    out = E - B
    hz = B - ax
    hz[:, 1] = 0
    hz /= np.linalg.norm(hz, axis=1, keepdims=True)
    up = np.array([0, 1.0, 0]) + hz * -tilt * 0.4
    F = B + up * st
    ln = np.linalg.norm(E - F, axis=1, keepdims=True)
    dirn = (E - F) / ln
    P = []
    for r in np.linspace(0, 1, rows[0], endpoint=False):
        P.append(B * (1 - r) + F * r - hz * 0.003 * np.sin(r * np.pi))
    rr = np.minimum(roll, st * 0.4 + 0.0025)
    top = F + hz * rr
    for r in np.linspace(0, np.pi * 0.9, rows[1], endpoint=False):
        P.append(top - hz * rr * np.cos(r) + up * rr * np.sin(r))
    s0 = top + hz * rr
    ctrl = s0 + (E - s0) * 0.45 + (hz * 0.55 + np.array([0, 0.5, 0])) * ln * 0.14
    for r in np.linspace(0, 1, rows[2]):
        P.append((1 - r) ** 2 * s0 + 2 * (1 - r) * r * ctrl + r * r * E)
    P = np.array(P).transpose(1, 0, 2)
    v, f, uv = thick_sheet(P, t)
    put(v, f, uv + 0.11, kind)


def neck_band(carriers, put, front_in, back_in, height, t=0.004, lean=0.1, flare=0.0, roll=0.0, kind=3, n=30, rows=8):
    """A standing band on the neck seam; `roll` curls its top edge outward."""
    pts = []
    whole = 'front' in carriers
    for s in (1, -1):
        c = carriers['front'] if whole else carriers[f'front{s:+d}']
        flip = np.array([s, 1]) if whole else np.array([1, 1])
        a, _ = c(resample(np.asarray(front_in, float), n) * flip, np.zeros(n))
        b, _ = carriers['back'](resample(np.asarray(back_in, float), n // 2)[1:] * [s, 1], np.zeros(n // 2 - 1))
        pts.append(np.r_[a, b])
    B = np.r_[pts[0], pts[1][::-1][1:]]
    if whole:
        B = B[:-1]
        for _ in range(8):
            B = B * 0.5 + (np.roll(B, 1, 0) + np.roll(B, -1, 0)) * 0.25
    else:
        for _ in range(3):
            B[1:-1] = B[1:-1] * 0.5 + (B[:-2] + B[2:]) * 0.25
    hz = B - np.array([0, 0, -0.03]); hz[:, 1] = 0
    hz /= np.linalg.norm(hz, axis=1, keepdims=True)
    H = np.interp(np.abs(np.linspace(-1, 1, len(B))), [0, 1], [height[1], height[0]])[:, None]
    P = [B - np.array([0, 0.006, 0]) + hz * 0.001]
    for r in np.linspace(0, 1, rows):
        P.append(B + np.array([0, 1.0, 0]) * H * r - hz * lean * H * r + hz * flare * H * r * r)
    if roll:
        T = P[-1] + hz * roll
        for a in np.linspace(0, np.pi * 1.25, 9)[1:]:
            P.append(T - hz * roll * np.cos(a) + np.array([0, 1.0, 0]) * roll * np.sin(a))
    v, f, uv = thick_sheet(np.array(P).transpose(1, 0, 2), t, whole)
    put(v, f, uv + 0.31, kind)


def lapel_leaf(carrier, put, roll, outer, top, t=0.0036, r=0.0052, gap=0.0058, nv=16):
    """A lapel: comes from inside the coat, rolls over the front edge and lies
    on the chest. `roll`, `outer` run from the break point up; `top` runs from
    the gorge to the tip, through the notch."""
    nu = 54
    R, O = resample(np.asarray(roll, float), nu), resample(np.asarray(outer, float), nu)
    T = resample(np.asarray(top, float), nv)
    u = np.linspace(0, 1, nu)
    E, NE = carrier(R, np.zeros(nu))
    for _ in range(12):
        E[1:-1] = E[1:-1] * 0.5 + (E[:-2] + E[2:]) * 0.25
        NE[1:-1] = NE[1:-1] * 0.5 + (NE[:-2] + NE[2:]) * 0.25
    NE /= np.linalg.norm(NE, axis=1, keepdims=True)
    tang = np.gradient(E, axis=0)
    tang /= np.linalg.norm(tang, axis=1, keepdims=True)
    away = np.cross(tang, NE)
    mid, _ = carrier((R + O) / 2, np.zeros(nu))
    away *= -np.sign(((mid - E) * away).sum(1, keepdims=True) + 1e-9)
    P = np.zeros((nu, nv + 8, 3))
    soft = np.clip(u / 0.10, 0.12, 1)[:, None]
    for j, a in enumerate(np.linspace(0, np.pi, 8, endpoint=False)):
        inner = -away * 0.012 * (j == 0)
        P[:, j] = E + inner + away * r * soft * np.sin(a) * 0.9 + NE * (gap * soft * (1 - np.cos(a)) / 2 - 0.0035 * soft * (1 + np.cos(a)) / 2)
    v = np.linspace(0, 1, nv)
    blend = np.clip((u - 0.80) / 0.20, 0, 1)[:, None] ** 2
    for j in range(nv):
        q = R * (1 - v[j]) + O * v[j]
        line_ = R[-1] * (1 - v[j]) + O[-1] * v[j]
        q = q + blend * (T[j] - line_)
        belly = 0.0035 * np.sin(np.pi * min(v[j] * 1.15, 1)) * soft[:, 0]
        P[:, j + 8], _ = carrier(q, 0.0038 * soft[:, 0] + (gap - 0.0038) * soft[:, 0] * np.exp(-v[j] * 5) + belly)
    # the row just past the turn is averaged so the roll meets the leaf softly
    P[:, 8] = (P[:, 7] + P[:, 9]) / 2
    w, f, uv = thick_sheet(P, t)
    put(w, f, uv + 0.19, 2)


# ── The pieces ───────────────────────────────────────────────────────────────
def tailored(h, fabric, hem_y, hem_x, chest, close_y, over, waist, lapel, buttons, btn_r, pockets,
             tip=(0.226, 1.494), nsp=(0.080, 1.538), arm_depth=0.232, slv=None):
    """Coat and blazer: fronts cut to the roll line, lapels and collar pressed on."""
    g = Garment()
    g.fabric = fabric
    under = (chest, tip[1] - arm_depth)
    k = bodice(nsp, tip, under, (hem_x, hem_y), 1.522)
    if waist:
        k['side'] = bez(under, (waist, under[1] - 0.12), (waist, under[1] - 0.24), (hem_x, hem_y))
    n_sh, n_ab, n_af, n_sd, n_nb = nets(k, h, 'shoulder', 'arm_b', 'arm_f', 'side', 'neck_b')
    back = back_panel(g, k, hem_x, hem_y, (n_sh, n_ab, n_sd, n_nb), h)
    brk = np.array([-over, close_y])
    gorge = np.array([nsp[0] - 0.012, nsp[1] - 0.052])
    opening = np.r_[bez(nsp, nsp + np.array([-0.004, -0.02]), gorge + [0.004, 0.018], gorge, 12), line(gorge, brk, 12)[1:]]
    split_fronts(g, k, opening, hem_x, hem_y, over, (n_sh, n_ab, n_af, n_sd), h, back, slv)
    g.buttons = buttons
    fr = [g.panels.index(q) for q in g.fronts.values()]
    d_ = (gorge - brk) / np.linalg.norm(gorge - brk)
    n_ = np.array([d_[1], -d_[0]])

    def rest(flat, part, e):
        # the roll line is taped a little short, which is what keeps a V closed
        c = flat[e][:, :, :2].mean(1)
        near = np.isin(part[e[:, 0]], fr) & (np.abs((c - brk) @ n_) < 0.022) & (c[:, 1] > close_y - 0.02)
        return np.where(near, 0.955, 1.0)
    g.rest = rest
    peak, notch = np.array(lapel['tip']), np.array(lapel['notch'])
    ctip = np.array(lapel['collar'])

    def dress(c, X, N, w, put, h):
        d = (gorge - brk) / np.linalg.norm(gorge - brk)
        n = np.array([d[1], -d[0]])
        for s in (1, -1):
            belly = bez(brk + [0.010, 0.004], brk + [0.056, 0.085], peak - [0.004, 0.10], peak, 40)
            lapel_leaf(c[f'front{s:+d}'], put, line(brk, gorge, 40), belly,
                       np.r_[line(gorge, notch, 12), line(notch, peak, 8)[1:]])
        sp = np.array(nsp) + (np.array(tip) - nsp) * 0.26
        neck_leaf(c, put, np.r_[opening[:12][::-1]], bez(ctip, ctip + [0.012, 0.03], sp - [0.004, 0.02], sp, 12),
                  k['neck_b'][::-1], bez(sp * [1, 1], sp - [0.03, 0.012], (0.045, 1.496), (0, 1.494), 14),
                  [0.0, 0.016, 0.028, 0.031])
        for (bx, by) in buttons:
            p, m = c['front+1'](np.array([[bx, by]]), [0.0036])
            put(*disc(p[0], m[0], btn_r, 0.0045), 6, 'front+1', np.array([[bx, by]]))
        for pk in pockets:
            for s in pk.get('sides', (1, -1)):
                lay(c, put, f'front{s:+d}', pk['q'], h * 0.7, 1, lift=pk.get('lift', 0.0036), dome=pk.get('dome', 0.0))
    g.dress = dress
    return g


def rounded(x0, y0, x1, y1, r, slant=0.0, top_r=0.002):
    """Pocket outline, square at the top and rounded below, optionally slanted."""
    q = np.r_[bez((x0, y0 + r), (x0, y0 + r * 0.45), (x0 + r * 0.45, y0), (x0 + r, y0), 6),
              bez((x1 - r, y0), (x1 - r * 0.45, y0), (x1, y0 + r * 0.45), (x1, y0 + r), 6),
              [[x1, y1], [(x0 + x1) / 2, y1], [x0, y1]]]
    q[:, 1] -= (q[:, 0] - x0) * slant
    return q


def coat(h=0.013):
    return tailored(h, 'melton', 0.470, 0.325, 0.286, 1.150, 0.040, 0.280,
                    dict(tip=(0.138, 1.408), notch=(0.103, 1.428), collar=(0.124, 1.458)),
                    [(0.0, 1.128), (0.0, 1.010), (0.0, 0.892)], 0.0135,
                    [dict(q=rounded(0.088, 0.800, 0.238, 0.862, 0.008, 0.10)),
                     dict(q=rounded(0.092, 1.288, 0.196, 1.312, 0.002, -0.10), sides=(1,), lift=0.003)],
                    slv=dict(L=0.690, cuff=0.310, r=(0.073, 0.060), cap=0.152, ease=1.045))


def blazer(h=0.013):
    return tailored(h, 'mohair', 0.752, 0.272, 0.268, 1.085, 0.022, 0.246,
                    dict(tip=(0.122, 1.392), notch=(0.090, 1.413), collar=(0.108, 1.440)),
                    [(0.0, 1.070)], 0.0105,
                    [dict(q=rounded(0.078, 0.792, 0.216, 0.948, 0.022, 0.03), lift=0.0032, dome=0.0022),
                     dict(q=rounded(0.092, 1.205, 0.184, 1.312, 0.016, -0.03), sides=(1,), lift=0.003, dome=0.0016)],
                    arm_depth=0.222, slv=dict(L=0.660, cuff=0.272, r=(0.068, 0.053), cap=0.150, ease=1.04))


def overshirt(h=0.013):
    g = Garment()
    g.fabric = 'waxed'
    nsp, tip = (0.082, 1.535), (0.246, 1.484)
    hem_y, hem_x, over = 0.735, 0.302, 0.018
    k = bodice(nsp, tip, (0.302, 1.236), (hem_x, hem_y), 1.518, 0.012, 0.022)
    n_sh, n_ab, n_af, n_sd, n_nb = nets(k, h, 'shoulder', 'arm_b', 'arm_f', 'side', 'neck_b')
    back = back_panel(g, k, hem_x, hem_y, (n_sh, n_ab, n_sd, n_nb), h)
    opening = bez(nsp, (0.078, 1.478), (0.046, 1.452), (-over, 1.448), 22)
    split_fronts(g, k, opening, hem_x, hem_y, over, (n_sh, n_ab, n_af, n_sd), h, back,
                 dict(L=0.655, cuff=0.262, r=(0.073, 0.054), cap=0.136, ease=1.0))
    studs = [(0.0, y) for y in (1.340, 1.232, 1.124, 1.016, 0.908, 0.800)]
    # the placket is held between the studs too, so it lies flat
    g.buttons = [(0.0, y) for y in np.arange(0.760, 1.345, 0.036)]

    def dress(c, X, N, w, put, h):
        lay(c, put, 'front+1', [(-over - 0.002, hem_y - 0.001), (0.022, hem_y - 0.001), (0.022, 1.449), (-over - 0.002, 1.446)], h * 0.7, 1, lift=0.0026)
        neck_leaf(c, put, opening[::-1], bez((0.060, 1.372), (0.082, 1.41), (0.118, 1.48), (0.128, 1.518), 14),
                  k['neck_b'][::-1], bez((0.128, 1.518), (0.10, 1.502), (0.05, 1.488), (0, 1.486), 14),
                  [0.014, 0.026, 0.034, 0.036], roll=0.0045)
        for s in (1, -1):
            f = f'front{s:+d}'
            lay(c, put, f, rounded(0.072, 1.128, 0.212, 1.292, 0.012), h * 0.7, 1, lift=0.003, dome=0.0030)
            lay(c, put, f, [(0.068, 1.268), (0.142, 1.246), (0.216, 1.268), (0.216, 1.314), (0.068, 1.314)], h * 0.7, 1, lift=0.0078)
            p, m = c[f](np.array([[0.142, 1.262]]), [0.0098])
            put(*disc(p[0], m[0], 0.0075, 0.0032), 6, f, np.array([[0.142, 1.262]]))
            sl = c[f'sleeve{s:+d}']
            lay(c, put, f'sleeve{s:+d}', [(-0.118, -0.652), (0.118, -0.652), (0.121, -0.592), (-0.121, -0.592)], h * 0.7, 1, lift=0.0026)
        for (bx, by) in studs:
            p, m = c['front+1'](np.array([[bx, by]]), [0.0052])
            put(*disc(p[0], m[0], 0.0085, 0.0036), 6, 'front+1', np.array([[bx, by]]))
        lay(c, put, 'back', [(-0.236, 1.392), (0.236, 1.392), (0.236, 1.399), (-0.236, 1.399)], h * 0.7, 1, lift=0.0016)
    g.dress = dress
    return g


def jacket(h=0.013):
    """Void Jacket: technical shell, dropped shoulder, funnel neck, taped seams."""
    g = Garment()
    g.fabric = 'shell'
    nsp, tip = (0.084, 1.534), (0.272, 1.474)
    hem_y, hem_x, over = 0.790, 0.318, 0.014
    k = bodice(nsp, tip, (0.320, 1.206), (hem_x, hem_y), 1.518, 0.004, 0.012)
    n_sh, n_ab, n_af, n_sd, n_nb = nets(k, h, 'shoulder', 'arm_b', 'arm_f', 'side', 'neck_b')
    back = back_panel(g, k, hem_x, hem_y, (n_sh, n_ab, n_sd, n_nb), h)
    opening = bez(nsp, (0.080, 1.480), (0.046, 1.456), (-over, 1.452), 22)
    split_fronts(g, k, opening, hem_x, hem_y, over, (n_sh, n_ab, n_af, n_sd), h, back,
                 dict(L=0.630, cuff=0.250, r=(0.080, 0.052), cap=0.116, ease=1.0))
    g.buttons = [(0.0, y) for y in np.r_[np.arange(0.80, 1.44, 0.036), 1.449]]
    g.grip = 0.006
    top = g.panels

    def rest(flat, part, e):
        q = flat[e][:, :, :2]
        horiz = np.abs(q[:, 0, 0] - q[:, 1, 0]) > np.abs(q[:, 0, 1] - q[:, 1, 1])
        body = np.isin(part[e[:, 0]], [0] + [top.index(p) for p in g.fronts.values()])
        y = q[:, :, 1].mean(1)
        r = np.ones(len(e))
        r[horiz & body & (y < hem_y + 0.030)] = 0.90
        r[horiz & ~body & (y < -0.598)] = 0.84
        return r
    g.rest = rest

    def dress(c, X, N, w, put, h):
        neck_band(c, put, opening[::-1], k['neck_b'][::-1], (0.066, 0.078), lean=0.10, t=0.0046, kind=1)
        lay(c, put, 'front+1', [(-over - 0.004, hem_y), (0.024, hem_y), (0.024, 1.452), (-over - 0.004, 1.450)], h * 0.7, 1, lift=0.0042)
        for s in (1, -1):
            f = f'front{s:+d}'
            lay(c, put, f, strip(line((0.098, 0.905), (0.176, 1.045), 8), 0.019, h), h * 0.6, 4, lift=0.0024)
            lay(c, put, f, strip(line((0.026, 1.372), (0.272, 1.352), 14), 0.013, h), h * 0.6, 4, lift=0.0012)
            lay(c, put, f, strip(k['arm_f'][2:-2] - [0.010, 0], 0.012, h), h * 0.6, 4, lift=0.0012)
            lay(c, put, 'back', strip((k['arm_b'][2:-2] - [0.010, 0]) * [s, 1], 0.012, h), h * 0.6, 4, lift=0.0012)
            lay(c, put, f'sleeve{s:+d}', [(-0.121, -0.625), (0.121, -0.625), (0.125, -0.592), (-0.125, -0.592)], h * 0.6, 1, lift=0.0022)
        lay(c, put, 'back', strip(line((-0.268, 1.352), (0.268, 1.352), 30), 0.013, h), h * 0.6, 4, lift=0.0012)
    g.dress = dress
    return g


def ribbed(g, k, hem_y, L, hem=0.055, cuff=0.060, s_hem=0.94, s_cuff=0.90):
    def zone(flat, part):
        body = part < 2
        return np.where(body, flat[:, 1] < hem_y + hem, flat[:, 1] < -L + cuff), body

    def rest(flat, part, e):
        z, body = zone(flat, part)
        q = flat[e][:, :, :2]
        horiz = np.abs(q[:, 0, 0] - q[:, 1, 0]) > np.abs(q[:, 0, 1] - q[:, 1, 1])
        m = z[e].all(1) & horiz
        return np.where(m, np.where(body[e[:, 0]], s_hem, s_cuff), 1.0)
    g.rest = rest
    g.rib = lambda flat, part: zone(flat, part)[0]
    g.grip = 0.008


def knit(h=0.013):
    g = Garment()
    g.fabric = 'merino'
    nsp, tip = (0.092, 1.532), (0.258, 1.478)
    hem_y, hem_x, L = 0.800, 0.292, 0.625
    k = bodice(nsp, tip, (0.300, 1.232), (hem_x, hem_y), 1.514, 0.006, 0.016)
    neck_f = bez((0, 1.432), (0.052, 1.432), (0.090, 1.466), nsp, 24)
    n_sh, n_ab, n_af, n_sd, n_nb = nets(k, h, 'shoulder', 'arm_b', 'arm_f', 'side', 'neck_b')
    n_nf = int(round(length(neck_f) / h)) + 1
    back = back_panel(g, k, hem_x, hem_y, (n_sh, n_ab, n_sd, n_nb), h, lift=0.004)
    full_front(g, k, neck_f, hem_x, hem_y, (n_sh, n_ab, n_af, n_sd, n_nf), h, back,
               dict(L=L, cuff=0.226, r=(0.076, 0.052), cap=0.128, ease=1.0))
    ribbed(g, k, hem_y, L)
    g.dress = lambda c, X, N, w, put, h: neck_band(c, put, neck_f, k['neck_b'][::-1], (0.012, 0.012), t=0.0060, lean=0.45, roll=0.0066, kind=3)
    return g


HEAD = np.array([0.0, 1.704, 0.012])


def head_sdf(p):
    d = core_sdf(p)
    q = (p - HEAD) / np.array([0.104, 0.140, 0.122])
    r = np.linalg.norm(q, axis=-1)
    return smin(d, (r - 1) * 0.104, 0.05)


def hoodie(h=0.013):
    g = Garment()
    g.fabric = 'fleece'
    g.body = head_sdf
    nsp, tip = (0.092, 1.532), (0.264, 1.476)
    hem_y, hem_x, L = 0.780, 0.298, 0.628
    k = bodice(nsp, tip, (0.306, 1.222), (hem_x, hem_y), 1.512, 0.006, 0.016)
    neck_f = bez((0, 1.446), (0.052, 1.446), (0.090, 1.474), nsp, 24)
    n_sh, n_ab, n_af, n_sd, n_nb = nets(k, h, 'shoulder', 'arm_b', 'arm_f', 'side', 'neck_b')
    n_nf = int(round(length(neck_f) / h)) + 1
    back = back_panel(g, k, hem_x, hem_y, (n_sh, n_ab, n_sd, n_nb), h, lift=0.004)
    front = full_front(g, k, neck_f, hem_x, hem_y, (n_sh, n_ab, n_af, n_sd, n_nf), h, back,
                       dict(L=L, cuff=0.232, r=(0.078, 0.053), cap=0.128, ease=1.0))
    ribbed(g, k, hem_y, L)
    # Hood: a side view of the head, twice, joined over the crown.
    Lf, Lb = length(neck_f), length(k['neck_b'])
    neck = bez((0, 0), (0.07, -0.022), (0.15, -0.010), (Lf + Lb, 0.030), 40)
    neck *= (Lf + Lb) / length(neck)
    E = neck[-1]
    face = bez((0, 0), (-0.012, 0.11), (-0.010, 0.24), (0.018, 0.345), 30)
    crown = bez((0.018, 0.345), (0.12, 0.368), (0.250, 0.330), (0.262, 0.200), 40)
    crown = np.r_[crown, bez((0.262, 0.200), (0.266, 0.12), (E[0] + 0.006, E[1] + 0.06), E, 20)[1:]]
    cut = np.searchsorted(np.r_[0, np.cumsum(np.linalg.norm(np.diff(neck, axis=0), axis=1))], Lf)
    n_cr = int(round(length(crown) / h)) + 1
    hoods = {}
    for s in (1, -1):
        def place(q, s=s):
            u, v = q[:, 0], q[:, 1]
            z = 0.128 - u * 0.98
            y = 1.462 + v + np.clip(u, 0, 0.2) * 0.42 - np.clip(v, 0, 0.1) * np.clip(u, 0, 0.2) * 2.0
            return np.stack([np.full(len(q), 0.135) * s, y, z], 1)
        p = g.add(Panel(f'hood{s:+d}', dict(neckF=neck[:cut + 1], neckB=neck[cut:], crown=crown[::-1], face=face[::-1]),
                        place, h, dict(neckF=n_nf, neckB=n_nb, crown=n_cr), part=2))
        hoods[s] = p
        S = 'R' if s > 0 else 'L'
        g.sew(p, 'neckF', front, 'neck' + S, flip=s < 0)
        g.sew(p, 'neckB', back, 'neck' + S, flip=s < 0)
    g.sew(hoods[1], 'crown', hoods[-1], 'crown')
    g.stiff = lambda flat, part: np.where(part >= g.panels.index(hoods[1]), 3.6, 1.0)

    def dress(c, X, N, w, put, h):
        pk = np.array([(-0.150, 0.842), (0.150, 0.842), (0.150, 0.910), (0.096, 1.032), (-0.096, 1.032), (-0.150, 0.910)])
        lay(c, put, 'front', pk, h * 0.7, 1, lift=0.0042, dome=0.0050)
        for s in (1, -1):
            hem = np.r_[[(0.004, 0.012)], bez((-0.004, 0.06), (-0.010, 0.13), (-0.006, 0.24), (0.018, 0.335), 14)]
            lay(c, put, f'hood{s:+d}', np.r_[hem + [0.001, 0], (hem + [0.026, -0.002])[::-1]], h * 0.6, 1, lift=0.0030)
    g.dress = dress
    return g


def trousers(h=0.013):
    g = Garment()
    g.fabric = 'twill'
    W, C, HEM = 1.085, 0.795, 0.052
    fr = {}
    for s in (1, -1):
        cf = np.r_[line((0.004, W), (0.0, 0.900), 8), bez((0.0, 0.900), (0.0, 0.830), (-0.018, 0.798), (-0.046, C), 14)[1:]]
        inf = bez((-0.046, C), (0.000, 0.66), (0.036, 0.42), (0.052, HEM), 40)
        sdf = bez((0.156, HEM), (0.186, 0.42), (0.258, 0.70), (0.262, 0.905), 40)
        sdf = np.r_[sdf, bez((0.262, 0.905), (0.262, 0.98), (0.246, 1.03), (0.232, W), 12)[1:]]
        cb = np.r_[line((0.022, W + 0.014), (0.004, 0.905), 8), bez((0.004, 0.905), (-0.002, 0.830), (-0.040, 0.800), (-0.094, C - 0.004), 16)[1:]]
        inb = bez((-0.094, C - 0.004), (-0.020, 0.66), (0.018, 0.42), (0.034, HEM), 40)
        sdb = bez((0.176, HEM), (0.200, 0.42), (0.262, 0.70), (0.268, 0.905), 40)
        sdb = np.r_[sdb, bez((0.268, 0.905), (0.268, 0.98), (0.256, 1.03), (0.242, W), 12)[1:]]
        n_in = int(length(inf) / h) + 1
        n_sd = int(length(sdf) / h) + 1
        n_c = int(length(cf) / h) + 1
        n_cb = int(length(cb) / h) + 1

        def flat_at(z, bow):
            def place(q, s=s):
                x = q[:, 0]
                c = np.interp(q[:, 1], [0, 0.79, 0.85, 1.2], [0.108, 0.108, 0.0, 0.0])
                r = np.interp(q[:, 1], [0, 0.79, 0.85, 1.2], [0.10, 0.12, 0.21, 0.20])
                th = np.clip((x - c) / r, -1.35, 1.35)
                return np.stack([s * (c + r * np.sin(th)), q[:, 1], z * np.cos(th) - 0.004], 1)
            return place
        a = g.add(Panel(f'legF{s:+d}', dict(cf=cf, inseam=inf, hem=line(inf[-1], sdf[0]), side=sdf, waist=line(sdf[-1], cf[0])),
                        flat_at(0.150, 0), h, dict(inseam=n_in, side=n_sd, cf=n_c)))
        b = g.add(Panel(f'legB{s:+d}', dict(cb=cb, inseam=inb, hem=line(inb[-1], sdb[0]), side=sdb, waist=line(sdb[-1], cb[0])),
                        flat_at(-0.150, 0), h, dict(inseam=n_in, side=n_sd, cb=n_cb)))
        g.sew(a, 'inseam', b, 'inseam')
        g.sew(a, 'side', b, 'side')
        fr[s] = (a, b)
    g.sew(fr[1][0], 'cf', fr[-1][0], 'cf')
    g.sew(fr[1][1], 'cb', fr[-1][1], 'cb')
    g.pin = lambda flat: flat[:, 1] > W - 0.030
    crease = lambda q, y0, y1: line(q(y0), q(y1), 60)

    def rest(flat, part, e):
        q = flat[e][:, :, :2]
        horiz = np.abs(q[:, 0, 0] - q[:, 1, 0]) > np.abs(q[:, 0, 1] - q[:, 1, 1])
        return np.where(horiz & (q[:, :, 1].mean(1) > W - 0.045), 0.93, 1.0)
    g.rest = rest

    def dress(c, X, N, w, put, h):
        for s in (1, -1):
            lay(c, put, f'legF{s:+d}', [(0.004, W - 0.036), (0.238, W - 0.036), (0.231, W - 0.001), (0.004, W - 0.001)], h * 0.7, 1, lift=0.003)
            lay(c, put, f'legB{s:+d}', [(0.018, W - 0.034), (0.247, W - 0.036), (0.241, W - 0.001), (0.022, W + 0.012)], h * 0.7, 1, lift=0.003)
            lay(c, put, f'legF{s:+d}', strip(line((0.170, W - 0.040), (0.246, W - 0.215), 12), 0.010, h), h * 0.6, 1, lift=0.0020)
            lay(c, put, f'legB{s:+d}', strip(line((0.075, W - 0.125), (0.205, W - 0.118), 10), 0.013, h), h * 0.6, 1, lift=0.0022)
            # side-release tab, the piece's one piece of hardware
            lay(c, put, f'legF{s:+d}', [(0.176, W - 0.029), (0.236, W - 0.029), (0.236, W - 0.009), (0.176, W - 0.009)], h * 0.5, 1, lift=0.0068)
            lay(c, put, f'legF{s:+d}', [(0.150, W - 0.034), (0.182, W - 0.034), (0.182, W - 0.004), (0.150, W - 0.004)], h * 0.5, 6, lift=0.0090)
        lay(c, put, 'legF+1', bez((0.004, 0.885), (0.030, 0.90), (0.036, 0.95), (0.036, W - 0.037), 14).tolist() + [(0.004, W - 0.037)], h * 0.6, 1, lift=0.0016)
    g.dress = dress
    return g
