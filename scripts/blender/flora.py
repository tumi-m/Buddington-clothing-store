"""Vlei-edge vegetation and pasture ground for the browser, modelled and rendered here.

    python flora.py cell <name|all> [--ss 2] [--spp 48]   render plant cells to WORK
    python flora.py ground [--px 2048] [--spp 48]         render the pasture tile to WORK
    python flora.py pack                                   write public/world/flora*, ground*, grass-blade
    python flora.py proof [--spp 32]                       stand the packed cards in a field and render
    python flora.py sheet <a,b,...> <out.png>              look at finished cells side by side

Needs bpy 5.x, numpy, scipy, pillow, OpenEXR. WORK is $FLORA_WORK or ./.flora-work.
Blender axes: x right, z up, camera looks along +y. Plants stand on z=0.
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, '..', '..', 'public', 'world'))
WORK = os.environ.get('FLORA_WORK', os.path.join(os.getcwd(), '.flora-work'))
ATLAS = 2048
TILE = 2.4
UP = np.array([0.0, 0.0, 1.0])

# name: (kind, x, y, w, h) in atlas pixels from the top left, metres across, seed
CELLS = {
    'reed-a': ('reed', 0, 0, 360, 1088, 0.86, 11),
    'reed-b': ('reed', 360, 0, 360, 1088, 0.86, 23),
    'reed-c': ('reed', 720, 0, 360, 1088, 0.86, 37),
    'reed-d': ('reed', 1080, 0, 360, 1088, 0.86, 41),
    'bulrush-a': ('bulrush', 1440, 0, 304, 1088, 0.72, 5),
    'bulrush-b': ('bulrush', 1744, 0, 304, 1088, 0.72, 8),
    'restio-thatch': ('restio', 0, 1088, 432, 512, 0.90, 3),
    'restio-elegia': ('restio', 432, 1088, 352, 512, 0.72, 14),
    'restio-broom': ('restio', 784, 1088, 416, 512, 0.90, 6),
    'leucadendron': ('shrub', 1200, 1088, 424, 512, 0.86, 9),
    'pincushion': ('shrub', 1624, 1088, 424, 512, 0.92, 12),
    'tussock-a': ('tussock', 0, 1600, 580, 448, 1.02, 17),
    'tussock-b': ('tussock', 580, 1600, 580, 448, 1.02, 29),
    'cover': ('cover', 1160, 1600, 888, 448, 0.92, 31),
}


# ── Small maths ──────────────────────────────────────────────────────────────
def lin(h):
    c = np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def tint(rng, pal, n, jitter=0.12):
    """n linear colours drawn between palette neighbours, each with its own brightness."""
    pal = np.array([lin(p) for p in pal])
    if len(pal) == 1:
        c = np.repeat(pal, n, 0)
    else:
        u = rng.random(n) * (len(pal) - 1)
        i = np.minimum(u.astype(int), len(pal) - 2)
        c = pal[i] + (pal[i + 1] - pal[i]) * (u - i)[:, None]
    return c * np.exp(rng.normal(0, jitter, (n, 1))) * np.exp(rng.normal(0, jitter * 0.25, (n, 3)))


def heading(a):
    return np.stack([np.cos(a), np.sin(a), np.zeros_like(a)], -1)


def tilted(h, ang):
    """Direction leaning by ang from vertical toward horizontal heading h."""
    return h * np.sin(ang)[..., None] + UP * np.cos(ang)[..., None]


def grow(rng, base, d0, L, S, droop=0.0, wander=0.0, wind=None, windk=0.0, power=1.0, brk=None, brk_dir=None, floor=0.004):
    """Integrate N stems of S segments. Weight pulls harder toward the tip; brk is a segment index that snaps."""
    n = len(base)
    L, droop, wander, windk = (np.broadcast_to(np.asarray(a, float), (n,)) for a in (L, droop, wander, windk))
    d = unit(np.asarray(d0, float)).copy()
    P = np.empty((n, S + 1, 3))
    P[:, 0] = base
    ph = rng.random((n, 2, 3)) * 6.283
    fr = rng.uniform(1.0, 3.2, (n, 2, 1))
    for i in range(S):
        t = (i + 0.5) / S
        w = np.sin(ph + fr * t * 6.283).sum(1)
        a = -UP * (droop * (0.25 + 1.5 * t ** power))[:, None] + w * wander[:, None]
        if wind is not None:
            a = a + np.asarray(wind) * (windk * (0.2 + 1.6 * t))[:, None]
        d = unit(d + a / S)
        if brk is not None:
            snap = brk == i
            if snap.any():
                d[snap] = unit(brk_dir[snap])
        P[:, i + 1] = P[:, i] + d * (L / S)[:, None]
        low = P[:, i + 1, 2] < floor
        if low.any():
            P[low, i + 1, 2] = floor
            d[low, 2] = np.abs(d[low, 2]) * 0.2
            d[low] = unit(d[low])
    return P


def at(P, i, t):
    """Point and tangent on polyline P[i] at parameter t in 0..1."""
    S = P.shape[1] - 1
    x = np.clip(np.asarray(t) * S, 0, S - 1e-6)
    k = x.astype(int)
    a, b = P[i, k], P[i, k + 1]
    return a + (b - a) * (x - k)[:, None], unit(b - a)


# ── Mesh accumulation ────────────────────────────────────────────────────────
class Geo:
    """Batches of vertex grids. Per vertex: colour, transmission, q = (metres along, across, element seed)."""

    def __init__(self, rng):
        self.rng, self.v, self.f, self.c, self.t, self.q, self.n = rng, [], [], [], [], [], 0
        self.shape, self.own, self._own, self._lead = [], [], None, False

    def of(self, own, lead=False):
        """Name the stem the next elements hang from (an id each, or one for all). lead marks the stems themselves."""
        self._own, self._lead = own, lead

    def grid(self, P, col, tr, q, closed=False):
        n, a, b = P.shape[:3]
        idx = self.n + np.arange(n * a * b, dtype=np.int32).reshape(n, a, b)
        r = np.roll(idx, -1, 2) if closed else idx[:, :, 1:]
        l = idx if closed else idx[:, :, :-1]
        self.f.append(np.stack([l[:, :-1], r[:, :-1], r[:, 1:], l[:, 1:]], -1).reshape(-1, 4))
        self.v.append(P.reshape(-1, 3).astype(np.float32))
        self.shape.append((n, a * b))
        self.own.append((np.broadcast_to(-1 if self._own is None else self._own, (n,)), self._lead))
        self.c.append(np.broadcast_to(col, P.shape).reshape(-1, 3).astype(np.float32))
        self.t.append(np.broadcast_to(tr, P.shape[:3]).reshape(-1).astype(np.float32))
        self.q.append(q.reshape(-1, 3).astype(np.float32))
        self.n += n * a * b

    def _q(self, P, across):
        n, a = P.shape[:2]
        s = np.concatenate([np.zeros((n, 1)), np.cumsum(np.linalg.norm(np.diff(P, axis=1), axis=2), 1)], 1)
        b = across.shape[-1]
        q = np.empty((n, a, b, 3))
        q[..., 0] = s[:, :, None]
        q[..., 1] = across
        q[..., 2] = self.rng.random((n, 1, 1))
        return q

    def tube(self, P, R, col, tr=0.05, k=6):
        """col (N,S,3)"""
        T = unit(np.gradient(P, axis=1))
        ref = np.where(np.abs(T[:, :1, 2:3]) > 0.9, np.array([1.0, 0, 0]), UP)
        A = unit(np.cross(T, np.broadcast_to(ref, T.shape)))
        B = np.cross(T, A)
        th = np.arange(k) / k * 2 * np.pi
        R = np.broadcast_to(R, P.shape[:2])
        ring = A[:, :, None] * np.cos(th)[:, None] + B[:, :, None] * np.sin(th)[:, None]
        self.grid(P[:, :, None] + ring * R[:, :, None, None], col[:, :, None], tr, self._q(P, np.cos(th)), True)

    def ribbon(self, P, W, h, col, tr=0.7, roll=0.0, fold=0.25, K=3, wave=0.0):
        """h: horizontal heading each blade was born with, so its face never flips. W (N,S). col (N,S,3) or (N,S,K,3)."""
        n, S = P.shape[:2]
        T = unit(np.gradient(P, axis=1))
        side = np.cross(UP, h)[:, None]
        side = unit(side - T * (side * T).sum(-1, keepdims=True))
        nrm = np.cross(side, T)
        roll = np.broadcast_to(roll, (n, S))[..., None]
        s2 = side * np.cos(roll) + nrm * np.sin(roll)
        nrm = nrm * np.cos(roll) - side * np.sin(roll)
        u = np.linspace(-1, 1, K)
        hw = (W / 2)[:, :, None, None]
        fold = np.broadcast_to(fold, (n,))[:, None, None, None]
        G = P[:, :, None] + s2[:, :, None] * u[:, None] * hw + nrm[:, :, None] * (np.abs(u)[:, None] * hw * fold)
        if np.any(wave):
            ph = self.rng.random((n, 1, 1)) * 6.28
            x = np.arange(S)[None, :, None] / S
            fr = self.rng.uniform(3, 7, (n, 1, 1))
            G = G + nrm[:, :, None] * (np.sin(x * fr * 6.28 + ph + u * 1.7) * np.abs(u) * np.broadcast_to(wave, (n,))[:, None, None])[..., None] * hw
        self.grid(G, col if col.ndim == 4 else col[:, :, None], np.broadcast_to(np.asarray(tr).reshape(-1, 1, 1), (n, S, K)), self._q(P, u))

    def arrays(self):
        return tuple(np.concatenate(x) for x in (self.v, self.f, self.c, self.t, self.q))


def taper(S, n=1, base=0.55, peak=0.3, tip=1.6):
    """Lanceolate width profile, 0 at the tip."""
    t = np.linspace(0, 1, S + 1)[None]
    peak = np.broadcast_to(peak, (n,))[:, None]
    up = base + (1 - base) * sstep(0, 1, t / peak)
    dn = np.clip(1 - ((t - peak) / (1 - peak)).clip(0, 1) ** tip, 0, 1)
    return np.where(t < peak, up, dn)


def dieback(rng, live, dead, S, reach, soft=0.18):
    """Blade colour (N,S+1,3) browning from the tip; reach is the dead fraction of each blade."""
    t = np.linspace(0, 1, S + 1)[None, :, None]
    e = (1 - np.asarray(reach))[:, None, None]
    m = sstep(e - soft, e + soft, t)
    return live[:, None] * (1 - m) + dead[:, None] * m


def within(P, half):
    """Stems that stay on the card. Culled before anything is attached, so nothing is left floating."""
    return np.abs(P[..., 0] - np.median(P[..., 0])).max(1) < half


def clusters(rng, n, k, spread, tight, sq=0.6):
    """n base points in k uneven tufts across the card."""
    c = np.stack([rng.uniform(-1, 1, k) * spread, rng.uniform(-1, 1, k) * spread * sq], 1)
    w = rng.gamma(1.6, 1, k)
    who = rng.choice(k, n, p=w / w.sum())
    p = c[who] + rng.normal(0, tight, (n, 2)) * rng.uniform(0.5, 1.3, (k, 1))[who]
    return np.c_[p, np.zeros(n)], who


STRAW = ['#c9b684', '#b7a06d', '#cdbd92', '#a08a60', '#b9ab8c']
GREY = ['#9a8f7c', '#857966', '#aa9f8c', '#75695a']


# ── Phragmites ───────────────────────────────────────────────────────────────
REED = {
    # culms, green share, plume share, snapped share, height low/high, lean, plume tone
    'reed-a': (40, 0.62, 0.55, 0.10, 1.35, 2.18, 0.05, 0.50),
    'reed-b': (44, 0.18, 0.60, 0.16, 1.30, 2.25, 0.12, 0.90),
    'reed-c': (46, 0.12, 0.30, 0.40, 0.95, 2.05, 0.09, 0.76),
    'reed-d': (50, 0.42, 0.38, 0.12, 1.05, 2.02, -0.06, 0.64),
}


def plume(g, rng, p, d, L, wind, tone):
    """Open panicle: an arching rachis, whorled branches, branchlets, silky spikelets."""
    S = 14
    ax = grow(rng, p[None], d[None], L, S, droop=rng.uniform(0.35, 1.2), wander=0.2, wind=wind, windk=rng.uniform(0.5, 1.3))
    dark, mid, pale = lin('#80675a'), lin('#b39a80'), lin('#dcd0ba')
    hue = (dark + (mid - dark) * min(tone * 2, 1)) if tone < 0.5 else mid + (pale - mid) * (tone * 2 - 1)
    hue = hue * np.exp(rng.normal(0, 0.12))
    g.tube(ax, np.linspace(0.0014, 0.0005, S + 1)[None], np.repeat((hue * 0.9)[None, None], S + 1, 1), k=4)
    nb = int(rng.integers(40, 54))
    t = np.sort(rng.random(nb) ** 1.15) * 0.97
    bp, bd = at(ax, np.zeros(nb, int), t)
    rad = heading(rng.random(nb) * 6.283)
    bl = L * (0.50 * (1 - t) ** 0.8 + 0.12) * rng.uniform(0.65, 1.15, nb)
    B = grow(rng, bp, bd * 0.95 + rad * rng.uniform(0.2, 0.5, (nb, 1)), bl, 8, droop=rng.uniform(0.6, 1.6, nb), wander=0.35, wind=wind, windk=0.9)
    g.ribbon(B, np.full((nb, 9), 0.0011), rad, np.broadcast_to(hue * 0.95, (nb, 9, 3)), tr=0.5)
    m = 14
    bi = np.repeat(np.arange(nb), m)
    bt = rng.uniform(0.12, 1.0, nb * m)
    cp, cd = at(B, bi, bt)
    ch = heading(rng.random(nb * m) * 6.283)
    cl = rng.uniform(0.016, 0.040, nb * m) * (1.15 - 0.5 * bt)
    C = grow(rng, cp, cd + ch * 0.45, cl, 4, droop=0.7, wander=0.4, wind=wind, windk=0.6)
    g.ribbon(C, np.full((nb * m, 5), 0.0008), ch, np.broadcast_to(hue, (nb * m, 5, 3)), tr=0.6)
    s = 6
    si = np.repeat(np.arange(nb * m), s)
    sp, sd = at(C, si, rng.uniform(0.2, 1, nb * m * s))
    sh = heading(rng.random(len(si)) * 6.283)
    sl = rng.uniform(0.007, 0.013, len(si))
    X = grow(rng, sp, sd + sh * rng.uniform(0.15, 0.6, (len(si), 1)), sl, 3, droop=0.5)
    c = hue * np.exp(rng.normal(0, 0.22, (len(si), 1)))
    silk = rng.random(len(si)) < 0.25 + 0.35 * tone
    c[silk] = c[silk] * 0.4 + pale * 0.6
    g.ribbon(X, np.array([0.5, 1, 0.7, 0.05])[None] * rng.uniform(0.0018, 0.0032, (len(si), 1)), sh, np.repeat(c[:, None], 4, 1), tr=0.9)


def reed(g, rng, name):
    n, green, plumes, snapped, lo, hi, lean, tone = REED[name]
    wind = unit(np.array([0.9 if lean >= 0 else -0.9, 0.25, 0.0]))
    base, who = clusters(rng, n, 6, 0.24, 0.045)
    H = lo + (hi - lo) * rng.beta(2.2, 1.5, n)
    live = rng.random(n) < green
    snap = (rng.random(n) < snapped) & ~live
    S = 40
    a = rng.random(n) * 6.283
    tl = np.abs(rng.normal(0, 0.055, n)) + np.where(rng.random(n) < 0.12, rng.uniform(0.12, 0.26, n), 0)
    d0 = unit(tilted(heading(a), tl) + np.array([lean, 0, 0]) * rng.uniform(0.2, 1.1, (n, 1)))
    # keep the crown of the clump inside its card
    d0[:, 0] -= base[:, 0] * 0.12
    brk = np.where(snap, (rng.uniform(0.42, 0.85, n) * S).astype(int), -1)
    # broken tops fall across the clump, not out of the card
    bh = heading(rng.random(n) * 6.283) * 0.35 - np.array([0.75, 0, 0]) * np.sign(base[:, :1] + lean * 0.8)
    P = grow(rng, base, d0, H, S, droop=0.03, wander=0.10, wind=wind, windk=rng.uniform(0.0, 0.17, n), power=1.8, brk=brk,
             brk_dir=unit(bh - UP * rng.uniform(0.35, 1.7, (n, 1))))
    for i in np.flatnonzero(brk >= 0):
        P[i, brk[i] + 1:] = P[i, brk[i]] + (P[i, brk[i] + 1:] - P[i, brk[i]]) * rng.uniform(0.35, 0.75)
    ok = within(P, 0.36)
    P, H, live, snap, a, brk = (q[ok] for q in (P, H, live, snap, a, brk))
    n = len(P)
    r0 = rng.uniform(0.0030, 0.0048, n)
    t = np.linspace(0, 1, S + 1)[None]
    R = r0[:, None] * (1 - 0.55 * t)
    culm = np.where(live[:, None], tint(rng, ['#8f9355', '#a19a5f', '#7f8a4c'], n), tint(rng, STRAW + GREY[:2], n))
    gap = rng.uniform(0.10, 0.16, n)
    s = t * H[:, None]
    node = np.abs((s / gap[:, None] + 0.5) % 1 - 0.5) * gap[:, None]
    shade = 1 - 0.45 * np.exp(-(node / 0.010) ** 2)
    sheath = 1 + 0.16 * np.sign(((s / gap[:, None]) % 2) - 1)
    col = culm[:, None] * (shade * sheath)[..., None]
    low = np.exp(-s / 0.22)[..., None]
    col = col * (1 - 0.55 * low) + lin('#5b4a36') * 0.55 * low
    g.of(np.arange(n), True)
    g.tube(P, R, col, tr=0.12, k=7)

    I, TT, AL = [], [], []
    for i in range(n):
        top = brk[i] / S if snap[i] else 1.0
        first = rng.uniform(0.12, 0.42) * (0.7 if live[i] else 1)
        s = np.arange(first * H[i], top * H[i] * 0.985, gap[i])
        keep = rng.random(len(s)) < (0.95 if live[i] else 0.62 if not snap[i] else 0.35)
        s, k = s[keep], np.arange(len(s))[keep]
        I.append(np.full(len(s), i))
        TT.append(s / H[i])
        AL.append(a[i] + 1.3 + k * np.pi + rng.normal(0, 0.45, len(s)))
    I, TT, AL = map(np.concatenate, (I, TT, AL))
    m = len(I)
    lp, ld = at(P, I, TT)
    lv = live[I] & (rng.random(m) > 0.10 + 0.55 * np.exp(-TT * 5))
    h = unit(heading(AL) * 0.75 + wind * rng.uniform(0.2, 1.0, (m, 1)))
    LL = rng.uniform(0.21, 0.40, m) * (0.55 + 0.9 * np.sin(np.clip(TT, 0.08, 1) * 2.6)) * np.where(lv, 1.0, 0.85)
    LL = np.minimum(LL, 0.40)
    W = rng.uniform(0.013, 0.024, m) * np.where(lv, 1.0, 0.62)
    ang = np.where(lv, rng.uniform(0.35, 0.75, m), rng.uniform(0.5, 1.25, m))
    hang = np.where(lv, rng.gamma(2.2, 0.5, m), rng.uniform(1.4, 5.0, m))
    Sg = 14
    kink = np.where(rng.random(m) < np.where(lv, 0.10, 0.34), rng.integers(4, 11, m), -1)
    Q = grow(rng, lp, ld * np.cos(ang)[:, None] + h * np.sin(ang)[:, None], LL, Sg, droop=hang, wander=np.where(lv, 0.35, 0.95), wind=wind,
             windk=rng.uniform(0.1, 0.9, m), brk=kink, brk_dir=unit(h * 0.4 - UP + rng.normal(0, 0.3, (m, 3))))
    gl = tint(rng, ['#7b8a52', '#8b965a', '#9fa168', '#6d7e4a'], m, 0.14)
    dl = tint(rng, STRAW + GREY[:2], m, 0.16)
    reach = np.where(lv, rng.beta(1.3, 4.5, m) * 1.1, 1.3)
    c = dieback(rng, np.where(lv[:, None], gl, dl), dl, Sg, reach)
    tw = rng.normal(0, 1, (m, 1)) * np.where(lv, 0.5, 1.9)[:, None] * np.linspace(0, 1, Sg + 1)[None] + rng.normal(0, 0.3, (m, 1))
    g.of(I)
    g.ribbon(Q, taper(Sg, m, 0.7, rng.uniform(0.18, 0.34, m), 1.35) * W[:, None], h, c, tr=np.where(lv, 0.8, 0.65), roll=tw,
             fold=rng.uniform(0.15, 0.6, m), wave=np.where(lv, 0.05, 0.25))

    for i in np.flatnonzero(~snap & (H > lo + 0.25 * (hi - lo))):
        if rng.random() < plumes / 0.75:
            p, d = at(P, np.array([i]), np.array([0.999]))
            g.of(i)
            plume(g, rng, p[0], d[0], rng.uniform(0.17, 0.29), wind, np.clip(tone + rng.normal(0, 0.18), 0, 1))
    g.of(None)
    litter(g, rng, 150, 0.30, 0.42)
    k = 46
    b, _ = clusters(rng, k, 8, 0.33, 0.04)
    h = heading(rng.random(k) * 6.283)
    Q = grow(rng, b, tilted(h, rng.uniform(0.05, 0.5, k)), rng.uniform(0.14, 0.55, k), 10, droop=rng.gamma(1.5, 0.5, k), wander=0.3)
    c = dieback(rng, tint(rng, ['#71853f', '#8a9850'], k), tint(rng, STRAW, k), 10, rng.beta(1.2, 4, k))
    g.ribbon(Q, taper(10, k, 0.8, 0.25, 1.3) * rng.uniform(0.007, 0.014, (k, 1)), h, c, roll=rng.normal(0, 0.6, (k, 1)))


def litter(g, rng, n, spread, reach):
    """Fallen blades and splinters lying against the base."""
    b = np.c_[rng.normal(0, spread * 0.75, n), rng.normal(0, 0.13, n), rng.gamma(1.4, 0.035, n)]
    b[:, 0] = np.clip(b[:, 0], -spread * 1.15, spread * 1.15)
    h = heading(rng.random(n) * 6.283)
    Q = grow(rng, b, tilted(h, rng.uniform(0.8, 1.9, n)), rng.uniform(0.08, 0.34, n) * reach / 0.42, 9, droop=rng.uniform(0.6, 3, n), wander=1.0)
    c = tint(rng, STRAW + GREY, n, 0.2)
    g.ribbon(Q, taper(9, n, 0.8, 0.3, 1.5) * rng.uniform(0.004, 0.013, (n, 1)), h, np.repeat(c[:, None], 10, 1), tr=0.4, roll=rng.normal(0, 1.0, (n, 1)), wave=0.3)


# ── Typha ────────────────────────────────────────────────────────────────────
def bulrush(g, rng, name):
    old = name.endswith('b')
    ns = 21 if not old else 18
    base, _ = clusters(rng, ns, 6, 0.19, 0.045)
    wind = np.array([0.95 if not old else -0.95, 0.3, 0])
    B, H, LL, W, A, LV = [], [], [], [], [], []
    for i in range(ns):
        fan = rng.random() * 3.14
        k = int(rng.integers(6, 11))
        for j in range(k):
            side = 1 if j % 2 else -1
            out = (j // 2 + rng.random() * 0.6) / (k / 2)
            B.append(base[i] + np.r_[heading(np.array(fan)) [:2] * side * out * 0.014, 0])
            H.append(heading(np.array(fan + (0 if side > 0 else np.pi) + rng.normal(0, 0.3))))
            A.append(0.03 + out * rng.uniform(0.05, 0.20))
            LL.append(rng.uniform(1.15, 1.85) * (1 - 0.30 * out) * (0.93 if old else 1))
            W.append(rng.uniform(0.010, 0.019))
            LV.append(rng.random() > (0.62 if old else 0.25) + 0.25 * out)
    B, H, LL, W, A, LV = map(np.array, (B, H, LL, W, A, LV))
    m, S = len(B), 34
    kink = np.where(rng.random(m) < np.where(LV, 0.14, 0.62), (rng.uniform(0.28, 0.9, m) * S).astype(int), -1)
    P = grow(rng, B, tilted(H, A), LL, S, droop=np.where(LV, rng.gamma(1.8, 0.16, m), rng.uniform(0.3, 1.5, m)), wander=np.where(LV, 0.14, 0.4),
             wind=wind, windk=rng.uniform(0.0, 0.30, m), power=2.4, brk=kink, brk_dir=unit(H * 0.45 + wind * 0.35 - UP * rng.uniform(0.2, 1.8, (m, 1))))
    live = tint(rng, ['#7b8a5c', '#8a9562', '#98a270', '#6c7d52'], m)
    dead = tint(rng, STRAW + GREY[:1], m, 0.16)
    c = dieback(rng, np.where(LV[:, None], live, dead), dead, S, np.where(LV, rng.beta(1.6, 4, m) * 0.9, 1.3), 0.12)
    z = np.exp(-P[..., 2:3] / 0.16)
    c = c * (1 - 0.6 * z) + lin('#7a6748') * 0.6 * z
    tw = np.cumsum(rng.normal(0, 0.16, (m, S + 1)), 1) + np.linspace(0, 1, S + 1)[None] * rng.normal(0, 1.4, (m, 1))
    g.ribbon(P, taper(S, m, 0.9, 0.2, 2.6) * W[:, None], H, c, tr=np.where(LV, 0.6, 0.5), roll=tw, fold=rng.uniform(0.1, 0.5, m), wave=np.where(LV, 0, 0.12))

    nh = 7 if not old else 8
    b, _ = clusters(rng, nh, 5, 0.15, 0.04)
    Hh = rng.uniform(1.25, 2.0, nh) * (0.95 if old else 1)
    a = heading(rng.random(nh) * 6.283)
    snap = np.where(rng.random(nh) < (0.35 if old else 0.12), (rng.uniform(0.5, 0.75, nh) * 30).astype(int), -1)
    P = grow(rng, b, tilted(a, np.abs(rng.normal(0, 0.07, nh))), Hh, 30, droop=0.02, wander=0.06, wind=wind, windk=rng.uniform(0, 0.16, nh),
             brk=snap, brk_dir=unit(a * 0.7 - UP * 0.8))
    P = P[within(P, 0.29)]
    nh = len(P)
    c = np.where((rng.random(nh) < 0.4)[:, None], tint(rng, ['#8f9258', '#a39c62'], nh), tint(rng, STRAW, nh))
    g.of(np.arange(nh) + 1000, True)
    g.tube(P, np.linspace(0.0042, 0.0028, 31)[None], np.repeat(c[:, None], 31, 1), k=7)
    for i in range(nh):
        p, d = at(P, np.array([i]), np.array([0.999]))
        g.of(i + 1000)
        cig = rng.uniform(0.13, 0.21)
        rad = rng.uniform(0.0095, 0.0135)
        burst = rng.random() < (0.5 if old else 0.15)
        n = 26
        ax = grow(rng, p, d, cig, n - 1, wander=0.12, wind=wind, windk=0.12)
        u = np.linspace(0, 1, n)
        prof = np.clip(np.minimum(u / 0.05, (1 - u) / 0.05), 0, 1) ** 0.5 * (1 - 0.12 * u) * (1 + 0.035 * np.sin(u * 19 + i) + rng.normal(0, 0.012, n))
        brown = tint(rng, ['#5a4230', '#6b4f38', '#4b3728'], 1)[0] * (1.35 if old else 1)
        col = brown[None] * np.exp(rng.normal(0, 0.05, (n, 1)))
        c0, hw = rng.uniform(0.2, 0.8), rng.uniform(0.15, 0.32)
        if burst:
            open_ = np.exp(-((u - c0) / hw) ** 4)[:, None]
            col = col * (1 - open_) + lin('#a58f6e') * open_
        g.tube(ax, (rad * prof + 0.0015)[None], col[None], k=14)
        q, e = ax[:, -1], unit(ax[:, -1] - ax[:, -2])
        sp = grow(rng, q, e, rng.uniform(0.05, 0.13), 8, droop=0.2, wander=0.3)
        g.tube(sp, np.linspace(0.0022, 0.0009, 9)[None], np.repeat(tint(rng, STRAW, 1)[:, None], 9, 1), k=5)
        # velvet: short bristles, and torn seed fluff on spent heads
        nf = 4200 if burst else 2200
        u0 = rng.random(nf)
        fp, fd = at(ax, np.zeros(nf, int), u0)
        fh = heading(rng.random(nf) * 6.283)
        L = np.full(nf, 0.0032)
        cf = brown[None] * np.exp(rng.normal(0.15, 0.25, (nf, 1)))
        if burst:
            u0 = np.where(rng.random(nf) < 0.75, c0 + rng.uniform(-1, 1, nf) * hw * 1.05, u0).clip(0, 1)
            fp, fd = at(ax, np.zeros(nf, int), u0)
            torn = np.abs(u0 - c0) < hw * rng.uniform(0.8, 1.1, nf)
            L = np.where(torn, rng.gamma(3.0, 0.0048, nf) + 0.004, L)
            cf[torn] = tint(rng, ['#bba98a', '#cfc2a6', '#a8936f'], int(torn.sum()))
        F = grow(rng, fp + fh * rad * 0.85, fh + fd * rng.normal(0.2, 0.7, (nf, 1)), L, 3, droop=0.9, wander=1.2, wind=wind, windk=0.9)
        g.ribbon(F, np.repeat(np.array([[1, 0.9, 0.7, 0.3]]) * (0.0021 if burst else 0.0013), nf, 0), fh, np.repeat(cf[:, None], 4, 1), tr=0.5 if burst else 0.1)
    g.of(None)
    litter(g, rng, 120, 0.24, 0.42)


# ── Restionaceae ─────────────────────────────────────────────────────────────
WIRE = ['#828d58', '#949862', '#74824c', '#a29f6c', '#7a885e']


def restio_stems(rng, half, n, k, spread, tight, lo, hi, open_, wind, windk, S=22, fallen=0.05, droop=(0.15, 0.8), lean=0.12, power=1.6):
    base, who = clusters(rng, n, k, spread, tight)
    ctr = np.array([base[who == j].mean(0) if (who == j).any() else np.zeros(3) for j in range(k)])[who]
    out = base - ctr * 0.65 + rng.normal(0, tight * 0.5, (n, 3)) * [1, 1, 0]
    h = unit(out * [1, 1, 0] + 1e-6)
    edge = np.clip(np.linalg.norm(out, axis=1) / (tight * 2.4), 0, 1)
    ang = edge * open_ * rng.uniform(0.35, 1.15, n) + np.abs(rng.normal(0, 0.05, n))
    down = rng.random(n) < fallen
    ang = np.where(down, rng.uniform(0.9, 1.35, n), ang)
    L = lo + (hi - lo) * rng.beta(2.4, 1.4, n) * (1 - 0.25 * edge) * rng.uniform(0.72, 1.06, k)[who]
    tuft = rng.normal(0, lean, (k, 3)) * [1, 1, 0]
    P = grow(rng, base, tilted(h, ang) + tuft[who], L, S, droop=rng.uniform(*droop, n), wander=0.14, wind=wind, windk=windk * rng.uniform(0.3, 1.3, n), power=power)
    ok = within(P, half)
    return P[ok], L[ok], h[ok], down[ok]


def restio(g, rng, name):
    wind = np.array([0.95, 0.2, 0])
    S = 22
    t = np.linspace(0, 1, S + 1)[None]
    if name.endswith('thatch'):
        P, L, h, down = restio_stems(rng, 0.46, 620, 9, 0.155, 0.028, 0.36, 1.0, 0.30, wind, 0.75, fallen=0.035, droop=(0.1, 1.9), lean=0.20, power=3.0)
        n = len(P)
        dead = (rng.random(n) < 0.22) | down
        c = np.where(dead[:, None], tint(rng, STRAW + GREY, n, 0.15), tint(rng, WIRE, n, 0.15))
        s = t * L[:, None]
        gap = rng.uniform(0.09, 0.15, n)[:, None]
        band = np.exp(-(((s / gap) % 1) * gap / 0.016) ** 2)[..., None]
        col = c[:, None] * (1 - band * 0.8) + lin('#7a5736') * band * 0.8
        g.of(np.arange(n), True)
        g.tube(P, 0.00125 * (1.1 - 0.45 * t), col, tr=0.25, k=5)
        f = np.flatnonzero((L > 0.62) & (rng.random(n) < 0.7) & ~down)
        m = 14
        i = np.repeat(f, m)
        u = 1 - rng.random(len(i)) ** 1.4 * 0.16
        p, d = at(P, i, u)
        sh = heading(rng.random(len(i)) * 6.283)
        ln = rng.uniform(0.010, 0.022, len(i))
        Q = grow(rng, p, d + sh * 0.7 + wind * 0.3, ln, 5, droop=1.6, wander=0.3)
        cc = tint(rng, ['#8d6a42', '#a5824e', '#75553a', '#bd9d66'], len(i), 0.2)
        g.of(i)
        g.ribbon(Q, np.array([[0.3, 0.8, 1, 0.9, 0.6, 0.05]]) * rng.uniform(0.0038, 0.0066, (len(i), 1)), sh, np.repeat(cc[:, None], 6, 1), tr=0.35, fold=0.6)
    elif name.endswith('elegia'):
        P, L, h, down = restio_stems(rng, 0.33, 135, 6, 0.12, 0.040, 0.38, 0.96, 0.30, wind, 0.30, fallen=0.02, droop=(0.05, 0.5), lean=0.16)
        n = len(P)
        dead = (rng.random(n) < 0.18) | down
        c = np.where(dead[:, None], tint(rng, STRAW, n, 0.15), tint(rng, WIRE[:3], n, 0.12))
        g.of(np.arange(n), True)
        g.tube(P, 0.0019 * (1.1 - 0.6 * t), np.repeat(c[:, None], S + 1, 1), tr=0.2, k=5)
        I, U = [], []
        for i in range(n):
            s = np.arange(rng.uniform(0.10, 0.2), L[i] * 0.99, rng.uniform(0.062, 0.095))
            I.append(np.full(len(s), i))
            U.append(s / L[i])
        I, U = np.concatenate(I), np.concatenate(U)
        m = 30
        i, u = np.repeat(I, m), np.repeat(U, m)
        p, d = at(P, i, u)
        sh = heading(rng.random(len(i)) * 6.283)
        full = np.repeat(rng.uniform(0.35, 1.1, len(I)), m)
        ln = rng.uniform(0.055, 0.125, len(i)) * (1.12 - 0.78 * u) * full
        Q = grow(rng, p, d + sh * rng.uniform(0.5, 1.1, (len(i), 1)), ln, 7, droop=rng.uniform(-0.6, 1.8, len(i)), wander=0.4, wind=wind, windk=0.6)
        cc = np.where(dead[i][:, None], tint(rng, STRAW, len(i), 0.18), tint(rng, ['#8b9a58', '#a0aa68', '#7a8c50'], len(i), 0.18))
        g.of(i)
        g.ribbon(Q, np.linspace(1, 0.45, 8)[None] * np.full((len(i), 1), 0.0016), sh, np.repeat(cc[:, None], 8, 1), tr=0.75)
        p, d = at(P, I, U)
        b = np.repeat(np.arange(len(I)), 3)
        sh = heading(rng.random(len(b)) * 6.283)
        Q = grow(rng, p[b], d[b] + sh * 0.35, rng.uniform(0.014, 0.026, len(b)), 4)
        g.of(I[b])
        g.ribbon(Q, np.array([[0.8, 1, 0.9, 0.6, 0.05]]) * 0.0062, sh, np.repeat(tint(rng, ['#6b4a2c', '#8a673f', '#a58558'], len(b), 0.15)[:, None], 5, 1), tr=0.4)
    else:
        P, L, h, down = restio_stems(rng, 0.42, 350, 7, 0.15, 0.042, 0.28, 0.62, 0.72, wind, 0.45, fallen=0.08, droop=(0.0, 0.7))
        n = len(P)
        dead = (rng.random(n) < 0.26) | down
        pal = np.where(dead[:, None], tint(rng, STRAW + GREY, n, 0.16), tint(rng, ['#6b7a48', '#7d8850', '#8f9362', '#59693f'], n, 0.16))
        g.tube(P, 0.0014 * (1.1 - 0.4 * t), np.repeat(pal[:, None], S + 1, 1), tr=0.2, k=5)
        par, col, ln = P, pal, L
        for lev, (m, r) in enumerate(((5, 0.0011), (3, 0.0009))):
            i = np.repeat(np.arange(len(par)), m)
            u = rng.uniform(0.35 if lev == 0 else 0.15, 0.98, len(i))
            p, d = at(par, i, u)
            sh = heading(rng.random(len(i)) * 6.283)
            l2 = rng.uniform(0.07, 0.20, len(i)) * (0.62 if lev else 1)
            Q = grow(rng, p, d + sh * rng.uniform(0.2, 0.65, (len(i), 1)), l2, 10, droop=rng.uniform(-0.6, 0.9, len(i)), wander=0.55, wind=wind, windk=0.35)
            c = col[i] * np.exp(rng.normal(0, 0.12, (len(i), 1)))
            g.tube(Q, np.linspace(r, r * 0.6, 11)[None], np.repeat(c[:, None], 11, 1), tr=0.3, k=4)
            tip = rng.random(len(i)) < (0.12 if lev == 0 else 0.30)
            e, ed = Q[tip, -1], unit(Q[tip, -1] - Q[tip, -2])
            k = len(e)
            X = grow(rng, e, ed, rng.uniform(0.006, 0.012, k), 3)
            g.ribbon(X, np.array([[0.6, 1, 0.8, 0.05]]) * 0.0040, sh[tip], np.repeat(tint(rng, ['#8a6338', '#6b4a2c', '#a98a55'], k, 0.18)[:, None], 4, 1), tr=0.4)
            par, col = Q, c
    g.of(None)
    k = 190
    b, _ = clusters(rng, k, 5, 0.13, 0.05)
    h = heading(rng.random(k) * 6.283)
    Q = grow(rng, b, tilted(h, rng.uniform(0.2, 1.35, k)), rng.uniform(0.08, 0.32, k), 10, droop=rng.uniform(0.1, 1.6, k), wander=0.6)
    g.ribbon(Q, np.linspace(1, 0.3, 11)[None] * rng.uniform(0.0016, 0.0032, (k, 1)), h, np.repeat(tint(rng, STRAW + GREY, k, 0.2)[:, None], 11, 1), tr=0.4)


# ── Grasses ──────────────────────────────────────────────────────────────────
def tussock(g, rng, name):
    b_ = name.endswith('b')
    wind = np.array([0.95 if not b_ else -0.9, 0.25, 0])
    for part, n, lo, hi, pal, w in (
        ('dead', 420, 0.12, 0.42, STRAW + GREY, (0.0022, 0.0040)),
        ('live', 620, 0.20, 0.60, ['#66793a', '#7d8c46', '#93994f', '#566a34'] if not b_ else ['#8b8f58', '#a59c62', '#74804a', '#bda86e'], (0.0020, 0.0044)),
    ):
        base, who = clusters(rng, n, 7, 0.17 if not b_ else 0.12, 0.030)
        h = unit(base * [1.0, 1, 0] * 0.8 + rng.normal(0, 0.11, (n, 3)) * [1, 1, 0])
        lean = rng.beta(1.6, 1.9, n)
        L = (lo + (hi - lo) * rng.beta(2.0, 2.0, n)) * np.repeat(rng.uniform(0.75, 1.12, 7)[None], n, 0)[np.arange(n), who]
        S = 16
        dr = rng.gamma(2.2, 0.55, n) * (1.0 if part == 'live' else 1.5)
        kink = np.where(rng.random(n) < (0.05 if part == 'live' else 0.25), rng.integers(4, 13, n), -1)
        P = grow(rng, base, tilted(h, lean * (0.95 if part == 'live' else 1.35)), L, S, droop=dr, wander=0.30, wind=wind, windk=rng.uniform(0.1, 0.9, n), power=1.3,
                 brk=kink, brk_dir=unit(h * 0.6 - UP * rng.uniform(0.3, 1.2, (n, 1))))
        lv, dd = tint(rng, pal, n, 0.15), tint(rng, STRAW, n, 0.15)
        c = dieback(rng, lv, dd, S, rng.beta(1.3, 2.6, n) if part == 'live' else np.full(n, 1.3))
        z = np.exp(-P[..., 2:3] / 0.05) * 0.6
        c = c * (1 - z) + lin('#a59a68') * z
        g.ribbon(P, taper(S, n, 0.85, 0.2, 1.5) * rng.uniform(*w, (n, 1)), h, c, tr=0.75, roll=np.cumsum(rng.normal(0, 0.18, (n, S + 1)), 1), fold=rng.uniform(0.2, 0.9, n))
    # flowering culms
    n = 42 if not b_ else 60
    base, _ = clusters(rng, n, 6, 0.13, 0.035)
    h = unit(base * [1, 1, 0] + rng.normal(0, 0.09, (n, 3)) * [1, 1, 0])
    L = rng.uniform(0.42, 0.78, n)
    S = 20
    P = grow(rng, base, tilted(h, np.abs(rng.normal(0, 0.30, n))), L, S, droop=rng.uniform(0.1, 0.7, n), wander=0.16, wind=wind, windk=rng.uniform(0.1, 0.6, n) * (3.0 if b_ else 1), power=1.8)
    P = P[within(P, 0.47)]
    n = len(P)
    c = tint(rng, ['#b7a56d', '#a59659', '#c9b888', '#8f8a50'], n)
    g.of(np.arange(n), True)
    g.tube(P, np.linspace(0.0012, 0.0006, S + 1)[None], np.repeat(c[:, None], S + 1, 1), tr=0.3, k=5)
    if not b_:
        m = 15
        i = np.repeat(np.arange(n), m)
        u = rng.uniform(0.66, 1.0, len(i))
        p, d = at(P, i, u)
        sh = heading(rng.random(len(i)) * 6.283)
        ln = rng.uniform(0.03, 0.095, len(i)) * (1.25 - 0.9 * (u - 0.66) / 0.34)
        B = grow(rng, p, d + sh * 0.7, ln, 8, droop=rng.uniform(0.2, 1.6, len(i)), wander=0.4, wind=wind, windk=0.8)
        g.of(i)
        g.ribbon(B, np.full((len(i), 9), 0.0009), sh, np.repeat(c[i][:, None], 9, 1), tr=0.6)
        q = 9
        j = np.repeat(np.arange(len(i)), q)
        p, d = at(B, j, rng.uniform(0.25, 1, len(j)))
        w, stem = 0.0024, i[j]
    else:
        q = 44
        j = np.repeat(np.arange(n), q)
        p, d = at(P, j, 1 - rng.random(len(j)) * rng.uniform(0.11, 0.20, n)[j])
        w, stem = 0.0030, j
    sh = heading(rng.random(len(j)) * 6.283)
    X = grow(rng, p, d + sh * 0.5 + wind * 0.3, rng.uniform(0.005, 0.010, len(j)), 3, droop=1.0)
    cc = tint(rng, ['#c4ab78', '#a98a5c', '#8b6b4a', '#d8c79c'] if not b_ else ['#d9ccaa', '#c2ab7c', '#b1986c'], len(j), 0.2)
    g.of(stem)
    g.ribbon(X, np.array([[0.5, 1, 0.8, 0.05]]) * w * rng.uniform(0.7, 1.2, (len(j), 1)), sh, np.repeat(cc[:, None], 4, 1), tr=0.85)
    if b_:
        X = grow(rng, p[::2], d[::2] + sh[::2] * 0.45 + wind * 0.25, rng.uniform(0.012, 0.026, len(j[::2])), 3)
        g.of(stem[::2])
        g.ribbon(X, np.array([[0.7, 0.7, 0.6, 0.3]]) * np.full((len(X), 1), 0.0008), sh[::2], np.broadcast_to(lin('#e2d8bb'), (len(X), 4, 3)), tr=0.9)


# ── Shrubs ───────────────────────────────────────────────────────────────────
def branch_out(g, rng, tips, root_spread, bark, levels=(8, 34), r=(0.0085, 0.0048, 0.0026), sag=0.10):
    """Join tips down to a crown through nested cluster centres; returns the terminal twigs, tip last."""
    from scipy.cluster.vq import kmeans2
    lvl = [tips]
    par = []
    for k in reversed(levels):
        c, lab = kmeans2(lvl[-1], k, seed=int(rng.integers(1 << 30)), minit='++')
        used = np.unique(lab)
        remap = np.zeros(k, int)
        remap[used] = np.arange(len(used))
        depth = 0.60 if k == levels[-1] else 0.52
        c = c[used] * [depth + 0.08, depth + 0.08, depth] + rng.normal(0, 0.016, (len(used), 3))
        lvl.append(c)
        par.append(remap[lab])
    root = np.c_[rng.normal(0, root_spread, (len(lvl[-1]), 2)), np.full(len(lvl[-1]), -0.01)]
    lvl.append(root)
    par.append(np.arange(len(lvl[-2])))
    twigs = None
    for i in range(len(lvl) - 1):
        a, b = lvl[i + 1][par[i]], lvl[i]
        m, S = len(b), 12
        t = np.linspace(0, 1, S + 1)[None, :, None]
        span = np.linalg.norm(b - a, axis=1)[:, None]
        up = a + (b - a) * [0.75, 0.75, 0.25] + rng.normal(0, 0.10, (m, 3)) * span
        c2 = b - UP * span * 0.35 + rng.normal(0, 0.07, (m, 3)) * span
        P = (1 - t) ** 3 * a[:, None] + 3 * (1 - t) ** 2 * t * up[:, None] + 3 * (1 - t) * t ** 2 * c2[:, None] + t ** 3 * b[:, None]
        if twigs is None:
            twigs = P
        R = np.linspace(r[len(lvl) - 2 - i], r[len(lvl) - 2 - i] * 0.62, S + 1)[None] * rng.uniform(0.75, 1.2, (m, 1))
        g.tube(P, R, np.repeat(tint(rng, bark, m)[:, None], S + 1, 1), tr=0.0, k=7)
    return twigs


def crowns(rng, n, lobes):
    """Shoot positions over a few unequal foliage lobes (x, y, z, radius), so the outline breaks."""
    lobes = np.array(lobes)
    w = lobes[:, 3] ** 2
    c = lobes[rng.choice(len(lobes), n, p=w / w.sum())]
    d = unit(rng.normal(0, 1, (n, 3)) + [0, -0.25, 0.45])
    p = c[:, :3] + d * c[:, 3:] * rng.uniform(0.55, 1.12, (n, 1)) * [1.0, 1.0, 0.85]
    p[:, 2] = np.maximum(p[:, 2], 0.07)
    return p


def leucadendron(g, rng):
    """Upright shoots with leaves pressed up the stem; bracts ring a small cone at each tip."""
    n = 195
    x, y, z = crowns(rng, n, [(-0.23, 0.0, 0.36, 0.15), (-0.07, 0.08, 0.60, 0.14), (0.11, -0.05, 0.50, 0.15), (0.26, 0.04, 0.31, 0.13), (0.02, -0.14, 0.33, 0.13), (-0.30, -0.06, 0.18, 0.09), (-0.12, -0.16, 0.16, 0.10), (0.16, -0.15, 0.17, 0.11), (0.33, -0.05, 0.14, 0.07)]).T
    tw = branch_out(g, rng, np.c_[x, y, z], 0.035, ['#6e5a48', '#86705a', '#5b4a3d'])
    d = unit(tw[:, -1] - tw[:, -3])
    L = rng.uniform(0.11, 0.23, n)
    side = unit(np.c_[x * 1.2, y, np.full(n, 0.30)])
    sh = grow(rng, tw[:, -1], d * 0.5 + side * 0.7, L, 10, droop=-0.5, wander=0.2, wind=np.array([1, 0, 0]), windk=0.12)
    stem = tint(rng, ['#8c8a50', '#9a6f4c', '#7d7f4a'], n)
    g.tube(sh, np.linspace(0.0026, 0.0018, 11)[None], np.repeat(stem[:, None], 11, 1), k=6)
    bloom = (rng.random(n) < 0.46) & (z > 0.24)
    # leaves along shoot and upper twig
    for P, m, lo in ((sh, 30, 0.0), (tw, 16, 0.42)):
        i = np.repeat(np.arange(n), m)
        k = np.tile(np.arange(m), n)
        u = np.clip(lo + (1 - lo) * (k + rng.random(len(i))) / m, 0, 0.995)
        keep = rng.random(len(i)) < (0.97 if P is sh else 0.35 + 0.5 * u)
        i, k, u = i[keep], k[keep], u[keep]
        p, dd = at(P, i, u)
        h = heading(k * 2.3999 + i * 1.7 + rng.normal(0, 0.2, len(i)))
        open_ = rng.uniform(0.45, 0.95, len(i)) + (0.35 if P is tw else 0)
        ln = rng.uniform(0.034, 0.058, len(i)) * (0.75 + 0.35 * np.sin(u * 3.1))
        Q = grow(rng, p, dd * np.cos(open_)[:, None] + h * np.sin(open_)[:, None], ln, 6, droop=np.where(P is tw, 0.8, -0.35) * np.ones(len(i)), wander=0.2)
        gl = tint(rng, ['#7d8c52', '#8c985a', '#6d7f48', '#98a064'], len(i), 0.13)
        old = tint(rng, ['#8e7d4c', '#a3683f', '#7b6a45'], len(i), 0.15)
        reach = np.where(rng.random(len(i)) < (0.05 if P is sh else 0.28), 1.3, rng.beta(1, 9, len(i)))
        c = dieback(rng, gl, old, 6, reach, 0.1)
        g.ribbon(Q, np.array([[0.35, 0.75, 1, 1, 0.85, 0.5, 0.04]]) * rng.uniform(0.0085, 0.0140, (len(i), 1)), h, c, tr=0.55, roll=rng.normal(0, 0.25, (len(i), 1)), fold=0.35)
    b = np.flatnonzero(bloom)
    for ring, (m, ln, wd, op) in enumerate(((10, 0.066, 0.0180, 0.72), (8, 0.052, 0.0170, 0.42), (6, 0.036, 0.013, 0.18))):
        i = np.repeat(b, m)
        k = np.tile(np.arange(m), len(b))
        p, dd = at(sh, i, np.full(len(i), 0.94 + ring * 0.028))
        h = heading(k * 6.283 / m + ring * 0.5 + i * 1.3 + rng.normal(0, 0.14, len(i)))
        o = op * rng.uniform(0.7, 1.35, len(b))[np.repeat(np.arange(len(b)), m)] * rng.uniform(0.85, 1.15, len(i))
        Q = grow(rng, p, dd * np.cos(o)[:, None] + h * np.sin(o)[:, None], ln * rng.uniform(0.8, 1.15, len(i)), 7, droop=rng.uniform(-0.8, 0.5, len(i)))
        base = tint(rng, ['#c6c25a', '#d3cb6c', '#b4b852', '#ddd58a'], len(b), 0.08)[np.repeat(np.arange(len(b)), m)] * np.exp(rng.normal(0, 0.06, (len(i), 1)))
        tipc = tint(rng, ['#a9ac4c', '#b99a4e', '#9aa548'], len(i), 0.1)
        c = dieback(rng, base, tipc, 7, rng.beta(1.5, 5, len(i)), 0.25)
        g.ribbon(Q, np.array([[0.4, 0.75, 0.95, 1, 0.95, 0.78, 0.45, 0.05]]) * wd * rng.uniform(0.85, 1.1, (len(i), 1)), h, c, tr=0.8, fold=0.4, K=5)
    p, dd = at(sh, b, np.full(len(b), 0.99))
    c = grow(rng, p, dd, 0.017, 6)
    g.tube(c, np.array([[0.003, 0.0055, 0.0066, 0.0064, 0.0052, 0.003, 0.0006]]), np.repeat(tint(rng, ['#8d8a3c', '#a6a04a'], len(b))[:, None], 7, 1), k=9)
    litter(g, rng, 60, 0.20, 0.2)


def pincushion(g, rng):
    """Sprawling grey-green mound, bare inside, with a handful of open heads."""
    n = 178
    tips = crowns(rng, n, [(-0.18, 0.02, 0.47, 0.15), (0.06, 0.06, 0.55, 0.13), (0.22, -0.04, 0.33, 0.15), (-0.31, -0.03, 0.22, 0.12), (0.00, -0.14, 0.29, 0.13), (0.34, 0.04, 0.16, 0.09), (-0.15, -0.16, 0.13, 0.10), (0.15, -0.17, 0.14, 0.09)])
    x, y, z = tips.T
    tw = branch_out(g, rng, tips, 0.04, ['#7b6a5a', '#96836f', '#64564a'], r=(0.0105, 0.006, 0.0034))
    d = unit(tw[:, -1] - tw[:, -3])
    side = unit(np.c_[x * 1.8, y * 1.4, np.full(n, 0.30)])
    sh = grow(rng, tw[:, -1], d * 0.4 + side * 0.8, rng.uniform(0.10, 0.20, n), 10, droop=-0.35, wander=0.25)
    g.tube(sh, np.linspace(0.0034, 0.0025, 11)[None], np.repeat(tint(rng, ['#9a8f66', '#a0846a'], n)[:, None], 11, 1), k=6)
    for P, m, lo in ((sh, 21, 0.0), (tw, 12, 0.5)):
        i = np.repeat(np.arange(n), m)
        k = np.tile(np.arange(m), n)
        u = np.clip(lo + (1 - lo) * (k + rng.random(len(i))) / m, 0, 0.99)
        keep = rng.random(len(i)) < (0.97 if P is sh else 0.30 + 0.5 * u)
        i, k, u = i[keep], k[keep], u[keep]
        p, dd = at(P, i, u)
        h = heading(k * 2.3999 + i * 2.1 + rng.normal(0, 0.25, len(i)))
        o = rng.uniform(0.65, 1.2, len(i))
        ln = rng.uniform(0.045, 0.072, len(i)) * (0.8 + 0.3 * np.sin(u * 3.0))
        Q = grow(rng, p, dd * np.cos(o)[:, None] + h * np.sin(o)[:, None], ln, 8, droop=rng.uniform(-0.9, 0.5, len(i)), wander=0.2)
        gl = tint(rng, ['#84956c', '#95a37c', '#73865e', '#a3ae88'], len(i), 0.12)
        old = tint(rng, ['#9a7f4f', '#8a5d3e', '#b49a62'], len(i), 0.15)
        reach = np.where(rng.random(len(i)) < (0.03 if P is sh else 0.25), 1.3, rng.beta(1, 12, len(i)))
        c = dieback(rng, gl, old, 8, reach, 0.07)
        g.ribbon(Q, np.array([[0.30, 0.42, 0.60, 0.80, 0.96, 1.0, 0.92, 0.62, 0.22]]) * rng.uniform(0.014, 0.022, (len(i), 1)), h, c, tr=0.45, roll=rng.normal(0, 0.3, (len(i), 1)), fold=0.28, K=5, wave=0.08)
    # heads on shoots that face the viewer or the sky, unevenly spread
    score = -y * 1.3 + z * 0.9 + rng.normal(0, 0.22, n)
    b = []
    for i in np.argsort(-score):
        if all(np.linalg.norm(sh[i, -1, [0, 2]] - sh[j, -1, [0, 2]]) > 0.13 for j in b):
            b.append(i)
        if len(b) == 7:
            break
    for q, i in enumerate(b):
        c0, ax = sh[i, -1], unit(sh[i, -1] - sh[i, -3])
        age = [1.0, 0.95, 0.35, 1.0, 0.6, 1.0, 0.2][q]
        m = 230
        k = np.arange(m) + 0.5
        ct = 1 - 1.28 * k / m
        th = k * 2.39996
        A = unit(np.cross(ax, [0.31, 0.9, 0.2]))
        B = np.cross(ax, A)
        rad = (A * np.cos(th)[:, None] + B * np.sin(th)[:, None])
        dr = rad * np.sqrt(1 - ct ** 2)[:, None] + ax * ct[:, None]
        ln = (0.012 + 0.036 * age) * rng.uniform(0.85, 1.12, m)
        curl = -1.5 * age
        o0 = c0 + ax * 0.008 + dr * 0.009
        S = 8
        P = np.empty((m, S + 1, 3))
        P[:, 0] = o0
        dirn = dr.copy()
        for s in range(S):
            dirn = unit(dirn - ax * curl * 0.9 / S * (1 if age > 0.4 else 0.4) + rng.normal(0, 0.03, (m, 3)))
            P[:, s + 1] = P[:, s] + dirn * (ln / S)[:, None]
        hot = tint(rng, ['#d9692a', '#e07b34', '#c9561f'], m, 0.09)
        yel = tint(rng, ['#e2a04a', '#d98a3c'], m, 0.08)
        t = np.linspace(0, 1, S + 1)[None, :, None]
        col = hot[:, None] * (1 - t * 0.35) + yel[:, None] * t * 0.35
        g.tube(P, np.linspace(0.00105, 0.0008, S + 1)[None], col, tr=0.5, k=5)
        e = grow(rng, P[:, -1], P[:, -1] - P[:, -2], 0.0042, 3)
        g.tube(e, np.array([[0.0008, 0.0017, 0.0015, 0.0003]]), np.repeat(tint(rng, ['#e6b45c', '#eac87c', '#d99a48'], m, 0.1)[:, None], 4, 1), tr=0.3, k=5)
        # woolly centre of rolled perianths
        w = 160
        dr = unit(rng.normal(0, 1, (w, 3)) + ax * 0.6)
        X = grow(rng, c0 + dr * 0.006, dr, rng.uniform(0.010, 0.019, w), 4, wander=2.2)
        g.ribbon(X, np.full((w, 5), 0.0024), heading(rng.random(w) * 6.28), np.repeat(tint(rng, ['#c96a3a', '#d98d58', '#b5502c'], w, 0.15)[:, None], 5, 1), tr=0.6)
    litter(g, rng, 60, 0.24, 0.22)


# ── Broad-leaf cover ─────────────────────────────────────────────────────────
def cover(g, rng):
    """Arum leaves over pennywort and dock, winter-lush at the water's edge."""
    n = 74
    b, _ = clusters(rng, n, 9, 0.33, 0.035)
    h = unit(b * [1.2, 1.6, 0] + rng.normal(0, 0.13, (n, 3)) * [1, 1, 0] - np.array([0, 0.10, 0]))
    L = 0.07 + 0.25 * rng.beta(1.6, 1.8, n)
    S = 12
    P = grow(rng, b, tilted(h, rng.uniform(0.02, 0.45, n)), L, S, droop=rng.uniform(0.1, 1.2, n), wander=0.45)
    pc = tint(rng, ['#8ea35a', '#7a9048', '#a2ae6c'], n)
    g.tube(P, np.linspace(0.0042, 0.0026, S + 1)[None], np.repeat(pc[:, None], S + 1, 1), tr=0.3, k=7)
    p = P[:, -1]
    A, K = 22, 15
    v = np.linspace(-0.26, 1, A)
    # sagittate outline: two basal lobes, waist, long point
    w = np.where(v < 0, 0.30 * np.sqrt(np.clip(1 - ((v + 0.02) / 0.245) ** 2, 0, 1)) * 0.9 + 0.02,
                 0.33 * (1 - v ** 1.7) ** 0.95 * (0.94 + 0.14 * np.exp(-((v - 0.2) / 0.2) ** 2)))
    w[-1] = 0.004
    u = np.linspace(-1, 1, K)
    for i in range(n):
        LL = rng.uniform(0.075, 0.150) * (0.7 + L[i])
        t0 = unit(h[i] * rng.uniform(0.4, 1.0) + UP * rng.uniform(-0.15, 1.15) + rng.normal(0, 0.22, 3))
        s0 = unit(np.cross(UP, t0) + rng.normal(0, 0.28, 3))
        n0 = np.cross(t0, s0)
        n0 *= np.sign(n0[2]) or 1
        bend = rng.uniform(0.25, 0.9)
        x = v
        along = p[i] + LL * (x[:, None] * t0 - (bend * x ** 2)[:, None] * n0 * 0.6)
        cup = rng.uniform(0.05, 0.34)
        ruf = 0.018 * np.sin(v[:, None] * rng.uniform(9, 15) + np.sign(u) * 1.3 + rng.random() * 6) * np.abs(u) ** 2
        half = w[:, None] * u
        notch = np.where(v[:, None] < 0, (np.abs(u) < 0.24) * 1.0, 0)
        G = along[:, None] + LL * (half[..., None] * s0 + (np.abs(half) * cup + ruf - 0.006 * np.exp(-(u / 0.06) ** 2))[..., None] * n0)
        G[..., :] += (notch * LL * (-v[:, None]) * 0.9)[..., None] * t0
        base = tint(rng, ['#62784b', '#6e8455', '#7b8f60', '#586e45'], 1, 0.12)[0]
        vein = np.exp(-(u / 0.07) ** 2) * 0.9
        diag = (v[:, None] * 7.5 - np.abs(u) * 2.6) % 1
        vein = np.maximum(vein, np.exp(-(np.minimum(diag, 1 - diag) / 0.10) ** 2) * 0.32)
        blot = np.exp(-(((v[:, None] - rng.random()) / 0.16) ** 2 + ((u - rng.uniform(-1, 1)) / 0.35) ** 2)) * (rng.random() < 0.35)
        edge = sstep(0.86, 1.0, np.abs(u)) * rng.uniform(0, 0.7)
        c = base * (1 - vein[..., None] * 0.45) + lin('#a7b977') * vein[..., None] * 0.45
        dry = np.clip(blot + edge * (rng.random() < 0.4), 0, 1)[..., None] * 0.85
        if i % 29 == 3:
            c = c * 0.25 + lin('#b8a355') * 0.75
        c = c * (1 - dry) + lin('#a78f55') * dry
        q = np.stack(np.broadcast_arrays(v[:, None] * LL, u[None], np.full((1, 1), rng.random())), -1)
        g.grid(G[None], c[None], 0.62, q[None])
    # pennywort: small round scalloped leaves on wiry stalks
    n = 430
    b, _ = clusters(rng, n, 22, 0.40, 0.030)
    b[:, 0] = np.clip(b[:, 0], -0.42, 0.42)
    h = heading(rng.random(n) * 6.283)
    P = grow(rng, b, tilted(h, rng.uniform(0, 0.7, n)), np.minimum(rng.gamma(4, 0.0135, n) + 0.012, 0.11), 6, droop=0.3, wander=0.4)
    g.tube(P, np.full((n, 7), 0.0011), np.repeat(tint(rng, ['#8c9a55', '#9a7c50'], n)[:, None], 7, 1), tr=0.3, k=5)
    K, A = 21, 5
    th = np.linspace(0.12, 6.163, K)
    r = np.linspace(0, 1, A)
    N = unit(UP + rng.normal(0, 0.34, (n, 3)) + np.array([0, -0.45, 0.0]) + h * 0.25)
    E = unit(np.cross(N, h + 1e-3))
    F = np.cross(N, E)
    R = rng.gamma(9, 0.0016, n)
    sc = 1 + 0.055 * np.cos(th * 9)
    G = P[:, -1][:, None, None] + (R[:, None, None] * r[:, None] * sc)[..., None] * (E[:, None, None] * np.cos(th)[:, None] + F[:, None, None] * np.sin(th)[:, None])
    G = G + N[:, None, None] * (R[:, None, None] * (0.28 * r[:, None] ** 2 + 0.05 * np.cos(th * 9) * r[:, None]))[..., None]
    c = tint(rng, ['#687f46', '#788d50', '#8a9a5c', '#566f3c', '#9c975c'], n, 0.14)
    ray = (0.86 + 0.14 * np.abs(np.cos(th * 4.5)))[None, None, :, None] * (0.80 + 0.28 * r)[None, :, None, None]
    q = np.stack(np.broadcast_arrays((r[:, None] * R[:, None, None]), np.cos(th), rng.random((n, 1, 1))), -1)
    g.grid(G, c[:, None, None] * ray, 0.7, q)
    # thin grass threaded through, and leaf litter
    n = 210
    b = np.c_[rng.uniform(-0.40, 0.40, n), rng.normal(0, 0.13, n), np.zeros(n)]
    h = heading(rng.random(n) * 6.283)
    Q = grow(rng, b, tilted(h, rng.uniform(0.05, 0.8, n)), rng.uniform(0.05, 0.24, n), 10, droop=rng.gamma(2, 0.6, n), wander=0.3)
    c = dieback(rng, tint(rng, ['#6d8440', '#839550'], n), tint(rng, STRAW, n), 10, rng.beta(1.3, 3, n))
    g.ribbon(Q, taper(10, n, 0.85, 0.2, 1.4) * rng.uniform(0.002, 0.0038, (n, 1)), h, c, roll=rng.normal(0, 0.5, (n, 1)))
    litter(g, rng, 90, 0.36, 0.2)


def plant(name):
    kind, *_, seed = CELLS[name]
    rng = np.random.default_rng(seed)
    g = Geo(rng)
    {'reed': reed, 'bulrush': bulrush, 'restio': restio, 'tussock': tussock,
     'shrub': lambda g, r, n: (leucadendron if n == 'leucadendron' else pincushion)(g, r), 'cover': lambda g, r, n: cover(g, r)}[kind](g, rng, name)
    fit(g, CELLS[name][5] / 2 - 0.012)
    return g


def fit(g, half):
    """Centre the plant, narrow it a little if it must, then drop whole elements that still cross the card
    edge. Squeezing tips inward instead piles them into a visible wall."""
    x = np.concatenate([v[:, 0] for v in g.v])
    lo, hi = np.percentile(x, [1.5, 98.5])
    mid = 0.5 * np.median(x) + 0.25 * (lo + hi)
    k = np.clip(half * 0.90 / max(hi - mid, mid - lo), 0.84, 1.0)
    keep = []
    lost = set()
    for i, (n, sz) in enumerate(g.shape):
        g.v[i][:, 0] = (g.v[i][:, 0] - mid) * k
        keep.append(np.abs(g.v[i][:, 0]).reshape(n, sz).max(1) < half)
        own, lead = g.own[i]
        if lead:
            lost |= set(own[~keep[-1]].tolist())
    lost = np.array(sorted(lost), int)
    for i, (n, sz) in enumerate(g.shape):
        g.f[i] = g.f[i][np.repeat(keep[i] & ~np.isin(g.own[i][0], lost), len(g.f[i]) // n)]


# ── Pasture tile ─────────────────────────────────────────────────────────────
def pnoise(rng, n, lo, hi):
    """Periodic noise on the tile holding wavelengths lo..hi metres, unit deviation."""
    f = np.fft.fftfreq(n, TILE / n)
    k = np.hypot(f[:, None], f[None])
    band = np.exp(-(k * lo) ** 2) * (1 - np.exp(-(k * hi) ** 2)) / np.maximum(k, 1e-6) ** 0.8
    x = np.fft.ifft2(np.fft.fft2(rng.normal(0, 1, (n, n))) * band).real
    return (x - x.mean()) / x.std()


def sample(img, p):
    """Bilinear periodic lookup at tile positions p (N,2) in metres."""
    n = len(img)
    q = (p / TILE * n) % n
    i = q.astype(int)
    f = q - i
    j = (i + 1) % n
    a = img[i[:, 1] % n, i[:, 0] % n] * (1 - f[:, 0]) + img[i[:, 1] % n, j[:, 0]] * f[:, 0]
    b = img[j[:, 1], i[:, 0] % n] * (1 - f[:, 0]) + img[j[:, 1], j[:, 0]] * f[:, 0]
    return a * (1 - f[:, 1]) + b * f[:, 1]


def scatter(rng, n, weight):
    out = np.empty((0, 2))
    while len(out) < n:
        p = rng.random((n * 2, 2)) * TILE
        out = np.r_[out, p[rng.random(n * 2) < sample(weight, p)]]
    return out[:n]


def pasture(rng):
    M = 1024
    # bare soil: many small worn places, none big enough to become a landmark
    bare = sstep(0.80, 1.40, 0.8 * pnoise(rng, M, 0.075, 0.24) + 0.6 * pnoise(rng, M, 0.025, 0.12) + 0.12)
    relief = 0.007 * pnoise(rng, M, 0.12, 0.6) + 0.0022 * pnoise(rng, M, 0.02, 0.09)
    clod = pnoise(rng, M, 0.006, 0.03)
    z = relief - 0.010 * bare + bare * (0.0022 * clod + 0.0012 * np.abs(pnoise(rng, M, 0.004, 0.012)))
    g = Geo(rng)
    x = np.linspace(0, TILE, M + 1)
    Z = np.pad(z, (0, 1), mode='wrap')
    X, Y = np.meshgrid(x, x)
    wet = sstep(-0.5, 1.4, pnoise(rng, M, 0.05, 0.3) - z / 0.006 * 0.5)
    c = lin('#7c6a50') * (1 - wet[..., None]) + lin('#605140') * wet[..., None]
    c = c * np.exp(0.12 * clod + 0.10 * pnoise(rng, M, 0.003, 0.01))[..., None]
    moss = (sstep(0.3, 1.3, pnoise(rng, M, 0.01, 0.05)) * 0.5)[..., None] * (1 - bare[..., None] * 0.7)
    c = c * (1 - moss) + lin('#5b6338') * moss
    c = c * (0.68 + 0.32 * bare[..., None])
    C = np.pad(c, ((0, 1), (0, 1), (0, 0)), mode='wrap')
    R = np.pad(0.92 - 0.38 * wet, (0, 1), mode='wrap')
    q = np.stack([X, Y, np.zeros_like(X)], -1)
    G = np.stack([X, Y, Z], -1)
    g.grid(G[None], C[None], R[None], q[None] * 0)

    def put(p, lift=0.0):
        return np.c_[p, sample(z, p) + lift]

    sward = np.clip(0.58 + 0.24 * pnoise(rng, M, 0.03, 0.14) + 0.20 * pnoise(rng, M, 0.07, 0.24), 0.07, 1) * (1 - 0.96 * bare)
    kind = pnoise(rng, M, 0.055, 0.22)
    comb = pnoise(rng, M, 0.05, 0.3) * 1.4

    # thatch lying under the sward and spilling onto the soil
    n = 24000
    p = scatter(rng, n, np.clip(sward + 0.10 * bare + 0.12, 0, 1))
    h = heading(rng.random(n) * 6.283)
    Q = grow(rng, put(p, 0.001), tilted(h, rng.uniform(1.25, 1.55, n)), rng.uniform(0.015, 0.060, n), 5, droop=0.8, wander=0.8, floor=-1)
    Q[..., 2] = np.maximum(Q[..., 2], sample(z, Q[..., :2].reshape(-1, 2)).reshape(n, -1) + 0.0012)
    ct = tint(rng, STRAW + GREY + ['#6d5f49'], n, 0.2)
    g.ribbon(Q, taper(5, n, 0.9, 0.3, 2.0) * rng.uniform(0.0012, 0.0030, (n, 1)), h, np.repeat(ct[:, None], 6, 1), tr=0.8, roll=rng.normal(0, 0.5, (n, 1)))

    # sward: fine and broad grasses in drifts, combed by hooves and wind, tips bitten or browned
    n = 185000
    p = scatter(rng, n, sward)
    k = sample(kind, p) + rng.normal(0, 0.5, n)
    a = sample(comb, p) + rng.normal(0, 1.1, n)
    h = heading(a)
    L = rng.gamma(5, 0.0080, n) * np.where(k > 0.4, 1.15, 0.92) * (0.6 + 0.6 * sample(sward, p)) + 0.008
    S = 6
    Q = grow(rng, put(p), tilted(h, rng.uniform(0.15, 1.25, n)), L, S, droop=rng.gamma(2.2, 0.55, n), wander=0.45, floor=-1)
    Q[..., 2] = np.maximum(Q[..., 2], sample(z, Q[..., :2].reshape(-1, 2)).reshape(n, -1) + 0.0015)
    fine, broad = tint(rng, ['#7d814f', '#8f905c', '#a29f6c', '#6f7549'], n, 0.15), tint(rng, ['#76904f', '#86a05a', '#688048', '#98ac66'], n, 0.13)
    lv = np.where((k > 0.4)[:, None], broad, fine)
    dd = tint(rng, STRAW, n, 0.15)
    reach = np.where(rng.random(n) < 0.10, 1.3, rng.beta(1.0, 5.0, n))
    c = dieback(rng, lv, dd, S, reach, 0.12)
    c = c * np.linspace(0.78, 1.06, S + 1)[None, :, None]
    W = np.where(k > 0.4, rng.uniform(0.0022, 0.0040, n), rng.uniform(0.0012, 0.0024, n))
    bitten = rng.random(n) < 0.35
    prof = np.where(bitten[:, None], np.maximum(taper(S, n, 0.85, 0.3, 1.6), 0.62), taper(S, n, 0.85, 0.3, 1.6))
    g.ribbon(Q, prof * W[:, None], h, c, tr=0.62, roll=rng.normal(0, 0.45, (n, 1)), fold=rng.uniform(0.1, 0.7, n))

    # clover in loose drifts
    drift = sstep(0.55, 1.5, pnoise(rng, M, 0.05, 0.25) + 0.45 * pnoise(rng, M, 0.02, 0.06)) * (1 - bare) + 0.012
    n = 5200
    p = scatter(rng, n, drift)
    r = rng.uniform(0.0042, 0.0095, n)
    top = put(p) + np.c_[np.zeros((n, 2)), rng.uniform(0.012, 0.038, n)]
    N = unit(UP + rng.normal(0, 0.26, (n, 3)))
    E = unit(np.cross(N, heading(rng.random(n) * 6.283)))
    F = np.cross(N, E)
    A, K = 7, 7
    v, u = np.linspace(0, 1, A), np.linspace(-1, 1, K)
    out = 0.60 * np.sin(np.pi * np.clip(v, 0, 1) ** 1.35 * 0.86 + 0.06)
    cc = tint(rng, ['#66804a', '#768e55', '#5b7343', '#82975c'], n, 0.12)
    chev = np.exp(-((v[:, None] - 0.50 - 0.18 * np.abs(u) + 0.10) / 0.075) ** 2) * 0.42
    for j in range(3):
        t = j * 2.094 + rng.normal(0, 0.10, n)
        ax = E * np.cos(t)[:, None] + F * np.sin(t)[:, None]
        sd = np.cross(N, ax)
        tip = v[:, None] - 0.10 * (v[:, None] > 0.95) * (np.abs(u) < 0.3)
        G = (top[:, None, None] + r[:, None, None, None] * (tip[..., None] * ax[:, None, None] * 1.15 + (out[:, None] * u)[..., None] * sd[:, None, None]
             + (0.16 * np.abs(out[:, None] * u) + 0.10 * v[:, None])[..., None] * N[:, None, None]))
        col = cc[:, None, None] * (1 - chev[..., None]) + lin('#b9c69a') * chev[..., None]
        g.grid(G, col, 0.55, np.stack(np.broadcast_arrays(v[:, None] * 0.01, u[None], rng.random((n, 1, 1))), -1))
    st = grow(rng, put(p), top - put(p) + 1e-5, np.linalg.norm(top - put(p), axis=1), 4, floor=-1)
    g.tube(st, np.full((n, 5), 0.0006), np.repeat(cc[:, None], 5, 1), tr=0.6, k=4)

    # small stones and crumbs, mostly where the soil shows
    for n, lo, hi, w, pal in ((110, 0.005, 0.014, bare * 0.9 + 0.02, ['#807a6f', '#8f887a', '#6e6961', '#86765f']),
                              (5200, 0.0012, 0.0040, bare * 0.96 + 0.01, ['#6e5c45', '#85735b', '#5a4c3c', '#8d8270'])):
        p = scatter(rng, n, w)
        A, K = 9, 12
        th, ph = np.linspace(0.02, np.pi - 0.02, A)[:, None], np.arange(K) / K * 6.283
        D = np.stack(np.broadcast_arrays(np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)), -1)
        size = lo + (hi - lo) * rng.random(n) ** 2.2
        lump = 1.0
        for _ in range(5):
            m = unit(rng.normal(0, 1, (n, 1, 1, 3)))
            cut = rng.uniform(0.55, 0.95, (n, 1, 1))
            lump = np.minimum(lump, cut / np.maximum((D * m).sum(-1), 0.35))
        spin = rng.random(n) * 6.283
        sq = np.stack([rng.uniform(0.75, 1.25, n), rng.uniform(0.65, 1.1, n), rng.uniform(0.45, 0.8, n)], -1)
        V = D * lump[..., None] * sq[:, None, None] * size[:, None, None, None]
        cs, sn = np.cos(spin)[:, None, None], np.sin(spin)[:, None, None]
        V = np.stack([V[..., 0] * cs - V[..., 1] * sn, V[..., 0] * sn + V[..., 1] * cs, V[..., 2]], -1)
        c = tint(rng, pal, n, 0.12)
        g.grid(V + put(p)[:, None, None] + UP * (size * 0.12)[:, None, None, None], c[:, None, None], 0.72,
               np.stack(np.broadcast_arrays(D[..., 0] * 0.05, D[..., 1], rng.random((n, 1, 1))), -1), True)

    # dead stems
    n = 210
    p = scatter(rng, n, np.full((M, M), 1.0))
    h = heading(rng.random(n) * 6.283)
    Q = grow(rng, put(p, 0.012), tilted(h, rng.uniform(1.40, 1.62, n)), rng.uniform(0.03, 0.13, n), 9, droop=0.1, wander=0.5, floor=-1)
    Q[..., 2] = np.maximum(Q[..., 2], sample(z, Q[..., :2].reshape(-1, 2)).reshape(n, -1) + 0.004)
    g.tube(Q, rng.uniform(0.0007, 0.0015, (n, 1)) * np.linspace(1, 0.6, 10)[None], np.repeat(tint(rng, STRAW + GREY + ['#6b563e'], n, 0.2)[:, None], 10, 1), tr=0.8, k=5)
    return g


def render_ground(px, spp):
    import bpy
    t0 = time.time()
    g = pasture(np.random.default_rng(77))
    s = scene(px, px, spp)
    ob = upload('tile', g.arrays())
    del g
    ob.data.materials.append(leaf_material(streak=False))
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            if i or j:
                c = bpy.data.objects.new('tile', ob.data)
                c.location = (i * TILE, j * TILE, 0)
                s.collection.objects.link(c)
    dome(s, 0.6, 1.0)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    cam.data.type, cam.data.ortho_scale = 'ORTHO', TILE
    cam.location = (TILE / 2, TILE / 2, 2)
    s.collection.objects.link(cam)
    s.camera = cam
    com, surf, nrm, tran = render_layers(s, os.path.join(WORK, 'ground.exr'))
    np.savez_compressed(os.path.join(WORK, 'ground.npz'), com=com.astype(np.float16), surf=surf.astype(np.float16), nrm=nrm.astype(np.float16), tran=tran.astype(np.float16))
    os.remove(os.path.join(WORK, 'ground.exr'))
    print(f'ground: {len(ob.data.vertices)} verts, {time.time() - t0:.0f}s', flush=True)


def finish_ground(size=1024):
    d = np.load(os.path.join(WORK, 'ground.npz'))
    com, surf, nrm, tran = (d[k].astype(np.float32) for k in ('com', 'surf', 'nrm', 'tran'))
    k = max(1, com.shape[0] // size)
    lum = np.array([0.25, 0.6, 0.15])
    com, surf = shrink(com[..., :3], k), shrink(surf, k)
    occ = np.clip((com @ lum) / np.maximum(surf @ lum, 1e-5) / 0.8, 0.05, 1.15)[..., None]
    n = shrink(np.where(nrm[..., 2:3] < 0, -nrm, nrm), k)
    return surf * occ ** 0.75, unit(n + [0, 0, 0.25]), shrink(tran, k)


# ── Blender side ─────────────────────────────────────────────────────────────
def scene(w, h, spp, bounces=5):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = 'CYCLES'
    s.cycles.device = 'CPU'
    s.render.threads_mode, s.render.threads = 'FIXED', 2
    s.cycles.samples = spp
    s.cycles.use_adaptive_sampling = False
    s.cycles.use_denoising = False
    s.cycles.max_bounces = bounces
    s.cycles.transparent_max_bounces = 8
    s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = w, h, 100
    s.view_settings.view_transform = 'Standard'
    return s


def upload(name, arrays):
    import bpy
    v, f, c, t, q = arrays
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(v))
    me.vertices.foreach_set('co', v.astype(np.float32).ravel())
    me.loops.add(f.size)
    me.loops.foreach_set('vertex_index', f.astype(np.int32).ravel())
    me.polygons.add(len(f))
    me.polygons.foreach_set('loop_start', np.arange(0, f.size, 4, dtype=np.int32))
    me.polygons.foreach_set('use_smooth', np.ones(len(f), bool))
    for nm, ty, arr in (('col', 'FLOAT_VECTOR', c), ('q', 'FLOAT_VECTOR', q)):
        me.attributes.new(nm, ty, 'POINT').data.foreach_set('vector', arr.astype(np.float32).ravel())
    me.attributes.new('tr', 'FLOAT', 'POINT').data.foreach_set('value', t.astype(np.float32))
    me.update(calc_edges=True)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def leaf_material(streak=True):
    """Diffuse plus transmission from vertex data, streaked along each element. Colour, normal and
    mask are also written as AOVs so the browser gets surface, not lighting."""
    import bpy
    m = bpy.data.materials.new('leaf')
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N = nt.nodes.new
    link = nt.links.new
    col, q, tr = N('ShaderNodeAttribute'), N('ShaderNodeAttribute'), N('ShaderNodeAttribute')
    col.attribute_name, q.attribute_name, tr.attribute_name = 'col', 'q', 'tr'
    mul = N('ShaderNodeVectorMath')
    mul.operation = 'MULTIPLY'
    mul.inputs[1].default_value = (22, 2.6, 900)
    link(q.outputs['Vector'], mul.inputs[0])
    noise = N('ShaderNodeTexNoise')
    noise.inputs['Detail'].default_value = 3
    noise.inputs['Scale'].default_value = 1
    link(mul.outputs[0], noise.inputs['Vector'])
    ramp = N('ShaderNodeMapRange')
    ramp.inputs['From Min'].default_value, ramp.inputs['From Max'].default_value = 0.25, 0.75
    ramp.inputs['To Min'].default_value, ramp.inputs['To Max'].default_value = (0.70, 1.28) if streak else (0.88, 1.10)
    link(noise.outputs[0], ramp.inputs['Value'])
    sc = N('ShaderNodeVectorMath')
    sc.operation = 'SCALE'
    link(col.outputs['Vector'], sc.inputs[0])
    link(ramp.outputs[0], sc.inputs['Scale'])
    dif, trn, mix = N('ShaderNodeBsdfDiffuse'), N('ShaderNodeBsdfTranslucent'), N('ShaderNodeMixShader')
    link(sc.outputs[0], dif.inputs['Color'])
    link(sc.outputs[0], trn.inputs['Color'])
    half = N('ShaderNodeMath')
    half.operation = 'MULTIPLY'
    half.inputs[1].default_value = 0.5
    link(tr.outputs['Fac'], half.inputs[0])
    link(half.outputs[0], mix.inputs[0])
    link(dif.outputs[0], mix.inputs[1])
    link(trn.outputs[0], mix.inputs[2])
    out = N('ShaderNodeOutputMaterial')
    link(mix.outputs[0], out.inputs[0])
    geo = N('ShaderNodeNewGeometry')
    for nm, src in (('surf', sc.outputs[0]), ('nrm', geo.outputs['Normal']), ('tran', tr.outputs['Fac'])):
        a = N('ShaderNodeOutputAOV')
        a.aov_name = nm
        link(src, a.inputs['Color'])
    return m


def dome(s, low=0.42, high=1.0):
    """Even sky with a dimmer lower half: occlusion only, no sun direction."""
    import bpy
    w = bpy.data.worlds.new('dome')
    s.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == 'BACKGROUND')
    tc, sep, mr = nt.nodes.new('ShaderNodeTexCoord'), nt.nodes.new('ShaderNodeSeparateXYZ'), nt.nodes.new('ShaderNodeMapRange')
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    nt.links.new(sep.outputs['Z'], mr.inputs['Value'])
    mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = -0.35, 0.55
    mr.inputs['To Min'].default_value, mr.inputs['To Max'].default_value = low, high
    nt.links.new(mr.outputs[0], bg.inputs['Color'])


def render_layers(s, path):
    """Render with the surf, nrm and tran AOVs; returns premultiplied float images."""
    import bpy
    import OpenEXR
    vl = s.view_layers[0]
    for nm in ('surf', 'nrm', 'tran'):
        a = vl.aovs.add()
        a.name, a.type = nm, 'COLOR'
    s.render.film_transparent = True
    im = s.render.image_settings
    try:
        im.media_type = 'MULTI_LAYER_IMAGE'
    except AttributeError:
        pass
    im.file_format = 'OPEN_EXR_MULTILAYER'
    im.color_depth = '32'
    s.render.filepath = path
    bpy.ops.render.render(write_still=True)
    ch = {}
    for part in OpenEXR.File(path, separate_channels=True).parts:
        ch.update(part.channels)

    def get(nm, comps):
        key = next(k for k in ch if k.split('.')[-2] == nm)[:-1]
        return np.stack([ch[key + c].pixels for c in comps], -1)
    return get('Combined', 'RGBA'), get('surf', 'RGB'), get('nrm', 'RGB'), get('tran', 'RGB')[..., 0]


def render_cell(name, ss=2, spp=48):
    import bpy
    kind, x, y, w, h, wide, _ = CELLS[name]
    t0 = time.time()
    g = plant(name)
    s = scene(w * ss, h * ss, spp)
    ob = upload(name, g.arrays())
    ob.data.materials.append(leaf_material())
    bpy.ops.mesh.primitive_plane_add(size=8)
    fl = bpy.context.object
    fl.visible_camera = False
    m = bpy.data.materials.new('soil')
    m.use_nodes = True
    next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Base Color'].default_value = (0.09, 0.08, 0.05, 1)
    fl.data.materials.append(m)
    dome(s)
    tall = wide * h / w
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = max(wide, tall)
    cam.location, cam.rotation_euler = (0, -4, tall / 2), (np.pi / 2, 0, 0)
    s.collection.objects.link(cam)
    s.camera = cam
    com, surf, nrm, tran = render_layers(s, os.path.join(WORK, f'{name}.exr'))
    v = ob.data.vertices
    np.savez_compressed(os.path.join(WORK, f'{name}.npz'), com=com.astype(np.float16), surf=surf.astype(np.float16), nrm=nrm.astype(np.float16), tran=tran.astype(np.float16))
    os.remove(os.path.join(WORK, f'{name}.exr'))
    co = np.concatenate(g.v)
    print(f'{name}: {len(v)} verts, x {co[:, 0].min():.2f}..{co[:, 0].max():.2f} of ±{wide / 2:.2f}, z max {co[:, 2].max():.2f} of {tall:.2f}, {time.time() - t0:.0f}s', flush=True)


def shrink(a, k):
    h, w = a.shape[0] // k, a.shape[1] // k
    return a[:h * k, :w * k].reshape(h, k, w, k, *a.shape[2:]).mean((1, 3))


def finish_cell(name, px=None):
    """Straight-alpha surface colour with soft occlusion, card-space normal and mask at atlas resolution."""
    d = np.load(os.path.join(WORK, f'{name}.npz'))
    com, surf, nrm, tran = (d[k].astype(np.float32) for k in ('com', 'surf', 'nrm', 'tran'))
    k = max(1, com.shape[1] // (px or CELLS[name][3]))
    lum = np.array([0.25, 0.6, 0.15])
    a = com[..., 3:4]
    com, surf, tran, a = shrink(com[..., :3], k), shrink(surf, k), shrink(tran, k), shrink(a, k)
    # flip each sample to face the card before averaging, or back faces cancel front ones
    n = np.stack([nrm[..., 0], nrm[..., 2], -nrm[..., 1]], -1)
    n = shrink(np.where(n[..., 2:3] < 0, -n, n), k)
    A = np.maximum(a, 1e-4)
    alb = surf / A
    occ = ((com @ lum) / np.maximum(surf @ lum, 1e-5))[..., None]
    occ = np.clip(occ / 0.80, 0.05, 1.12)
    soft = occ ** 0.62
    t = tran / A[..., 0]
    return alb * soft, a[..., 0], unit(n / A + [0, 0, 1e-3]), np.clip(t * np.clip(occ[..., 0], 0, 1) ** 0.6, 0, 1), t


# ── Blade sheet ──────────────────────────────────────────────────────────────
BLADE = (512, 128)


def blades():
    """Four grass blades lying along +u, root at u=0. Drawn at 6x and averaged down."""
    from scipy.ndimage import gaussian_filter, gaussian_filter1d
    k = 6
    W, H = BLADE[0] * k, BLADE[1] * k // 4
    rng = np.random.default_rng(404)
    u = (np.arange(W) + 0.5) / W
    y = ((np.arange(H) + 0.5) / H * 2 - 1)[:, None]
    looks = [  # live colour, second colour, dry colour, tip dieback start, margin drying, vein contrast
        ('#768652', '#8a9860', '#b89f63', 0.86, 0.15, 0.17),
        ('#868e56', '#9a9f66', '#a98a55', 0.70, 0.40, 0.19),
        ('#a49a5e', '#8d9156', '#c4ae7c', 0.42, 0.85, 0.20),
        ('#687b54', '#7b8d66', '#9d8658', 0.92, 0.10, 0.16),
    ]
    rows = []
    for i, (a, b, dry, die, margin, vc) in enumerate(looks):
        w = 0.90 * np.minimum(0.74 + 0.26 * sstep(0, 0.30, u), np.clip(1 - np.clip((u - 0.34) / 0.655, 0, 1) ** (1.9 + 0.25 * i), 0, 1) ** 0.86)
        w = w * (1 + gaussian_filter1d(rng.normal(0, 1, W), 60 * k / 6) * 0.10)
        mid = gaussian_filter1d(rng.normal(0, 1, W), 700) * 1.6 * np.minimum(w, 0.3)
        v = (y - mid) / np.maximum(w, 1e-3)
        fray = gaussian_filter(rng.normal(0, 1, (H, W)), (1.5, 6)) * 0.10
        inside = np.abs(v) + fray * 0.5 < 1
        for _ in range((1, 2, 3, 1)[i]):  # nibbles and tears along the margin
            c, s, r = rng.uniform(0.35, 0.9), rng.choice([-1, 1]), rng.uniform(0.010, 0.030)
            d = (u - c) / r + gaussian_filter1d(rng.normal(0, 1, W), 14) * 1.2
            bite = np.where(d < 0, np.exp(d * 1.1), np.exp(-(d / 0.35) ** 2)) * rng.uniform(0.10, 0.30)
            inside &= s * v < 1 - bite + fray * 0.8
        fine = gaussian_filter(rng.normal(0, 1, (H, W)), (1.2, 220))
        fine /= fine.std()
        blotch = gaussian_filter(rng.normal(0, 1, (H, W)), (14, 260))
        blotch /= blotch.std()
        veins = np.zeros((H, W))
        for q in np.linspace(-0.88, 0.88, 11) + rng.normal(0, 0.018, 11):
            if abs(q) > 0.09:
                veins += np.exp(-((v - q) / 0.034) ** 2) * rng.uniform(0.7, 1.3)
        rib = np.exp(-(v / 0.055) ** 2)
        groove = np.exp(-((np.abs(v) - 0.13) / 0.05) ** 2)
        m = np.clip(0.5 + 0.28 * blotch + 0.25 * fine, 0, 1)[..., None]
        c = lin(a) * (1 - m) + lin(b) * m
        c = c * (1 + vc * 2.2 * (veins - 0.30) + 0.05 * fine)[..., None]
        c = c * (1 - 0.20 * groove)[..., None]
        c = c * (1 - 0.55 * rib[..., None]) + lin('#b9bd86') * 0.55 * rib[..., None]
        c = c * np.where(v > 0, 1.05, 0.93)[..., None]
        dead = sstep(die - 0.10, die + 0.16, u + 0.045 * blotch + 0.03 * fine + 0.05 * np.abs(v))
        rim = sstep(0.72, 1.02, np.abs(v) + 0.10 * blotch) * margin * sstep(0.12, 0.5, u)
        spots = np.zeros((H, W))
        for _ in range((5, 9, 8, 6)[i]):
            su, sv = rng.uniform(0.15, 0.92), rng.uniform(-0.9, 0.9)
            spots = np.maximum(spots, np.exp(-((u - su) / rng.uniform(0.004, 0.022)) ** 2 - ((v - sv) / rng.uniform(0.05, 0.14)) ** 2) * rng.uniform(0.4, 0.95))
        d = np.clip(np.maximum(np.maximum(dead, rim), spots * 0.8), 0, 1)[..., None]
        dc = lin(dry) * (1 + 0.14 * fine + vc * 1.6 * (veins - 0.3))[..., None]
        dc = dc * (1 - 0.45 * np.exp(-((dead - 0.45) / 0.16) ** 2) - 0.25 * sstep(0.93, 1.0, u))[..., None]
        c = c * (1 - d) + dc * d
        foot = (1 - sstep(0.0, 0.16, u + 0.02 * fine))[..., None]
        c = c * (1 - 0.6 * foot) + lin('#c3bd90') * 0.6 * foot
        c = c * (0.80 + 0.20 * sstep(0, 0.3, u))[..., None]
        A = inside.astype(float)
        rows.append(np.concatenate([np.clip(c, 0, 1) * A[..., None], A[..., None]], -1))
    x = shrink(np.concatenate(rows, 0), k)
    # each blade owns its row: bleed along its own colour only
    h = BLADE[1] // 4
    return np.concatenate([bleed(x[j * h:(j + 1) * h]) for j in range(4)], 0)


# ── Packing ──────────────────────────────────────────────────────────────────
def bleed(p):
    """Premultiplied RGBA in, straight RGBA out, with colour pushed outward into the empty area."""
    stack = [p]
    while min(stack[-1].shape[:2]) > 1:
        q = stack[-1]
        q = np.pad(q, ((0, q.shape[0] % 2), (0, q.shape[1] % 2), (0, 0)), mode='edge')
        stack.append(shrink(q, 2) * 1.0)
    fill = stack[-1][..., :3] / np.maximum(stack[-1][..., 3:], 1e-6)
    for q in stack[-2::-1]:
        up = np.repeat(np.repeat(fill, 2, 0), 2, 1)[:q.shape[0], :q.shape[1]]
        a = np.clip(q[..., 3:], 0, 1)
        fill = q[..., :3] + up * (1 - a)
    return np.concatenate([fill, p[..., 3:]], -1)


def framed(name):
    """Pixel box of a cell trimmed to its plant, symmetric about the root so the card still pivots on it."""
    kind, x, y, w, h, wide, _ = CELLS[name]
    a = finish_cell(name)[1]
    cols, rows = np.flatnonzero(a.max(0) > 0.04), np.flatnonzero(a.max(1) > 0.04)
    half = min(max(w // 2 - cols[0], cols[-1] - w // 2) + 4, w // 2)
    top = max(rows[0] - 6, 0)
    return x + w // 2 - half, y + top, 2 * half, h - top, wide / w


def pack(q):
    from PIL import Image
    alb, nrm = np.zeros((ATLAS, ATLAS, 4), np.float32), np.zeros((ATLAS, ATLAS, 3), np.float32)
    nrm[:] = (0.5, 0.5, 0)
    meta = []
    for name, (kind, x, y, w, h, wide, _) in CELLS.items():
        c, a, n, t, raw = finish_cell(name)
        # thin stems average below one texel; lift their coverage so they survive an alpha test. Plumes and
        # seed heads, marked by the highest transmission, stay airy instead of closing into solid lumps
        a = np.clip(a, 0, 1)
        a = a ** (0.80 + 0.45 * sstep(0.80, 0.88, raw))
        p = bleed(np.concatenate([c * a[..., None], a[..., None]], -1))
        alb[y:y + h, x:x + w] = np.concatenate([srgb(p[..., :3]), p[..., 3:]], -1)
        # hair-thin parts facing every way read as static, so ease normals toward the card
        n = unit(n + np.array([0, 0.10, 0.55]))
        # light threads between fine stems, so a tuft passes more of it than any one stem does
        t = np.clip(t * {'restio': 1.9, 'shrub': 1.25}.get(kind, 1.0), 0, 1)
        m = np.concatenate([n[..., :2] * 0.5 + 0.5, t[..., None]], -1)
        nrm[y:y + h, x:x + w] = bleed(np.concatenate([m * a[..., None], a[..., None]], -1))[..., :3]
        fx, fy, fw, fh, mpp = framed(name)
        meta.append(dict(name=name, kind=kind, uv=[round(v, 5) for v in (fx / ATLAS, 1 - (fy + fh) / ATLAS, (fx + fw) / ATLAS, 1 - fy / ATLAS)],
                         width=round(fw * mpp, 3), height=round(fh * mpp, 3)))
    u8 = lambda a: (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    im = lambda a: Image.fromarray(u8(a))

    def save(img, name, **k):
        path = os.path.join(OUT, name)
        img.save(path, 'WEBP', method=6, **k)
        print(f'{name}: {img.size} {os.path.getsize(path) / 1024:.0f} KB')
    save(im(alb), 'flora-albedo.webp', quality=q['albedo'], alpha_quality=q['alpha'], exact=True)
    n = im(nrm)
    side = q['nsize']
    save(n.resize((side, side), Image.BOX) if side != ATLAS else n, 'flora-normal.webp', quality=q['normal'])
    ga, gn, gr = finish_ground()
    save(im(srgb(level(ga))), 'ground-albedo.webp', quality=q['ground'])
    save(im(np.concatenate([gn[..., :2] * 0.5 + 0.5, gr[..., None]], -1)), 'ground-normal.webp', quality=q['gnormal'])
    b = blades()
    save(im(np.concatenate([srgb(b[..., :3]), b[..., 3:]], -1)), 'grass-blade.webp', quality=88, alpha_quality=90, exact=True)
    with open(os.path.join(OUT, 'flora.json'), 'w') as f:
        f.write('[\n' + ',\n'.join('  ' + json.dumps(m) for m in meta) + '\n]\n')
    total = sum(os.path.getsize(os.path.join(OUT, f)) for f in
                ('flora-albedo.webp', 'flora-normal.webp', 'ground-albedo.webp', 'ground-normal.webp', 'grass-blade.webp', 'flora.json'))
    print(f'total {total / 1024:.0f} KB')


def level(c, keep=0.35):
    """Damp the tile's own slowest brightness swell, which is what the eye catches when it repeats."""
    n = len(c)
    f = np.fft.fftfreq(n, TILE / n)
    k = np.hypot(f[:, None], f[None])
    low = np.fft.ifft2(np.fft.fft2(c, axes=(0, 1)) * np.exp(-(k * 0.42) ** 2)[..., None], axes=(0, 1)).real
    mean = c.mean((0, 1))
    c = c * (mean + (low - mean) * keep) / np.maximum(low, 1e-4)
    return np.clip(mean + (c - mean) * 1.10, 0.004, 1) * [0.97, 1.09, 0.94]


# ── Proof ────────────────────────────────────────────────────────────────────
def proof(spp, w, h, path, eye=(0.3, 1.2, 4.2), look=(0.0, 0.92, 0.0), fov=30.0):
    """Stand the shipped files in a field under the site's low sun. World here is the browser's, y up."""
    import bpy
    from mathutils import Vector
    from PIL import Image
    s = scene(w, h, spp, 6)
    s.cycles.transparent_max_bounces = 48
    s.cycles.use_denoising = spp < 32
    s.cycles.denoiser = 'OPENIMAGEDENOISE'
    B = lambda p: Vector((p[0], -p[2], p[1]))

    def tex(nt, file, data=False, uv=None):
        a = np.asarray(Image.open(os.path.join(OUT, file)).convert('RGBA'), np.float32)[::-1] / 255
        i = bpy.data.images.new(file, a.shape[1], a.shape[0], alpha=True, float_buffer=False)
        i.colorspace_settings.name = 'Non-Color' if data else 'sRGB'
        i.alpha_mode = 'CHANNEL_PACKED'
        i.pixels.foreach_set(a.ravel())
        i.update()
        n = nt.nodes.new('ShaderNodeTexImage')
        n.image = i
        return n

    def surface(name, colour, normal=None, alpha=True, trans=0.4, gain=1.0):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        N, link = nt.nodes.new, nt.links.new
        c = tex(nt, colour)
        dif, trn, mix, out = N('ShaderNodeBsdfDiffuse'), N('ShaderNodeBsdfTranslucent'), N('ShaderNodeMixShader'), N('ShaderNodeOutputMaterial')
        link(c.outputs[0], dif.inputs[0])
        link(c.outputs[0], trn.inputs[0])
        mix.inputs[0].default_value = trans
        link(dif.outputs[0], mix.inputs[1])
        link(trn.outputs[0], mix.inputs[2])
        if normal:
            t = tex(nt, normal, True)
            sep, comb, nm = N('ShaderNodeSeparateColor'), N('ShaderNodeCombineColor'), N('ShaderNodeNormalMap')
            link(t.outputs[0], sep.inputs[0])
            link(sep.outputs[0], comb.inputs[0])
            link(sep.outputs[1], comb.inputs[1])
            comb.inputs[2].default_value = 0.9
            link(comb.outputs[0], nm.inputs['Color'])
            nm.inputs['Strength'].default_value = gain
            link(nm.outputs[0], dif.inputs['Normal'])
            if alpha:
                k = N('ShaderNodeMath')
                k.operation = 'MULTIPLY'
                k.inputs[1].default_value = trans * 1.4
                link(sep.outputs[2], k.inputs[0])
                link(k.outputs[0], mix.inputs[0])
        last = mix
        if alpha:
            clear, m2 = N('ShaderNodeBsdfTransparent'), N('ShaderNodeMixShader')
            link(c.outputs[1], m2.inputs[0])
            link(clear.outputs[0], m2.inputs[1])
            link(mix.outputs[0], m2.inputs[2])
            last = m2
        link(last.outputs[0], out.inputs[0])
        return m

    def mesh(name, V, UV, mat):
        """V (n,4,3) browser-space quads."""
        n = len(V)
        me = bpy.data.meshes.new(name)
        P = np.stack([V[..., 0], -V[..., 2], V[..., 1]], -1).reshape(-1, 3)
        me.from_pydata(P, [], np.arange(n * 4).reshape(n, 4).tolist())
        me.uv_layers.new(name='uv').data.foreach_set('uv', UV.astype(np.float32).ravel())
        o = bpy.data.objects.new(name, me)
        s.collection.objects.link(o)
        me.materials.append(mat)
        return o

    rng = np.random.default_rng(1)
    bank = lambda x: -8.2 - 0.26 * (x + 6)
    # ground, falling to the water past the bank
    gx, gz = np.arange(-40, 40, 0.8), np.arange(6, -46, -0.8)
    X, Z = np.meshgrid(gx, gz, indexing='ij')
    c = np.stack([np.stack([X, Z], -1), np.stack([X + 0.8, Z], -1), np.stack([X + 0.8, Z - 0.8], -1), np.stack([X, Z - 0.8], -1)], 2).reshape(-1, 4, 2)
    y = -0.8 * sstep(-0.8, 2.5, bank(c[..., 0]) - c[..., 1]) + 0.03 * np.sin(c[..., 0] * 1.3) * np.sin(c[..., 1] * 0.9)
    mesh('ground', np.stack([c[..., 0], y, c[..., 1]], -1), np.stack([c[..., 0], -c[..., 1]], -1) / TILE,
         surface('ground', 'ground-albedo.webp', 'ground-normal.webp', False, 0.0, 0.8))
    water = bpy.data.materials.new('water')
    water.use_nodes = True
    p = next(n for n in water.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    p.inputs['Base Color'].default_value, p.inputs['Roughness'].default_value = (0.03, 0.04, 0.045, 1), 0.06
    mesh('water', np.array([[[-90, -0.35, -5], [90, -0.35, -5], [90, -0.35, -75], [-90, -0.35, -75]]], float), np.zeros((1, 4, 2)), water)

    cells = json.load(open(os.path.join(OUT, 'flora.json')))
    by = {}
    for q in cells:
        by.setdefault(q['kind'], []).append(q)
    V, UV = [], []

    def stand(q, x, z, k=1.0, yaw=None, flip=None):
        yaw = np.arctan2(eye[0] - x, eye[2] - z) + rng.normal(0, 0.35) if yaw is None else yaw
        flip = rng.random() < 0.5 if flip is None else flip
        d = max(bank(x) - z, 0)
        gy = -0.8 * float(sstep(-0.8, 2.5, d)) - 0.025
        r = np.array([np.cos(yaw), 0, -np.sin(yaw)]) * q['width'] / 2 * k
        up = np.array([rng.normal(0, 0.03), 1, rng.normal(0, 0.03)]) * q['height'] * k
        o = np.array([x, gy, z])
        V.append([o - r, o + r, o + r + up, o - r + up])
        u0, v0, u1, v1 = q['uv']
        if flip:
            u0, u1 = u1, u0
        UV.append([[u0, v0], [u1, v0], [u1, v1], [u0, v1]])

    pick = lambda k: by[k][rng.integers(len(by[k]))]
    # reeds thicken and rise toward the heart of each stand and straggle out at its ends
    stand_of = lambda x: np.clip(0.42 * np.sin(x * 0.72 + 2.6) + 0.34 * np.sin(x * 1.7 + 0.4) + 0.30 - 0.05 * x, 0, 1)
    for x0 in np.arange(-13, 13, 0.27):
        for row in range(4):
            x = x0 + rng.normal(0, 0.16)
            k = stand_of(x)
            if rng.random() < k * 2.2 - row * 0.35:
                stand(pick('reed'), x, bank(x) + 0.35 - row * 0.6 - rng.random() * 0.5, (0.60 + 0.40 * k) * rng.uniform(0.80, 1.14))
    for _ in range(34):
        x = rng.uniform(-11, 11)
        if 0.02 < stand_of(x) < 0.7:
            stand(pick('bulrush'), x, bank(x) + rng.uniform(-0.6, 0.4), rng.uniform(0.70, 1.0))
    for kind, n, lo, hi in (('restio', 40, -9.5, -1.5), ('tussock', 46, -9.5, 0.4), ('shrub', 14, -9, -3), ('cover', 34, -9.5, -5)):
        for _ in range(n):
            z = rng.uniform(lo, hi)
            x = rng.uniform(-1, 1) * (2.6 + (4.2 - z) * 0.45)
            if z < bank(x) + 0.4 or (abs(x) < 0.9 and z > -3):
                continue
            for _ in range(3 if kind != 'shrub' else 1):
                stand(pick(kind), x + rng.normal(0, 0.16), z + rng.normal(0, 0.16), rng.uniform(0.7, 1.1))
    mesh('cards', np.array(V), np.array(UV), surface('cards', 'flora-albedo.webp', 'flora-normal.webp', trans=0.5))

    # blades of the shipped sheet, bent over four quads each
    n = 170000
    z = 3.6 - 13 * rng.random(n) ** 1.7
    x = rng.uniform(-1, 1, n) * (0.7 + (4.2 - z) * 0.55)
    clump = np.sin(x * 5 + np.sin(z * 3)) * np.sin(z * 6 + np.sin(x * 4)) * 0.5 + 0.5
    ok = (z > bank(x)) & (rng.random(n) < 0.25 + 0.75 * clump)
    x, z, clump = x[ok], z[ok], clump[ok]
    n = len(x)
    L, a = rng.uniform(0.05, 0.20, n) * (0.55 + 0.65 * clump), rng.random(n) * 6.283
    P = grow(rng, np.c_[x, -z, np.full(n, -0.005)], tilted(heading(a), rng.uniform(0.05, 0.6, n)), L, 4, droop=rng.uniform(0.2, 1.6, n), wander=0.2, wind=np.array([1, 0.2, 0]), windk=0.6, floor=-1)
    P = np.stack([P[..., 0], P[..., 2], -P[..., 1]], -1)
    sd = np.stack([-np.sin(a), 0 * a, np.cos(a)], -1)[:, None] * (0.0014 + 0.007 * L)[:, None, None]
    lo, hi = P - sd, P + sd
    Q = np.stack([lo[:, :-1], hi[:, :-1], hi[:, 1:], lo[:, 1:]], 2).reshape(-1, 4, 3)
    row, t = rng.integers(0, 4, n)[:, None] / 4, np.arange(5)[None] / 4
    v0, v1 = np.repeat(row + 0.004, 4, 1), np.repeat(row + 0.246, 4, 1)
    ua, ub = np.repeat(t[:, :-1], n, 0), np.repeat(t[:, 1:], n, 0)
    mesh('blades', Q, np.stack([np.stack([ua, v0], -1), np.stack([ua, v1], -1), np.stack([ub, v1], -1), np.stack([ub, v0], -1)], 2).reshape(-1, 4, 2), surface('blades', 'grass-blade.webp', trans=0.45))

    # pale sky, low sun camera-left and behind
    wd = bpy.data.worlds.new('sky')
    s.world = wd
    wd.use_nodes = True
    nt = wd.node_tree
    bg = next(n for n in nt.nodes if n.type == 'BACKGROUND')
    tc, sep, rp = nt.nodes.new('ShaderNodeTexCoord'), nt.nodes.new('ShaderNodeSeparateXYZ'), nt.nodes.new('ShaderNodeValToRGB')
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    nt.links.new(sep.outputs['Z'], rp.inputs[0])
    nt.links.new(rp.outputs[0], bg.inputs[0])
    rp.color_ramp.elements[0].color, rp.color_ramp.elements[1].color = (0.80, 0.79, 0.74, 1), (0.40, 0.49, 0.58, 1)
    rp.color_ramp.elements[1].position = 0.7
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy, sun.data.angle, sun.data.color = 5.5, 0.03, (1.0, 0.86, 0.68)
    s.view_settings.exposure = 0.1
    sun.rotation_euler = B((0.62, -0.30, 0.72)).to_track_quat('-Z', 'Y').to_euler()
    s.collection.objects.link(sun)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    cam.data.sensor_fit, cam.data.angle = 'VERTICAL', np.radians(fov)
    cam.location = B(eye)
    cam.rotation_euler = (B(look) - B(eye)).to_track_quat('-Z', 'Y').to_euler()
    s.collection.objects.link(cam)
    s.camera = cam
    s.render.image_settings.file_format = 'PNG'
    s.render.filepath = path
    bpy.ops.render.render(write_still=True)


def sheet(names, path, bg=(0.74, 0.76, 0.76), scale=1.0):
    """Contact sheet of finished cells for looking at."""
    from PIL import Image
    ims = []
    for n in names:
        c, a, *_ = finish_cell(n)
        im = srgb(c * a[..., None] + np.array(bg) * (1 - a[..., None]))
        ims.append((im * 255).astype(np.uint8))
    H = max(i.shape[0] for i in ims)
    row = [np.pad(i, ((H - i.shape[0], 0), (0, 6), (0, 0)), constant_values=200) for i in ims]
    im = Image.fromarray(np.concatenate(row, 1))
    if scale != 1:
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
    im.save(path)


# ── Command line ─────────────────────────────────────────────────────────────
def opt(flag, default):
    return type(default)(sys.argv[sys.argv.index(flag) + 1]) if flag in sys.argv else default


if __name__ == '__main__':
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    cmd = sys.argv[1]
    if cmd == 'cell':
        want = list(CELLS) if sys.argv[2] == 'all' else sys.argv[2].split(',')
        for nm in want:
            render_cell(nm, opt('--ss', 2), opt('--spp', 48))
    elif cmd == 'ground':
        render_ground(opt('--px', 2048), opt('--spp', 48))
    elif cmd == 'pack':
        pack({k: opt('--' + k, v) for k, v in dict(albedo=78, alpha=70, normal=82, nsize=1024, ground=76, gnormal=62).items()})
    elif cmd == 'proof':
        proof(opt('--spp', 32), opt('--w', 1600), opt('--h', 900), opt('--out', os.path.join(WORK, 'proof.png')), eye=tuple(map(float, opt('--eye', '0.3,1.2,4.2').split(','))), look=tuple(map(float, opt('--look', '0,0.92,0').split(','))), fov=opt('--fov', 30.0))
    elif cmd == 'sheet':
        sheet(sys.argv[2].split(','), sys.argv[3], scale=opt('--scale', 1.0))
