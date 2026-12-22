"""The far land for the Experience scene, as relightable panorama strips.

  python scripts/blender/land.py terrain      # Table Mountain heightfield + erosion
  python scripts/blender/land.py massif       # stratified cliffs as an isosurface mesh
  python scripts/blender/land.py country      # hills and plain around the rest of the horizon
  python scripts/blender/land.py far          # Cycles: albedo, sun, sky, haze
  python scripts/blender/land.py near_all     # Cycles: reeds, scrub, milkwoods, stone pines
  python scripts/blender/land.py pack         # stitch, clean edges, write WebP
  python scripts/blender/land.py preview      # three moods, for judging

Work files go to $LAND_WORK (default: a folder in the system temp directory). Needs bpy,
numba, scipy, scikit-image, Pillow. About an hour on two threads ($LAND_THREADS).

Every strip is cylindrical about (0, 1.2, 0): azimuth -110..110 across, elevation 17..-5
down, linear in angle. *-albedo.webp is sRGB colour with straight alpha; *-light.webp is
linear data, R sun, G sky, B haze:
    colour = mix(albedo * (R * sun + G * sky), haze, B * amount)

Terrain frame: x to the right of the view, d away from the viewer, both metres,
viewer at the origin. In Blender: X = x, Y = d, Z up. Seen from the north, so
Devil's Peak is on the left and Lion's Head on the right.
"""
import os
import sys
import tempfile
import numpy as np
from numba import njit

WORK = os.environ.get('LAND_WORK', os.path.join(tempfile.gettempdir(), 'land'))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'public', 'world')
W, H = 8192, 820
AZ, EL0, EL1 = 110.0, -5.0, 17.0
EYE = 1.2
LENS = 1.35                      # vertical exaggeration of the mountain

DX = 10.0                        # erosion grid; refined to FX for the last pass
FX = 5.0
X0, X1, D0, D1 = -7000.0, 8000.0, 5200.0, 11600.0


# ── Noise ────────────────────────────────────────────────────────────────────
@njit(cache=True)
def _h(ix, iy, iz):
    n = (ix * 374761393 + iy * 668265263 + iz * 2147483647) & 0xffffffff
    n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff
    n = ((n ^ (n >> 16)) * 2246822519) & 0xffffffff
    return ((n ^ (n >> 13)) & 0xffffff) / 16777215.0 * 2 - 1


@njit(cache=True)
def _vn(x, y, z):
    ix, iy, iz = int(np.floor(x)), int(np.floor(y)), int(np.floor(z))
    fx, fy, fz = x - ix, y - iy, z - iz
    ux = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
    uy = fy * fy * fy * (fy * (fy * 6 - 15) + 10)
    uz = fz * fz * fz * (fz * (fz * 6 - 15) + 10)
    r = 0.0
    for a in range(2):
        for b in range(2):
            for c in range(2):
                w = (ux if a else 1 - ux) * (uy if b else 1 - uy) * (uz if c else 1 - uz)
                r += w * _h(ix + a, iy + b, iz + c)
    return r


@njit(cache=True)
def noise_flat(x, y, z, octv, gain, lac):
    out = np.empty(x.size, np.float32)
    for i in range(x.size):
        a, s, f, n = 1.0, 0.0, 1.0, 0.0
        for o in range(octv):
            s += a * _vn(x[i] * f + 17.3 * o, y[i] * f - 9.1 * o, z[i] * f + 4.7 * o)
            n += a
            a *= gain
            f *= lac
        out[i] = s / n
    return out


def noise(x, y, z=0.0, octv=4, gain=0.5, lac=2.03):
    x, y, z = np.broadcast_arrays(np.asarray(x, np.float64), np.asarray(y, np.float64), np.asarray(z, np.float64))
    return noise_flat(x.ravel(), y.ravel(), z.ravel(), octv, gain, lac).reshape(x.shape)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


# ── Plan of the mountain ─────────────────────────────────────────────────────
# Rim of the front table, west end first. The deep notch near x=0 is Platteklip.
RIM = np.array([
    (1640, 9320), (1540, 9010), (1400, 8800), (1160, 8730), (960, 8790), (830, 8960), (700, 8840),
    (520, 8820), (330, 8930), (170, 9000), (95, 9200), (60, 9560), (10, 9570), (-10, 9220), (-75, 9010),
    (-260, 8900), (-470, 8890), (-610, 9020), (-700, 9120), (-790, 8990), (-960, 8900), (-1130, 8930),
    (-1230, 9050), (-1330, 8960), (-1500, 9010), (-1610, 9160), (-1660, 9420), (-1500, 10900), (1200, 10900),
    (1760, 9900)], float)

# Crest lines: x, d, height. `base` is where sandstone gives way to softer rock on
# that hill, `up` and `low` the flank gradients above and below it.
RIDGES = [
    # Devil's Peak: north spur, west spur over the city, east shoulder, the Saddle.
    dict(base=600, up=1.12, low=0.80, pts=[(-2400, 8620, 990), (-2330, 8440, 905), (-2370, 8290, 770),
         (-2440, 8020, 560), (-2560, 7600, 330), (-2620, 7100, 150), (-2600, 6700, 60)]),
    dict(base=600, up=1.2, low=0.80, pts=[(-2400, 8620, 1000), (-2230, 8560, 880), (-2090, 8420, 660),
         (-1960, 8160, 420), (-1880, 7800, 230)]),
    dict(base=600, up=1.1, low=0.70, pts=[(-2380, 8620, 990), (-2470, 8640, 985), (-2560, 8650, 905), (-2700, 8640, 830),
         (-2900, 8590, 610), (-3200, 8480, 440), (-3750, 8350, 270), (-4600, 8300, 110)]),
    dict(base=600, up=1.2, low=0.80, pts=[(-2700, 8640, 820), (-2840, 8380, 560), (-3000, 8050, 330), (-3150, 7600, 150)]),
    dict(base=560, up=1.2, low=0.85, pts=[(-2400, 8620, 1000), (-2270, 8760, 900), (-2110, 8930, 770), (-1960, 9060, 735),
         (-1820, 9150, 760), (-1700, 9240, 800)]),
    # Lion's Head, its long back running into Signal Hill, and the Nek to the table.
    dict(base=470, up=1.0, low=0.66, pts=[(2560, 8015, 668), (2615, 8000, 684), (2665, 7985, 672), (2790, 7925, 520), (2910, 7860, 410),
         (3080, 7760, 335), (3350, 7640, 312), (3700, 7500, 330), (4100, 7380, 352), (4500, 7270, 345), (4900, 7170, 290),
         (5350, 7050, 190), (6000, 6950, 70)]),
    dict(base=470, up=1.0, low=0.72, pts=[(2600, 8000, 680), (2470, 8100, 500), (2330, 8220, 340), (2150, 8360, 275),
         (1930, 8520, 270), (1700, 8720, 390)]),
    dict(base=470, up=1.0, low=0.70, pts=[(2600, 8000, 680), (2560, 7800, 470), (2500, 7480, 230), (2440, 7050, 80)]),
    # The west flank stepping down toward the Apostles.
    dict(base=560, up=1.4, low=0.8, pts=[(1700, 9600, 740), (2050, 10000, 600), (2500, 10500, 500), (3000, 11200, 430)]),
]


def poly_sdf(px, py, poly):
    """Signed distance, positive inside."""
    best = np.full(px.shape, 1e12)
    inside = np.zeros(px.shape, bool)
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        e = b - a
        t = np.clip(((px - a[0]) * e[0] + (py - a[1]) * e[1]) / (e @ e), 0, 1)
        dx, dy = px - a[0] - t * e[0], py - a[1] - t * e[1]
        best = np.minimum(best, dx * dx + dy * dy)
        c = (a[1] > py) != (b[1] > py)
        with np.errstate(divide='ignore', invalid='ignore'):
            inside ^= c & (px < (b[0] - a[0]) * (py - a[1]) / (b[1] - a[1]) + a[0])
    return np.where(inside, 1, -1) * np.sqrt(best)


def ridge_height(px, py, r):
    """Crest line to flanks: straight and steep in the sandstone, concave below it."""
    out = np.zeros(px.shape)
    base, up, low = r['base'], r['up'], r['low']
    for (x0, d0, h0), (x1, d1, h1) in zip(r['pts'][:-1], r['pts'][1:]):
        ex, ey = x1 - x0, d1 - d0
        t = np.clip(((px - x0) * ex + (py - d0) * ey) / (ex * ex + ey * ey), 0, 1)
        s = np.sqrt((px - x0 - t * ex) ** 2 + (py - d0 - t * ey) ** 2 + 26 ** 2) - 26
        c = h0 + (h1 - h0) * t
        s1 = np.maximum(c - base, 0) / up
        foot = np.minimum(c, base)
        out = np.maximum(out, np.where(s < s1, c - up * s, foot * np.exp(-low * np.maximum(s - s1, 0) / np.maximum(foot, 40))))
    return out


def smax(a, b, k):
    h = np.clip(0.5 + 0.5 * (a - b) / k, 0, 1)
    return b + (a - b) * h + k * h * (1 - h)


@njit(cache=True)
def flow(h, rcv, dst, area, order, rain):
    """D8 receivers, topological order by height, drained area."""
    n, m = h.shape
    for i in range(n):
        for j in range(m):
            b, bi, bd = 0.0, i * m + j, 1.0
            for a in range(-1, 2):
                for c in range(-1, 2):
                    if a == 0 and c == 0:
                        continue
                    p, q = i + a, j + c
                    if p < 0 or q < 0 or p >= n or q >= m:
                        continue
                    d = 1.41421356 if a * c != 0 else 1.0
                    s = (h[i, j] - h[p, q]) / d
                    if s > b:
                        b, bi, bd = s, p * m + q, d
            rcv[i * m + j] = bi
            dst[i * m + j] = bd
    area[:] = rain
    for k in range(order.size - 1, -1, -1):
        i = order[k]
        if rcv[i] != i:
            area[rcv[i]] += area[i]


@njit(cache=True)
def incise(h, rcv, dst, area, order, K, dt, dx, base, crit):
    f = h.ravel()
    for k in range(order.size):
        i = order[k]
        r = rcv[i]
        if r == i or f[i] <= base:
            continue
        c = K[i] * dt * np.sqrt(max(area[i] - crit, 0.0)) / (dst[i] * dx)
        f[i] = (f[i] + c * f[r]) / (1 + c)


@njit(cache=True)
def trail(src, rcv, order, keep):
    out = src.copy()
    f = out.ravel()
    for k in range(order.size - 1, -1, -1):
        i = order[k]
        f[rcv[i]] = max(f[rcv[i]], f[i] * keep)
    return out


@njit(cache=True)
def slump(h, sed, lim, dx, it):
    """Rockfall: anything steeper than it can stand drops, and part of it stays as scree."""
    n, m = h.shape
    for k in range(it):
        for ii in range(1, n - 1):
            i = ii if k % 2 else n - 1 - ii
            for jj in range(1, m - 1):
                j = jj if k // 2 % 2 else m - 1 - jj
                l = 0.66 if sed[i, j] > 1.5 else lim[i, j]
                worst, wp, wq = 0.0, i, j
                for a in range(-1, 2):
                    for c in range(-1, 2):
                        if a == 0 and c == 0:
                            continue
                        d = 1.41421356 if a * c != 0 else 1.0
                        ex = h[i, j] - h[i + a, j + c] - l * d * dx
                        if ex > worst:
                            worst, wp, wq = ex, i + a, j + c
                if worst > 0:
                    mv = 0.4 * worst
                    s = min(sed[i, j], mv)
                    h[i, j] -= mv
                    sed[i, j] -= s
                    keep = s + 0.55 * (mv - s)
                    h[wp, wq] += keep
                    sed[wp, wq] += keep


@njit(cache=True)
def droplets(h, sed, hard, n, seed, dx, amount):
    """Rain on the slopes: cuts rills into rock and spreads what it carries as fans."""
    np.random.seed(seed)
    N, M = h.shape
    for _ in range(n):
        y, x = np.random.random() * (N - 3) + 1, np.random.random() * (M - 3) + 1
        vx = vy = 0.0
        v, w, load = 1.0, 1.0, 0.0
        for step in range(140):
            i, j = int(y), int(x)
            fy, fx = y - i, x - j
            a, b, c, d = h[i, j], h[i, j + 1], h[i + 1, j], h[i + 1, j + 1]
            gx = (b - a) * (1 - fy) + (d - c) * fy
            gy = (c - a) * (1 - fx) + (d - b) * fx
            vx = vx * 0.35 - gx * 0.65
            vy = vy * 0.35 - gy * 0.65
            l = np.sqrt(vx * vx + vy * vy)
            if l < 1e-5:
                break
            vx /= l
            vy /= l
            z = a * (1 - fx) * (1 - fy) + b * fx * (1 - fy) + c * (1 - fx) * fy + d * fx * fy
            ny, nx = y + vy, x + vx
            if ny < 1 or nx < 1 or ny >= N - 2 or nx >= M - 2:
                break
            p, q = int(ny), int(nx)
            gy2, gx2 = ny - p, nx - q
            z2 = (h[p, q] * (1 - gx2) * (1 - gy2) + h[p, q + 1] * gx2 * (1 - gy2)
                  + h[p + 1, q] * (1 - gx2) * gy2 + h[p + 1, q + 1] * gx2 * gy2)
            dz = z2 - z
            cap = max(-dz / dx, 0.02) * v * w * amount
            if dz > 0 or load > cap:
                dep = min(dz, load) if dz > 0 else (load - cap) * 0.12
                load -= dep
                for (r, s, wt) in ((i, j, (1 - fx) * (1 - fy)), (i, j + 1, fx * (1 - fy)),
                                   (i + 1, j, (1 - fx) * fy), (i + 1, j + 1, fx * fy)):
                    h[r, s] += dep * wt
                    sed[r, s] += dep * wt
            else:
                er = min((cap - load) * 0.22, -dz)
                for (r, s, wt) in ((i, j, (1 - fx) * (1 - fy)), (i, j + 1, fx * (1 - fy)),
                                   (i + 1, j, (1 - fx) * fy), (i + 1, j + 1, fx * fy)):
                    e = er * wt * (1.0 if sed[r, s] > 0.4 else hard[r, s])
                    h[r, s] -= e
                    sed[r, s] = max(sed[r, s] - e, 0)
                    load += e
            v = np.sqrt(max(v * v - dz * 0.12, 0.05))
            v = min(v, 4.0)
            w *= 0.985
            y, x = ny, nx


def terrain():
    xs = np.arange(X0, X1, DX)
    ds = np.arange(D0, D1, DX)
    x, d = np.meshgrid(xs, ds)
    # Domain warp keeps the rim from reading as a drawn polygon.
    wx = 70 * noise(x / 520, d / 520, 1, 3) + 26 * noise(x / 120, d / 120, 2, 3)
    wd = 60 * noise(x / 480, d / 480, 5, 3) + 26 * noise(x / 110, d / 110, 6, 3)
    calm = 1 - 0.7 * np.exp(-((x - 40) / 260) ** 2)
    wx, wd = wx * calm, wd * calm
    s = poly_sdf(x + wx, d + wd, RIM)

    edge = smooth(5300, 6600, d) * smooth(X0 + 100, X0 + 1500, x) * smooth(X1 - 100, X1 - 1500, x)
    plain = -6 + edge * (28 + 26 * smooth(6500, 9000, d) + 10 * noise(x / 900, d / 900, 9, 3))
    # Table: about 65 degrees overall to 560 m, then a concave apron. Beds come later, in 3D.
    out = np.maximum(-s, 0)
    klip = np.exp(-((x - 40) / 170) ** 2)
    cliff = 1082 - (2.15 + 1.6 * klip) * out
    apron = 560 * np.exp(-np.maximum(out - 235, 0) / 690) - 12
    h = smax(plain, np.where(out < 235, np.maximum(cliff, apron), apron), 20)
    for r in RIDGES:
        h = smax(h, ridge_height(x + wx * 0.45, d + wd * 0.45, r) - 12, 14)

    top = (s > 0) & (h > 1000)
    rng = np.random.default_rng(3)
    h = h + 9 * noise(x / 170, d / 170, 20, 4) + 0.8 * rng.standard_normal(h.shape)
    sed = np.zeros_like(h)

    # Elevation where sandstone starts: the table's contact is near 550 m, the outliers' vary.
    lion = smooth(900, 500, np.hypot(x - 2620, d - 8000))
    dp = smooth(1500, 700, np.hypot(x + 2400, d - 8620))
    contact = 555 - 95 * lion + 35 * dp + 95 * noise(x / 330, d / 330, 31, 3)
    # Scree cones climb into the re-entrants; the toes of the buttresses stand lower.
    from scipy.ndimage import gaussian_filter
    contact += np.clip(3.2 * (gaussian_filter(s, 13) - s), -55, 150) * smooth(420, 160, np.abs(s)) * (x > -1750)
    contact = np.where(x > 3000, 900, contact)
    rock = smooth(-20, 25, h - contact)
    # Erodibility is patchy, or every slope would carry the same corduroy.
    patch = np.exp(1.1 * noise(x / 420, d / 420, 33, 3))
    K = (patch * (0.010 * (1 - rock) + 0.0055 * rock)).ravel()
    n = h.size
    rcv, dst, area = np.empty(n, np.int64), np.empty(n), np.empty(n)
    rain = np.where(top, 0.25, 1.0).ravel() * DX * DX
    for it in range(70):
        order = np.argsort(h, axis=None, kind='stable')
        flow(h, rcv, dst, area, order, rain)
        incise(h, rcv, dst, area, order, K, 1.0, DX, 0.0, 9000.0)
        slump(h, sed, 0.70 + 1.75 * rock, DX, 2)
        if it % 5 == 4:
            soft = gaussian_filter(h, 1.0)
            h += (soft - h) * (0.30 * (1 - rock) + 0.10 * rock)
    droplets(h, sed, np.where(rock > 0.5, 0.2, 0.8), 700_000, 7, DX, 1.3)
    slump(h, sed, 0.70 + 1.75 * rock, DX, 8)
    # Refine: small rills and fans that a 10 m cell cannot hold.
    x, d = np.meshgrid(np.arange(X0, X1, FX), np.arange(D0, D1, FX))
    up = lambda a, o=1: sample(a, x, d, o)
    h, sed, rock, contact, s, patch = up(gaussian_filter(h, 0.6), 3), up(sed), up(rock), up(contact), up(s), up(patch)
    h = h.astype(np.float64)
    sed = sed.astype(np.float64)
    h += (1 - rock) * (2.2 * noise(x / 45, d / 45, 61, 3))
    droplets(h, sed, np.where(rock > 0.5, 0.15, 0.9 * np.clip(patch, 0.3, 1.6)), 2_600_000, 9, FX, 1.1)
    slump(h, sed, 0.74 + 1.9 * rock, FX, 4)
    h = gaussian_filter(h, 0.6)

    # The summit is dead flat: erosion may bite the rim but not roughen the plateau.
    in_ = smooth(0, 60, s)
    # A shallow valley feeds Platteklip, so the gorge still notches the skyline.
    flat = (1080 + 6 * noise(x / 420, d / 420, 41, 2) + 4.5 * noise(x / 60, d / 60, 42, 3) - x * 0.005
            - 40 * np.exp(-((x - 30) / 62) ** 2) - 9 * np.exp(-((x + 760) / 70) ** 2) - 7 * np.exp(-((x - 690) / 80) ** 2)
            - 0.02 * np.maximum(s, 0))
    h = np.where(s > -80, np.minimum(h, flat + 3), h)
    h = h * (1 - in_) + flat * in_
    rock = smooth(-12, 18, h - contact)

    n = h.size
    rcv, dst, area = np.empty(n, np.int64), np.empty(n), np.empty(n)
    order = np.argsort(h + 3.0 * noise(x / 38, d / 38, 75, 3), axis=None, kind='stable')
    flow(h + 3.0 * noise(x / 38, d / 38, 75, 3), rcv, dst, area, order, np.full(n, FX * FX))
    # Pale rubble leaves the foot of the cliffs and thins out down the fall line.
    foot = smooth(0.15, 0.6, rock) * smooth(420, 520, h) * np.clip(0.5 + 1.6 * noise(x / 60, d / 60, 71, 3), 0, 1)
    scree = trail(foot.astype(np.float64), rcv, order, 0.984)
    os.makedirs(WORK, exist_ok=True)
    np.savez(os.path.join(WORK, 'terrain.npz'), h=h.astype(np.float32), sed=sed.astype(np.float32),
             area=area.reshape(h.shape).astype(np.float32), contact=contact.astype(np.float32),
             rock=rock.astype(np.float32), s=s.astype(np.float32), scree=gaussian_filter(scree, 0.7).astype(np.float32))
    print('terrain', h.shape, h.min(), h.max())


# ── Cliffs ───────────────────────────────────────────────────────────────────
# Beds, top down: (true thickness, share of the smooth slope it uses up). A bed that
# uses little slope stands sheer; a thin one that uses a lot is a ledge where scrub grows.
TABLE_BEDS = [(8, 14), (74, 24), (4, 10), (46, 14), (5, 22), (92, 32), (14, 58), (40, 14), (3, 7), (34, 14), (6, 26),
              (76, 30), (26, 74), (52, 24), (5, 18), (30, 18), (12, 30)]
LION_BEDS = [(6, 13), (46, 19), (5, 19), (52, 27), (15, 36), (24, 15), (8, 20), (20, 19)]
HILLS = [  # name, beds, crest height, x range, d range, floor of the volume
    ('table', TABLE_BEDS, 1082, (-1800, 2100), (8240, 9760), 400),
    ('devil', TABLE_BEDS, 1082, (-3500, -1796), (7900, 9400), 440),
    ('lion', LION_BEDS, 668, (2150, 3150), (7650, 8350), 400),
]
VOX = 4.0


def bed_knots(beds, crest):
    t = np.array(beds, float)
    t[:, 1] *= t[:, 0].sum() / t[:, 1].sum()
    y = crest - np.r_[0, np.cumsum(t[:, 0])]
    g = crest - np.r_[0, np.cumsum(t[:, 1])]
    return y[::-1].copy(), g[::-1].copy()


@njit(cache=True)
def _cell(x, y, k):
    """Worley cell on a jittered grid: random value of the cell, distance to its edge."""
    ix, iy = int(np.floor(x)), int(np.floor(y))
    d1, d2, v = 9.0, 9.0, 0.0
    for a in range(-1, 2):
        for b in range(-1, 2):
            px = ix + a + 0.5 + 0.42 * _h(ix + a, iy + b, k)
            py = iy + b + 0.5 + 0.42 * _h(ix + a, iy + b, k + 7919)
            d = np.sqrt((px - x) ** 2 + (py - y) ** 2)
            if d < d1:
                d2, d1, v = d1, d, _h(ix + a, iy + b, k + 104729)
            elif d < d2:
                d2 = d
    return v, d2 - d1


@njit(cache=True)
def carve(F, hs, rock, dip, x0, d0, z0, vox, ky, kg, step):
    """F(z, d, x) > 0 inside. Beds step the slope; joints break each bed into blocks."""
    nz, nd, nx = F.shape
    for k in range(nz):
        z = z0 + k * vox
        for j in range(nd):
            for i in range(nx):
                x, d = x0 + i * vox, d0 + j * vox
                r = rock[j, i]
                yb = z + dip[j, i]
                b = np.searchsorted(ky, yb)
                if b <= 0 or b >= ky.size:
                    g, sheer = yb, 0.0
                else:
                    t = (yb - ky[b - 1]) / (ky[b] - ky[b - 1])
                    m = (kg[b] - kg[b - 1]) / (ky[b] - ky[b - 1])
                    g = kg[b - 1] + t * (kg[b] - kg[b - 1])
                    sheer = 1.0 if m < 0.9 else 0.25
                # Ledges fade in and out along the face.
                q = step[j, i] * min(1.0, max(0.12, 0.72 + 1.0 * _vn(x / 340 + 7.7, d / 340, yb / 95)))
                g = z + r * q * (g - yb)
                f = hs[j, i] - g
                if r > 0.02 and abs(f) < 70:
                    wx = x + 16 * _vn(x / 46, d / 46, z / 150) + 7 * _vn(x / 17, d / 17, z / 50)
                    wd = d + 16 * _vn(x / 46 + 9, d / 46, z / 150)
                    big, eb = _cell(wx / 120, wd / 120, 5 + b // 6)
                    mid, em = _cell(wx / 52, wd / 52, 40 + b // 3)
                    blk, e = _cell(wx / 21, wd / 21, 100 + b)
                    deep = max(0.0, _vn(x / 130, d / 130, z / 300 + 3))
                    lay = _vn(x / 260, d / 260, yb / 8.0) + 0.6 * _vn(x / 90, d / 90, yb / 4.0)
                    fr = _vn(x / 9.0, d / 9.0, z / 11.0) + 0.6 * _vn(x / 5.0, d / 5.0, z / 5.0)
                    crack = 16 * max(0.0, 1 - eb / 0.07) * (0.3 + deep) + 11 * max(0.0, 1 - em / 0.09) * deep
                    f += r * (0.35 + 0.65 * sheer) * (15 * big + 7 * mid + 3.2 * blk - crack + 4.2 * lay + 3.6 * fr)
                elif abs(f) < 20:
                    f += 1.2 * _vn(x / 14, d / 14, z / 14)
                F[k, j, i] = f


def sample(a, x, d, order=1):
    """Read a grid of either resolution at world positions."""
    from scipy.ndimage import map_coordinates
    dx = DX if a.shape[1] == round((X1 - X0) / DX) else FX
    return map_coordinates(a, [(d - D0) / dx, (x - X0) / dx], order=order, mode='nearest')


def dip_at(x, d):
    # Beds are level to the eye but not ruled: they sag, and thin out sideways.
    return 9 * noise(x / 1300, d / 1300, 51, 2) + 3.5 * noise(x / 210, d / 210, 52, 2) + x * 0.006


def step_at(x, d):
    # The table is terraced; the outliers are steep slopes with rock showing through.
    return 1 - 0.55 * smooth(-1650, -2050, x) - 0.15 * smooth(2000, 2300, x)


@njit(cache=True)
def seen(az, el, r_order, half, tol):
    """Front-to-back sweep: which ground points clear everything nearer on their bearing."""
    top = np.full(24000, -1e9)
    vis = np.zeros(az.size, np.bool_)
    for i in r_order:
        a = int((az[i] + 120) * 100)
        lo, hi = max(a - half[i], 0), min(a + half[i] + 1, top.size)
        for b in range(lo, hi):
            if el[i] > top[b] - tol:
                vis[i] = True
            top[b] = max(top[b], el[i] - tol)
    return vis


def massif():
    from skimage.measure import marching_cubes
    t = np.load(os.path.join(WORK, 'terrain.npz'))
    hf = t['h']
    V, T, HID, n0 = [], [], [], 0
    for idx, (name, beds, crest, (xa, xb), (da, db), z0) in enumerate(HILLS):
        xs, ds = np.arange(xa, xb, VOX), np.arange(da, db, VOX)
        X, D = np.meshgrid(xs, ds)
        hs = sample(hf, X, D, 3)
        rock = sample(t['rock'], X, D)
        nz = int((hs.max() + 30 - z0) / VOX)
        F = np.empty((nz, len(ds), len(xs)), np.float32)
        ky, kg = bed_knots(beds, crest)
        carve(F, hs.astype(np.float64), rock.astype(np.float64), dip_at(X, D), float(xa), float(da), float(z0), VOX, ky, kg, step_at(X, D))
        v, f, _, _ = marching_cubes(F, 0.0, spacing=(VOX, VOX, VOX), allow_degenerate=False)
        v = np.stack([v[:, 2] + xa, v[:, 1] + da, v[:, 0] + z0], 1)
        # Flakes that the joints cut loose would hang in the air.
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]]])
        _, lab = connected_components(coo_matrix((np.ones(len(e), np.int8), (e[:, 0], e[:, 1])), (len(v), len(v))), False)
        f = f[lab[f[:, 0]] == np.bincount(lab).argmax()]
        used = np.unique(f)
        m = np.zeros(len(v), np.int64)
        m[used] = np.arange(len(used))
        v, f = v[used], m[f]
        V.append(v)
        T.append(f + n0)
        HID.append(np.full(len(v), idx, np.uint8))
        n0 += len(v)
        print(name, F.shape, len(v), len(f), flush=True)
    # The rest of the ground, wherever no volume covers it.
    xs, ds = np.arange(X0, X1, FX), np.arange(D0, D1, FX)
    X, D = np.meshgrid(xs, ds)
    cover = np.zeros(X.shape, bool)
    for _, _, _, (xa, xb), (da, db), z0 in HILLS:
        cover |= (X >= xa) & (X < xb - VOX) & (D > da) & (D < db - VOX) & (hf > z0 + 4)
    ids = np.arange(X.size).reshape(X.shape)
    keep = ~(cover[:-1, :-1] & cover[:-1, 1:] & cover[1:, :-1] & cover[1:, 1:])
    # Full detail only where the viewer can see it; hidden ground stays, coarser, to cast shadows.
    P = level(np.stack([X.ravel(), D.ravel(), hf.ravel()], 1))
    r = np.hypot(P[:, 0], P[:, 1])
    vis = seen(np.degrees(np.arctan2(P[:, 0], P[:, 1])), np.degrees(np.arctan2(P[:, 2] - EYE, r)),
               np.argsort(r), (np.degrees(FX / r) * 50).astype(np.int64) + 1, 0.06).reshape(X.shape)
    q = 4
    nb, mb = (X.shape[0] - 1) // q, (X.shape[1] - 1) // q
    blk = lambda a: a[:nb * q, :mb * q].reshape(nb, q, mb, q)
    fine = np.repeat(np.repeat(blk(vis[:-1, :-1]).any((1, 3)), q, 0), q, 1)
    full = np.zeros(keep.shape, bool)
    full[:nb * q, :mb * q] = fine
    k1 = keep & full
    cs = ids[::q, ::q]
    k2 = ~blk(vis[:-1, :-1]).any((1, 3)) & blk(keep).any((1, 3))
    quad = lambda g, m: np.stack([g[:-1, :-1][m], g[:-1, 1:][m], g[1:, 1:][m], g[1:, :-1][m]], 1)
    Q = np.concatenate([quad(ids, k1), quad(cs[:nb + 1, :mb + 1], k2)])
    used = np.unique(Q)
    m = np.zeros(X.size, np.int64)
    m[used] = np.arange(len(used))
    Q = m[Q]
    V.append(np.stack([X.ravel(), D.ravel(), hf.ravel()], 1)[used])
    T.append(np.concatenate([Q[:, [0, 1, 2]], Q[:, [0, 2, 3]]]) + n0)
    print('ground', len(used), len(Q) * 2, flush=True)
    HID.append(np.full(len(used), 9, np.uint8))
    v, f, hill = np.concatenate(V).astype(np.float32), np.concatenate(T).astype(np.int32), np.concatenate(HID)
    alb, wood = paint(v, f, hill)
    haze = haze_at(v[:, 0], v[:, 1], v[:, 2])
    # Canopy: woodland stands proud of the ground it grows on.
    v[:, 2] += wood * np.maximum(0, 6 * noise(v[:, 0] / 9, v[:, 1] / 9, 3.0, 2) + 2) * (hill == 9)
    v[:, 2] += (1 - wood) * (hill == 9) * smooth(60, 160, v[:, 2]) * 2.6 * np.maximum(0, noise(v[:, 0] / 10, v[:, 1] / 10, 8.0, 3))
    np.savez(os.path.join(WORK, 'massif.npz'), v=level(v), f=f, alb=alb, haze=haze)


# ── Surface colour ───────────────────────────────────────────────────────────
def lerp(a, b, t):
    t = np.asarray(t)[..., None]
    return a * (1 - t) + b * t


def paint(v, f, hill):
    """Linear albedo per vertex: weathered sandstone, scrub on every ledge, bush in the kloofs."""
    from scipy.ndimage import gaussian_filter
    t = np.load(os.path.join(WORK, 'terrain.npz'))
    x, d, z = v[:, 0].astype(float), v[:, 1].astype(float), v[:, 2].astype(float)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    fn = np.cross(b - a, c - a)
    n = np.zeros_like(v)
    for k in range(3):
        for i in range(3):
            n[:, i] += np.bincount(f[:, k], fn[:, i], len(v))
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    up = np.abs(n[:, 2])
    h = t['h']
    hollow = sample((gaussian_filter(h, 7) - gaussian_filter(h, 1.5)), x, d)
    area = np.log10(np.maximum(sample(t['area'], x, d), 25))
    rock, scree = sample(t['rock'], x, d), sample(t['scree'], x, d)
    n1 = noise(x / 260, d / 260, z / 120, 4)
    n2 = noise(x / 34, d / 34, z / 34, 4)
    n3 = noise(x / 9, d / 9, z / 9, 3)
    yb = z + dip_at(x, d)
    band = noise(x / 420, d / 420, yb / 9, 3)
    streak = noise(x / 11, d / 11, z / 170, 3)
    grey, pale = np.array([.278, .260, .226]), np.array([.450, .402, .318])
    ochre, stain = np.array([.40, .285, .160]), np.array([.105, .098, .09])
    col = lerp(np.broadcast_to(grey, v.shape), pale, np.clip(0.45 + 1.1 * band + 0.5 * n2, 0, 1))
    warm = noise(x / 80, d / 80, z / 55 + 40, 5, 0.62) + 0.3 * band + 0.25 * n3
    col = lerp(col, ochre, 0.62 * smooth(0.10, 0.62, warm))
    col = lerp(col, stain, 0.62 * smooth(0.08, 0.5, streak + 0.3 * n1))
    # Scrub.
    fyn, dry, bush = np.array([.092, .098, .055]), np.array([.205, .172, .098]), np.array([.036, .049, .024])
    veg = lerp(np.broadcast_to(fyn, v.shape), dry, np.clip(0.32 + 0.9 * n1 + 0.7 * n2, 0, 1) * 0.8)
    wet = smooth(0.5, 5.5, hollow + 1.4 * n2) * 0.7 + 0.5 * smooth(3.6, 5.0, area + 0.5 * n2)
    veg = lerp(veg, bush, np.clip(wet, 0, 1))
    wood = smooth(420, 170, z + 260 * n1) * smooth(0.02, 0.22, noise(x / 520, d / 520, 81, 4) + 0.10)
    veg = lerp(veg, bush * 0.85, 0.85 * wood)
    # Single bushes and blocks, a pixel or two each: slopes are grainy, not airbrushed.
    grain = noise(x / 7, d / 7, z / 14 + 30, 2)
    veg = lerp(veg, bush, 0.75 * smooth(0.08, 0.42, grain + 0.35 * n2))
    veg = lerp(veg, np.array([.33, .295, .235]), 0.6 * smooth(0.34, 0.62, noise(x / 8, d / 8, z / 9 + 60, 2) + 0.35 * n1) * smooth(140, 330, z))
    veg *= (1 + 0.42 * n3 + 0.2 * n2)[:, None]
    rubble = np.array([.30, .262, .208])
    veg = lerp(veg, rubble, 0.62 * np.clip(scree, 0, 1) ** 1.3 * smooth(-0.35, 0.35, n2 + 0.5 * n3) * (1 - 0.7 * np.clip(wet, 0, 1)))
    face = smooth(0.80, 0.52, up + 0.22 * n2 + 0.10 * n3) * smooth(0.05, 0.5, rock)
    face *= 1 - 0.55 * smooth(-1750, -2050, x) * smooth(-0.25, 0.35, n1 + 0.8 * n2)
    face = np.maximum(face, 0.75 * smooth(0.62, 0.42, up))
    # Bush climbs the clefts and hangs in the wet joints.
    face *= 1 - 0.75 * smooth(5, 16, hollow + 5 * n2) * smooth(0.25, 0.55, up + 0.2 * n3)
    out = lerp(veg, col * (1 + 0.16 * n3)[:, None], face)
    return np.clip(out, 0.012, 0.7).astype(np.float32), wood


def haze_at(x, d, z):
    """0..1. Thick on the plain, thin at the summit; separates the outliers from the table."""
    r = np.hypot(x, d)
    tau = 0.80 * np.where(r < 9000, 0.30 + 0.70 * np.maximum(r - 4200, 0) / 4800, 1 + (r - 9000) / 11000)
    q = np.maximum(z, 1) / 560
    return (1 - np.exp(-tau * (1 - np.exp(-q)) / q)).astype(np.float32)


def level(v):
    """Vertical scale for the lens. The summit has to be flat to the eye, so heights also
    grow with distance: rim points 700 m apart in depth then sit on one line."""
    out = v.copy()
    out[:, 2] *= LENS * (np.hypot(v[:, 0], v[:, 1]) / 9000) ** 0.8
    return out


# ── The rest of the horizon ──────────────────────────────────────────────────
def erode(h, dx, K, steps, crit, lim):
    n = h.size
    rcv, dst, area = np.empty(n, np.int64), np.empty(n), np.empty(n)
    from scipy.ndimage import gaussian_filter
    sed = np.zeros_like(h)
    for it in range(steps):
        order = np.argsort(h, axis=None, kind='stable')
        flow(h, rcv, dst, area, order, np.full(n, dx * dx))
        incise(h, rcv, dst, area, order, K.ravel(), 1.0, dx, 0.0, crit)
        slump(h, sed, np.full(h.shape, lim), dx, 2)
        if it % 4 == 3:
            h += 0.22 * (gaussian_filter(h, 1.0) - h)
    return h, area.reshape(h.shape)


def country():
    """Low hills either side, a far range in the east, and the flat ground in front."""
    for name, dx, x0, x1, d0, d1 in (('ring', 26.0, -15000, 15000, -7000, 14000), ('range', 90.0, -56000, 34000, -16000, 52000)):
        x, d = np.meshgrid(np.arange(x0, x1, dx), np.arange(d0, d1, dx))
        r, az = np.hypot(x, d), np.degrees(np.arctan2(x, d))
        if name == 'ring':
            env = smooth(5600, 8200, r) * smooth(15000, 11500, r)
            tall = 95 + 150 * np.exp(-((az + 62) / 20) ** 2) + 70 * np.exp(-((az + 30) / 9) ** 2) \
                + 105 * np.exp(-((az - 55) / 13) ** 2) + 60 * np.exp(-((az - 92) / 15) ** 2)
            box = smooth(X0 - 900, X0 + 700, x) * smooth(X1 + 900, X1 - 700, x) * smooth(D0 - 600, D0 + 600, d)
            n = noise(x / 3100 + 3, d / 3100, 91, 5)
            h = env * tall * np.clip(0.55 + 1.15 * n, 0.0, 2) + 5 * noise(x / 300, d / 300, 92, 4)
            h = h * (1 - box) - 14 * box
            h, area = erode(h, dx, 0.006 * np.exp(1.2 * noise(x / 900, d / 900, 93, 3)), 40, 3e4, 0.6)
            h = np.where(r < 5600, -6, h)
        else:
            env = smooth(24000, 34000, r) * smooth(52000, 46000, r)
            tall = 260 + 1050 * np.exp(-((az + 47) / 17) ** 2) + 420 * np.exp(-((az + 78) / 13) ** 2) + 230 * np.exp(-((az - 62) / 20) ** 2)
            n = noise(x / 9000 + 5, d / 9000, 94, 5)
            h = env * tall * np.clip(0.62 + 0.95 * (0.7 - np.abs(noise(x / 7000, d / 7000, 95, 4)) * 2.2) * 0.8 + 0.6 * n, 0.02, 1.6)
            h, area = erode(h - 6, dx, 0.010 * np.exp(0.9 * noise(x / 3000, d / 3000, 96, 3)), 45, 1e5, 0.95)
        gy, gx = np.gradient(h, dx)
        up = 1 / np.sqrt(1 + gx ** 2 + gy ** 2)
        n1, n2 = noise(x / 700, d / 700, 97, 4), noise(x / (3 * dx), d / (3 * dx), 98, 3)
        fyn, dry, bush = np.array([.092, .098, .055]), np.array([.20, .168, .096]), np.array([.040, .052, .027])
        col = lerp(np.broadcast_to(fyn, h.shape + (3,)), dry, np.clip(0.5 + 1.1 * n1 + 0.5 * n2, 0, 1) * 0.85)
        col = lerp(col, bush, np.clip(0.8 * smooth(4.6, 6.0, np.log10(area) + 0.5 * n2) + 0.8 * smooth(0.05, 0.3, noise(x / 1500, d / 1500, 99, 5)), 0, 1))
        col = lerp(col, np.array([.27, .24, .20]), 0.7 * smooth(0.86, 0.74, up))
        if name == 'ring':  # hedgerows and copses give the plain some grain at the skyline
            h = h + 9 * smooth(0.12, 0.3, noise(x / 210, d / 210, 90, 4)) * smooth(5600, 6400, r) * (1 - box) * np.clip(1 + n2, 0, 2)
        i = np.arange(h.size).reshape(h.shape)
        ok = (np.maximum.reduce([h[:-1, :-1], h[1:, 1:], h[:-1, 1:], h[1:, :-1]]) > -3) & (np.abs(az[:-1, :-1]) < 113) & (r[:-1, :-1] > 5600)
        f = np.stack([i[:-1, :-1][ok], i[:-1, 1:][ok], i[1:, 1:][ok], i[1:, :-1][ok]], 1)
        used = np.unique(f)
        m = np.zeros(h.size, np.int64)
        m[used] = np.arange(len(used))
        v = np.stack([x.ravel(), d.ravel(), h.ravel()], 1)[used]
        hz = haze_at(v[:, 0], v[:, 1], v[:, 2])
        v[:, 2] *= LENS
        np.savez(os.path.join(WORK, name + '.npz'), v=v.astype(np.float32), f=m[f].astype(np.int32),
                 alb=np.clip(col.reshape(-1, 3)[used], .012, .6).astype(np.float32), haze=hz)
        print(name, h.shape, len(used), h.max())
    # Flat ground from the viewer's feet to the horizon.
    rr = np.geomspace(6, 90000, 420)
    aa = np.radians(np.linspace(-114, 114, 1400))
    A, Rr = np.meshgrid(aa, rr)
    x, d = Rr * np.sin(A), Rr * np.cos(A)
    lr = np.log(Rr) * 9
    n = noise(A * 22, lr * 0.8, 3, 3)
    col = lerp(np.broadcast_to(np.array([.085, .09, .05]), x.shape + (3,)), np.array([.19, .165, .10]), np.clip(0.45 + 1.1 * n, 0, 1))
    hz = 1 - np.exp(-0.95 * np.where(Rr < 9000, 0.75 + 0.25 * Rr / 9000, 1 + (Rr - 9000) / 11000))
    i = np.arange(x.size).reshape(x.shape)
    f = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    np.savez(os.path.join(WORK, 'plain.npz'), v=np.stack([x.ravel(), d.ravel(), 13 * smooth(4300, 5800, Rr).ravel()], 1).astype(np.float32), f=f.astype(np.int32),
             alb=col.reshape(-1, 3).astype(np.float32), haze=hz.ravel().astype(np.float32))


# ── Blender ──────────────────────────────────────────────────────────────────
SUN_FAR = (-84.0, 23.0)          # azimuth from the view axis, elevation; see `far`
SUN_NEAR = (-56.0, 22.0)         # the scene's sun is at (-40.7, 17.5): still behind, a little more round the side


def scene():
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.render.threads_mode, sc.render.threads = 'FIXED', int(os.environ.get('LAND_THREADS', 2))
    sc.render.film_transparent = True
    sc.view_settings.view_transform = 'Raw'
    sc.render.image_settings.file_format = 'OPEN_EXR'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.render.image_settings.color_depth = '16'
    sc.cycles.pixel_filter_type = 'BLACKMAN_HARRIS'
    sc.cycles.filter_width = 1.25
    sc.cycles.use_adaptive_sampling = False
    sc.world = bpy.data.worlds.new('sky')
    return bpy, sc


def add_mesh(bpy, name, v, f, attrs, smooth_=True):
    me = bpy.data.meshes.new(name)
    k = f.shape[1]
    me.vertices.add(len(v))
    me.vertices.foreach_set('co', np.asarray(v, np.float32).ravel())
    me.loops.add(f.size)
    me.loops.foreach_set('vertex_index', f.ravel().astype(np.int32))
    me.polygons.add(len(f))
    me.polygons.foreach_set('loop_start', np.arange(0, f.size, k, dtype=np.int32))
    me.update(calc_edges=True)
    me.polygons.foreach_set('use_smooth', np.full(len(f), smooth_))
    for key, val in attrs.items():
        at = me.attributes.new(key, 'FLOAT_VECTOR', 'POINT')
        at.data.foreach_set('vector', np.asarray(val, np.float32).ravel())
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def pass_material(bpy, name, attr=None, clay=0.3):
    """attr: show that vertex attribute unlit. None: neutral clay, for the light passes."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    # Millions of glowing triangles would otherwise all be entered in the light tree.
    m.cycles.emission_sampling = 'NONE'
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    if attr:
        a = nt.nodes.new('ShaderNodeAttribute')
        a.attribute_name = attr
        e = nt.nodes.new('ShaderNodeEmission')
        nt.links.new(a.outputs['Vector'], e.inputs['Color'])
        nt.links.new(e.outputs[0], out.inputs[0])
    else:
        b = nt.nodes.new('ShaderNodeBsdfDiffuse')
        b.inputs['Color'].default_value = (clay, clay, clay, 1)
        nt.links.new(b.outputs[0], out.inputs[0])
    return m


def panorama(bpy, sc, a0, a1, e0, e1, scale):
    import math
    cam = bpy.data.cameras.new('eye')
    o = bpy.data.objects.new('eye', cam)
    sc.collection.objects.link(o)
    sc.camera = o
    o.location = (0, 0, EYE)
    o.rotation_euler = (math.pi / 2, 0, 0)
    cam.type, cam.panorama_type = 'PANO', 'EQUIRECTANGULAR'
    cam.longitude_min, cam.longitude_max = math.radians(a0), math.radians(a1)
    cam.latitude_min, cam.latitude_max = math.radians(e0), math.radians(e1)
    cam.clip_start, cam.clip_end = 0.1, 1e6
    sc.render.resolution_x = round((a1 - a0) / (2 * AZ) * W * scale)
    sc.render.resolution_y = round((e1 - e0) / (EL1 - EL0) * H * scale)


def sun_lamp(bpy, sc, direction, soft=1.5):
    import math
    import mathutils
    l = bpy.data.lights.new('sun', 'SUN')
    l.energy, l.angle = math.pi, math.radians(soft)
    o = bpy.data.objects.new('sun', l)
    o.rotation_euler = mathutils.Vector(direction).to_track_quat('Z', 'Y').to_euler()
    sc.collection.objects.link(o)
    return o


def sky_dome(sc):
    """A neutral overcast dome, brighter overhead, so slopes keep their form without the sun."""
    w = sc.world
    w.use_nodes = True
    nt = w.node_tree
    g = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    ramp = nt.nodes.new('ShaderNodeMapRange')
    ramp.inputs['From Min'].default_value, ramp.inputs['From Max'].default_value = 0.0, 1.0
    ramp.inputs['To Min'].default_value, ramp.inputs['To Max'].default_value = 0.45, 1.30
    nt.links.new(g.outputs['Generated'], sep.inputs[0])
    nt.links.new(sep.outputs['Z'], ramp.inputs['Value'])
    nt.links.new(ramp.outputs[0], nt.nodes['Background'].inputs['Strength'])
    nt.nodes['Background'].inputs['Color'].default_value = (1, 1, 1, 1)


def shoot(bpy, sc, path, spp, denoise):
    sc.cycles.samples = spp
    sc.cycles.use_denoising = denoise
    if denoise:
        sc.cycles.denoiser = 'OPENIMAGEDENOISE'
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


def far(tag='far', a0=-AZ, a1=AZ, e0=EL0, e1=EL0 + 600 / H * (EL1 - EL0), scale=1.0, spp=28):
    """Three passes. The far sun sits further round to the side than the scene's sun:
    from the true position every cliff that faces the viewer would be in its own shade."""
    a0, a1, e0, e1, scale, spp = map(float, (a0, a1, e0, e1, scale, spp))
    bpy, sc = scene()
    objs = []
    for name in ('massif', 'ring', 'range', 'plain'):
        r = np.load(os.path.join(WORK, name + '.npz'))
        objs.append(add_mesh(bpy, name, r['v'], r['f'], dict(alb=r['alb'], haze=np.repeat(r['haze'][:, None], 3, 1))))
    mats = {k: pass_material(bpy, k, None if k == 'clay' else k) for k in ('alb', 'haze', 'clay')}
    for o in objs:
        o.data.materials.append(mats['alb'])

    def wear(k):
        for o in objs:
            o.data.materials[0] = mats[k]
    panorama(bpy, sc, a0, a1, e0, e1, scale)
    p = lambda k: os.path.join(WORK, f'{tag}_{k}.exr')
    sc.cycles.max_bounces = 1
    sc.cycles.diffuse_bounces = 1
    for k in ('alb', 'haze'):
        wear(k)
        shoot(bpy, sc, p(k), int(spp), False)
    wear('clay')
    az, el = np.radians(SUN_FAR)
    s = sun_lamp(bpy, sc, (np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)))
    shoot(bpy, sc, p('sun'), int(spp), True)
    bpy.data.objects.remove(s)
    sky_dome(sc)
    shoot(bpy, sc, p('sky'), int(spp), True)


# ── Plants ───────────────────────────────────────────────────────────────────
class Heap:
    """Collects triangles with colour and a leaf flag, for one Blender mesh."""

    def __init__(self):
        self.v, self.f, self.c, self.l, self.n = [], [], [], [], 0

    def add(self, v, f, c, leaf):
        self.v.append(np.asarray(v, np.float32))
        self.f.append(np.asarray(f, np.int64) + self.n)
        self.c.append(np.broadcast_to(np.asarray(c, np.float32), v.shape))
        self.l.append(np.full(len(v), leaf, np.float32))
        self.n += len(v)

    def join(self):
        return tuple(np.concatenate(a) for a in (self.v, self.f, self.c, self.l))


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


def grow(rng, trunk, targets, step, reach, wander=0.25, lift=0.0, iters=260):
    """Space colonisation: every target pulls the nearest twig until something gets there."""
    from scipy.spatial import cKDTree
    P = [p for p in trunk]
    par = [-1] + list(range(len(trunk) - 1))
    T = targets.copy()
    for _ in range(iters):
        if len(T) == 0:
            break
        A = np.array(P)
        dist, i = cKDTree(A).query(T)
        T, i, dist = T[dist > reach], i[dist > reach], dist[dist > reach]
        if len(T) == 0:
            break
        D = np.zeros_like(A)
        np.add.at(D, i, unit(T - A[i]))
        on = np.unique(i)
        g = unit(unit(D[on]) + wander * rng.standard_normal((len(on), 3)) + [0, 0, lift])
        q = A[on] + g * step
        d2, _ = cKDTree(A).query(q)
        ok = d2 > step * 0.45
        if not ok.any():
            q, ok = A[on] + unit(rng.standard_normal((len(on), 3))) * step, np.ones(len(on), bool)
        for a, b in zip(on[ok], q[ok]):
            P.append(b)
            par.append(a)
    return np.array(P), np.array(par)


def limbs(heap, P, par, base, tip, expo, colour, rng, sides=5):
    """Pipe model for thickness, one tapered prism per segment."""
    r = np.full(len(P), 1.0)
    acc = np.zeros(len(P))
    for i in range(len(P) - 1, 0, -1):
        r[i] = acc[i] if acc[i] > 0 else 1.0
        acc[par[i]] += r[i]
    r[0] = acc[0]
    r = r ** (1 / expo)
    r = tip + (base - tip) * (r - 1) / max(r[0] - 1, 1e-6)
    i = np.arange(1, len(P))
    a, b = P[par[i]], P[i]
    t = unit(b - a)
    u = unit(np.cross(t, [0.31, 0.17, 0.93]))
    w = np.cross(t, u)
    th = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    ring = np.cos(th)[None, :, None] * u[:, None] + np.sin(th)[None, :, None] * w[:, None]
    ra = np.minimum(r[par[i]], r[i] * 1.9)
    v = np.concatenate([a[:, None] + ring * ra[:, None, None], b[:, None] + ring * r[i][:, None, None]], 1).reshape(-1, 3)
    k = np.arange(sides)
    kk = (k + 1) % sides
    q = np.concatenate([np.stack([k, kk, kk + sides], 1), np.stack([k, kk + sides, k + sides], 1)])
    f = (q[None] + (np.arange(len(i)) * 2 * sides)[:, None, None]).reshape(-1, 3)
    c = np.asarray(colour) * (1 + 0.28 * noise(v[:, 0] * 3, v[:, 1] * 3, v[:, 2] * 1.2, 3))[:, None]
    heap.add(v, f, c, 0.0)
    return r


def blades(heap, base, tip, width, colour, rng):
    """One triangle each: needles and small leaves."""
    ax = unit(tip - base)
    side = unit(np.cross(ax, rng.standard_normal(ax.shape))) * width[:, None]
    root = base * 0.8 + tip * 0.2
    v = np.stack([root - side, tip, root + side], 1).reshape(-1, 3)
    heap.add(v, np.arange(len(v)).reshape(-1, 3), np.repeat(colour, 3, 0), 1.0)


def stone_pine(seed, height, spread, lean=(0.1, 0.0), bare=0.58, density=1.0):
    """Pinus pinea in an exposed place: bare leaning trunk, limbs like umbrella ribs, a flat broken crown."""
    rng = np.random.default_rng(seed)
    hp = Heap()
    lean = np.array([lean[0], lean[1], 0.0])
    top = np.array([0, 0, height * bare]) + lean * height * 0.6
    k = np.linspace(0, 1, 16)[:, None]
    bend = np.array([rng.uniform(-.5, .5), rng.uniform(-.4, .4), 0]) * height * 0.06
    trunk = top * k + bend * np.sin(k * np.pi) + lean * height * 0.12 * k ** 2
    c0 = trunk[-1] + lean * height * 0.35
    # Foliage lobes on a flat dome, swept a little downwind and never evenly spaced.
    L, tries = [], 0
    while len(L) < int(30 * density) and tries < 6000:
        tries += 1
        a, q = rng.uniform(0, 2 * np.pi), np.sqrt(rng.uniform(0.0, 1))
        x, y = q * np.cos(a) * spread, q * np.sin(a) * spread * 0.9
        rad = spread * rng.uniform(0.21, 0.37) * (1.08 - 0.30 * q)
        z = (height * (1 - bare) * 0.74) * (1 - 0.62 * q ** 2.6) + rng.normal(0, 0.045) * height * 0.5 - rad * 0.35
        p = np.array([x + 0.12 * spread, y, z])
        if all(np.hypot(*(p - o)[:2]) > 0.47 * (rad + r2) for o, r2 in L):
            L.append((p, rad))
    tar, tb, td = [], [], []
    for p, rad in L:
        flat = rng.uniform(0.58, 0.84)
        n = int(26 + 34 * (rad / 1.5) ** 2)
        d = unit(rng.standard_normal((n, 3)))
        d[:, 2] = np.abs(d[:, 2]) * 0.9 - 0.12
        tar.append(c0 * [1, 1, 0] + [0, 0, trunk[-1][2]] + p + d * rad * [1, 1, flat] * rng.uniform(0.55, 0.9, (n, 1)))
        m = int(330 * rad ** 2 * density)
        d = unit(rng.standard_normal((m, 3)))
        d[:, 2] = np.where(d[:, 2] < -0.15, -d[:, 2] * rng.uniform(0, 1, m), d[:, 2])
        d = unit(d)
        lump = 1 + 0.30 * noise(d[:, 0] * 2.6 + p[0], d[:, 1] * 2.6 + p[1], d[:, 2] * 2.6 + p[2], 3)
        tb.append(c0 * [1, 1, 0] + [0, 0, trunk[-1][2]] + p + d * (rad * lump)[:, None] * [1, 1, flat] * rng.uniform(0.72, 1.0, (m, 1)))
        td.append(unit(d * [1, 1, 0.8] + [0, 0, 0.75]))
    P, par = grow(rng, trunk, np.concatenate(tar), 0.26, 0.34, 0.22, 0.05)
    limbs(hp, P, par, height * 0.0205, 0.013, 2.25, (.150, .108, .080), rng)
    tb, td = np.concatenate(tb), np.concatenate(td)
    n, k = len(tb), 17
    d = unit(np.repeat(td, k, 0) * 0.85 + rng.standard_normal((n * k, 3)) * 0.62)
    b = np.repeat(tb, k, 0) + rng.normal(0, 0.03, (n * k, 3))
    ln = rng.uniform(0.12, 0.21, n * k)
    tone = np.repeat(rng.uniform(0, 1, n), k) * 0.7 + 0.3 * rng.uniform(0, 1, n * k)
    c = lerp(np.broadcast_to([.034, .056, .022], (n * k, 3)), np.array([.098, .128, .042]), tone)
    blades(hp, b, b + d * ln[:, None], np.full(n * k, 0.012), c, rng)
    return hp.join()


def broadleaf(seed, height, w, wind=0.35, tone=0, leaf=0.075, fill=1.0, stems=4, spray=0.12):
    """Milkwood and scrub: many low stems under a dense canopy that the wind has planed off.

    Leaves sit in sprays over a dark inner mass; without it a canopy of affordable leaf
    count lets the sky through as an even stipple."""
    rng = np.random.default_rng(seed)
    hp = Heap()
    dark, light = [((.024, .038, .018), (.082, .102, .038)),      # milkwood
                   ((.044, .056, .026), (.140, .148, .062)),      # taaibos
                   ((.110, .118, .088), (.250, .248, .185)),      # slangbos, grey
                   ((.085, .074, .034), (.215, .172, .084))][tone]  # dry scrub

    def canopy(q, a):
        """Plan position and top of the foliage: low to windward, piled up in billows to leeward."""
        x, y = q * np.cos(a), q * np.sin(a)
        edge = 1 + 0.26 * noise(np.cos(a) * 1.7, np.sin(a) * 1.7, seed * 3.1, 3)
        ramp = (1 + wind * (x - 0.15 * x ** 2)) / (1 + 0.45 * wind)
        bill = noise(x * w / 1.9, y * w / 1.9, seed * 1.7, 2)
        puff = 1 - 2.2 * np.abs(noise(x * w / 1.15, y * w / 1.15, seed * 2.3, 2))
        z = height * np.clip(1 - q ** 3.0, 0, 1) ** 0.55 * ramp * np.clip(0.94 + 0.38 * bill + 0.16 * puff, 0.6, 1.25)
        return x * w * edge, y * w * edge, np.maximum(z, 0.0)

    m = int(390 * w * w * fill)
    q, a = np.sqrt(rng.uniform(0, 1, m)), rng.uniform(0, 2 * np.pi, m)
    x, y, z = canopy(q, a)
    sink = np.minimum(rng.exponential(0.10, m), 0.5)
    c = np.stack([x, y, z * (1 - sink)], 1)
    e = 0.02
    zx = (canopy(np.minimum(q + e, 1), a)[2] - canopy(np.maximum(q - e, 0), a)[2]) / (2 * e * w)
    nrm = unit(np.stack([-zx * np.cos(a), -zx * np.sin(a), np.full(m, 0.55)], 1))
    k = 17
    n = m * k
    # Each spray is a shoot growing out of the mass, leaves along it, so none floats free.
    shoot_ = unit(nrm + 0.55 * rng.standard_normal((m, 3)))
    ls = spray * rng.gamma(3.0, 0.7, m)
    along = rng.uniform(-0.5, 1, n)
    p = np.repeat(c, k, 0) + np.repeat(shoot_ * ls[:, None], k, 0) * along[:, None]
    p += rng.standard_normal((n, 3)) * (spray * (0.62 - 0.45 * along))[:, None]
    p[:, 2] = np.maximum(p[:, 2], 0.02)
    d = unit(np.repeat(nrm, k, 0) * 0.7 + rng.standard_normal((n, 3)))
    ln = leaf * rng.uniform(0.7, 1.35, n)
    big = 0.45 + 0.55 * noise(c[:, 0] / 0.9, c[:, 1] / 0.9, c[:, 2] / 0.9 + seed, 2) + rng.normal(0, 0.16, m) - 1.3 * sink
    tn = np.clip(np.repeat(big, k) + rng.normal(0, 0.15, n), 0, 1)
    blades(hp, p, p + d * ln[:, None], ln * 0.38, lerp(np.broadcast_to(dark, (n, 3)), np.array(light), tn), rng)

    g, h = np.meshgrid(np.linspace(0, 1, 15) ** 0.7, np.linspace(0, 2 * np.pi, 48))
    x, y, z = canopy(g, h)
    v = np.stack([x * .92, y * .92, np.maximum(z * .86 - .4 * spray, 0.12 * height)], -1)
    v += 0.06 * np.stack([noise(x * 5, y * 5, z * 5 + 9 * j, 2) for j in range(3)], -1)
    i = np.arange(g.size).reshape(g.shape)
    f = np.concatenate([np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:]], -1).reshape(-1, 3),
                        np.stack([i[:-1, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 3)])
    hp.add(v.reshape(-1, 3), f, np.array(dark) * 0.8, 0.0)

    t = c[rng.choice(m, min(m, int(120 + 10 * w * w)), False)] * [0.93, 0.93, 0.85]
    s0 = [np.array([rng.normal(0, 0.12 * w), rng.normal(0, 0.12 * w), 0.0]) for _ in range(stems)]
    for sidx, s1 in enumerate(s0):
        mine = np.argmin([np.hypot(t[:, 0] - o[0], t[:, 1] - o[1]) for o in s0], 0) == sidx
        if mine.sum() < 4:
            continue
        P, par = grow(rng, np.array([s1, s1 + [0.02, 0, 0.12 * height]]), t[mine], max(0.09, 0.05 * height), 0.12 * height, 0.45, 0.1, 120)
        limbs(hp, P, par, 0.020 * height + 0.012 * w, 0.006, 2.2, (.135, .118, .098), rng, 4)
    return hp.join()


def reed_clump(seed, n=95, size=1.0, tall=2.6, green=0.5, plume=0.6):
    """Phragmites: canes with arching leaves on the lee side and a drooping plume."""
    rng = np.random.default_rng(seed)
    hp = Heap()
    straw, leaf, dead = np.array([.30, .235, .125]), np.array([.105, .135, .048]), np.array([.21, .16, .085])
    for _ in range(n):
        g = np.clip(rng.normal(green, 0.22), 0, 1)
        h = tall * np.clip(rng.normal(0.88, 0.13), 0.45, 1.15)
        b = np.array([rng.normal(0, .5) * size, rng.normal(0, .5) * size, -0.35])
        bend = np.array([rng.normal(0.20, 0.14), rng.normal(0, 0.12), 0]) * h
        k = np.linspace(0, 1, 7)[:, None]
        c = b + [0, 0, h + 0.35] * k + bend * k ** 2.4
        cc = lerp(straw[None], leaf[None] * 1.1, np.array([g * 0.7]))[0] * rng.uniform(0.75, 1.2)
        side = unit(np.array([rng.normal(), rng.normal(), 0])) * 0.0075
        up = np.array([-side[1], side[0], 0])
        for sd in (side, up):
            v = np.concatenate([c - sd * (1.1 - 0.6 * k), c + sd * (1.1 - 0.6 * k)])
            i = np.arange(6)
            hp.add(v, np.concatenate([np.stack([i, i + 1, i + 8], 1), np.stack([i, i + 8, i + 7], 1)]), cc * (0.35 + 0.65 * np.concatenate([k, k])), 0.4)
        m = rng.integers(6, 10)
        z = rng.uniform(0.22, 0.95, m)
        root = np.stack([np.interp(z, k[:, 0], c[:, j]) for j in range(3)], 1)
        az = rng.normal(0.0, 0.9, m) + np.where(rng.uniform(0, 1, m) < 0.22, np.pi, 0)
        out = np.stack([np.cos(az), np.sin(az), np.zeros(m)], 1)
        ln = rng.uniform(0.28, 0.55, m) * (1.15 - 0.5 * np.abs(z - 0.6))
        wd = np.stack([-np.sin(az), np.cos(az), np.full(m, 0.25)], 1) * 0.013
        q1 = root + out * (ln * 0.45)[:, None] + [0, 0, 1] * (ln * 0.34)[:, None]
        q2 = root + out * ln[:, None] + [0, 0, 1] * (ln * rng.uniform(-0.25, 0.30, m))[:, None]
        v = np.stack([root - wd * .4, root + wd * .4, q1 - wd, q1 + wd, q2], 1).reshape(-1, 3)
        i = np.arange(m)[:, None] * 5
        f = np.concatenate([i + [0, 1, 3], i + [0, 3, 2], i + [2, 3, 4]])
        lc = np.where((rng.uniform(0, 1, m) < g * (0.35 + 0.8 * z))[:, None], leaf, dead) * rng.uniform(0.75, 1.3, (m, 1))
        hp.add(v, f, np.repeat(lc, 5, 0) * np.repeat(0.4 + 0.6 * z, 5)[:, None], 1.0)
        if rng.uniform() < plume:
            m = 26
            u = rng.uniform(0, 1, m)
            t = unit(c[-1] - c[-2])
            ln = rng.uniform(0.20, 0.34)
            r = c[-1] + t * (u * ln)[:, None] + np.array([1, 0, -0.25]) * (u ** 1.6 * ln * 0.45)[:, None]
            e = r + (unit(rng.standard_normal((m, 3)) + [1.1, 0, -0.2]) * (0.085 * (1.05 - u) + 0.02)[:, None])
            blades(hp, r, e, np.full(m, 0.010), np.broadcast_to(np.array([.27, .205, .145]) * rng.uniform(0.7, 1.35), (m, 3)), rng)
    return hp.join()


# ── The far bank ─────────────────────────────────────────────────────────────
def shore(az):
    """Distance of the waterline on a bearing in degrees. Nearly constant, so it reads as a level lake."""
    az = np.asarray(az, float)
    return 81 + 4.5 * noise(az / 13, 0 * az, 7.7, 2) + 1.6 * noise(az / 2.6, 0 * az, 8.8, 2)


GAP = (10.5, 3.2)                # bearing and half width of the opening in the trees
PINES = [  # bearing, distance, height, crown radius, lean to leeward
    (-27.6, 113, 13.2, 6.0, .10), (-24.2, 122, 14.6, 6.6, .06), (-20.6, 108, 9.6, 4.5, .20),
    (24.6, 121, 12.4, 5.6, .13), (28.4, 110, 14.8, 6.9, .08), (31.0, 126, 11.2, 5.0, .15),
    (-43.5, 128, 13.5, 6.1, .10), (-57.0, 111, 14.4, 6.5, .12), (-60.8, 124, 11.0, 4.8, .18),
    (47.0, 117, 10.4, 4.9, .19), (63.5, 124, 15.0, 6.8, .07), (67.0, 112, 12.0, 5.3, .12),
    (-83.0, 118, 13.8, 6.2, .09), (89.0, 115, 13.0, 6.0, .10), (-101.0, 122, 12.0, 5.6, .14), (104.0, 125, 14.0, 6.2, .1)]


def near(tag='near', a0=-AZ, a1=AZ, r0=100, r1=480, scale=1.0, spp=32):
    a0, a1, scale = float(a0), float(a1), float(scale)
    e0, e1 = (EL0 + int(r) / H * (EL1 - EL0) for r in (r0, r1))
    bpy, sc = scene()
    rng = np.random.default_rng(11)
    objs, protos = [], {}

    def mesh(name, d):
        v, f, c, l = d
        o = add_mesh(bpy, name, v, f, dict(alb=c, leaf=np.repeat(l[:, None], 3, 1)), False)
        objs.append(o)
        return o

    def put(o, az, r, z, scl=1.0, turn=0.0):
        a = np.radians(az)
        o.location = (r * np.sin(a), r * np.cos(a), z)
        o.scale = scl if isinstance(scl, tuple) else (scl,) * 3
        o.rotation_euler = (0, 0, turn)

    def again(name, k):
        o = bpy.data.objects.new(name, protos[name][k % len(protos[name])])
        sc.collection.objects.link(o)
        return o

    def bank(az, r):
        s = r - shore(az)
        return -0.75 + 0.75 * smooth(-1, 5, s) + 0.75 * smooth(4, 34, s)

    def inview(az, m=5):
        return a0 - m < az < a1 + m

    # Ground.
    az, r = np.meshgrid(np.linspace(-113, 113, 1100), np.geomspace(74, 170, 70))
    x, d = r * np.sin(np.radians(az)), r * np.cos(np.radians(az))
    n1, n2 = noise(x / 9, d / 9, 1, 4), noise(x / 1.2, d / 1.2, 2, 3)
    c = lerp(np.broadcast_to([.105, .108, .052], x.shape + (3,)), np.array([.22, .18, .10]), np.clip(.5 + n1 + .4 * n2, 0, 1))
    c = lerp(c, np.array([.035, .030, .022]), smooth(3, 0, r - shore(az)))
    i = np.arange(x.size).reshape(x.shape)
    f = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    mesh('bank', (np.stack([x, d, bank(az, r) + .05 * n2], -1).reshape(-1, 3), f, c.reshape(-1, 3), np.zeros(x.size)))

    for k, (a, r, h, w, lean) in enumerate(PINES):
        if inview(a, 8):
            put(mesh('pine', stone_pine(40 + k, h, w, (lean, 0.02 * (-1) ** k), bare=(.50, .44, .55, .47)[k % 4])), a, r, float(bank(a, r)))

    # Milkwoods stand in thickets with a few on their own.
    k, a = 0, -112.0
    while a < 112:
        thick = float(noise(a / 17, 3.3, 0, 2))
        a += rng.uniform(2.2, 4.2) if thick > -0.05 else rng.uniform(5, 11)
        k += 1
        h, w, r = rng.uniform(3.0, 5.6), rng.uniform(3.4, 6.8), rng.uniform(95, 126)
        wind, stems = rng.uniform(.2, .6), int(rng.integers(3, 6))
        if not inview(a, 6) or abs(a - GAP[0]) < GAP[1] + 2.5:
            continue
        put(mesh('milkwood', broadleaf(200 + k, h, w, wind, stems=stems)), a, r, float(bank(a, r)))

    protos['scrub'] = [mesh('scrubp', broadleaf(300 + k, 1.7, 1.55, .25, [1, 1, 2, 3, 1, 0, 2, 1][k % 8], .05, 2.6, 3, .085)).data for k in range(18)]
    protos['reed'] = [mesh('reedp', reed_clump(500 + k, green=.26 + .10 * (k % 7), tall=2.2 + .12 * (k % 4), plume=.35 + .1 * (k % 4))).data for k in range(28)]
    protos['sedge'] = [mesh('sedgep', reed_clump(600 + k, 130, .8, 1.0, .10 + .15 * (k % 5), .25)).data for k in range(8)]
    for o in [o for o in objs if o.name.split('.')[0] in ('scrubp', 'reedp', 'sedgep')]:
        bpy.data.objects.remove(o)
        objs.remove(o)

    # Every draw happens before the in-view test: slices of the strip must agree at their seams.
    any_ = lambda: int(rng.integers(0, 1 << 20))
    for k in range(700):
        a, r, u = rng.uniform(-112, 112), 88 + 36 * rng.uniform(0, 1) ** 1.3, rng.uniform(0, 1, 4)
        t = rng.normal(0, .6)
        g = max(0.0, 1 - abs(a - GAP[0]) / GAP[1])
        if inview(a) and u[0] > g * 1.6:
            q = (0.55 + 0.75 * u[1] ** 1.6 + 0.35 * float(noise(a / 6, r / 14, 4, 2))) * (1 - 0.45 * g)
            put(again('scrub', k), a, r, float(bank(a, r)) - .06, (q * (.9 + .6 * u[2]), q, q * (.8 + .35 * u[3])), t)
    for k in range(6200):
        a, t, j, n = rng.uniform(-112, 112), rng.uniform(0, 1), any_(), rng.normal(0, 1, 2)
        if not inview(a, 2):
            continue
        deep = 8.5 + 4 * float(noise(a / 7, 1.1, 0, 2))
        r = float(shore(a)) - 1.2 + deep * t
        # Stands of different age: whole bays of the bed are taller, shorter, or cut by a hippo path.
        q = 0.84 + 0.46 * float(noise(a / 2.7, r / 9, 6, 3)) + 0.26 * float(noise(a / 11, .4, 6, 2)) + .05 * n[0]
        q *= 1 - 0.60 * max(0.0, 1 - abs(a - GAP[0]) / (GAP[1] * 1.2)) ** 0.7 - 0.16 * (t < .12)
        put(again('reed', j), a, r, max(float(bank(a, r)), -.42), (q * 1.05, q, q), .45 * n[1])
    for k in range(46):  # stands that have walked out into the water
        a, back, m = rng.uniform(-110, 110), rng.uniform(2, 5.5), int(rng.integers(3, 11))
        for j in range(m):
            i, q, n = any_(), rng.uniform(.5, .85), rng.normal(0, 1, 3)
            if inview(a, 2):
                put(again('reed', i), a + .55 * n[0], float(shore(a)) - back + .5 * n[1], -.42, q, .45 * n[2])
    for k in range(5200):
        a, r, i, q, n = rng.uniform(-112, 112), rng.uniform(86, 150), any_(), rng.uniform(.35, .85), rng.normal(0, .5)
        if inview(a, 2):
            put(again('sedge', i), a, r, float(bank(a, r)) + .1, (q * 1.6, q * 1.6, q), n)

    # Materials: albedo with stand-to-stand drift, distance haze, and clay whose leaves let light through.
    def nodes(name):
        m = pass_material(bpy, name, 'alb')
        return m, m.node_tree, m.node_tree.nodes, m.node_tree.links
    alb, nt, N, K = nodes('near_alb')
    info, tex, ramp, mul = N.new('ShaderNodeObjectInfo'), N.new('ShaderNodeTexNoise'), N.new('ShaderNodeValToRGB'), N.new('ShaderNodeMix')
    geo = N.new('ShaderNodeNewGeometry')
    tex.inputs['Scale'].default_value, tex.inputs['Detail'].default_value = .16, 3
    K.new(geo.outputs['Position'], tex.inputs['Vector'])
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = .32, (.68, .80, .74, 1)
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = .68, (1.32, 1.18, 1.02, 1)
    K.new(tex.outputs[0], ramp.inputs[0])
    mul.data_type, mul.blend_type = 'RGBA', 'MULTIPLY'
    mul.inputs['Factor'].default_value = 1
    em = next(n for n in N if n.type == 'EMISSION')
    at = next(n for n in N if n.type == 'ATTRIBUTE')
    pair = [q for q in mul.inputs if q.type == 'RGBA']
    K.new(at.outputs['Vector'], pair[0])
    K.new(ramp.outputs[0], pair[1])
    K.new(next(q for q in mul.outputs if q.type == 'RGBA'), em.inputs['Color'])
    var = N.new('ShaderNodeMapRange')
    var.inputs['To Min'].default_value, var.inputs['To Max'].default_value = .82, 1.2
    # Seeded by place, not by object: the slices must agree on every plant they share.
    wn = N.new('ShaderNodeTexWhiteNoise')
    K.new(info.outputs['Location'], wn.inputs['Vector'])
    K.new(wn.outputs['Value'], var.inputs['Value'])
    K.new(var.outputs[0], em.inputs['Strength'])

    haze, nt, N, K = nodes('near_haze')
    cam, mr = N.new('ShaderNodeNewGeometry'), N.new('ShaderNodeMapRange')
    ln = N.new('ShaderNodeVectorMath')
    ln.operation = 'LENGTH'
    K.new(cam.outputs['Position'], ln.inputs[0])
    K.new(ln.outputs['Value'], mr.inputs['Value'])
    for q, val in (('From Min', 76), ('From Max', 145), ('To Min', .11), ('To Max', .30)):
        mr.inputs[q].default_value = val
    K.new(mr.outputs[0], next(n for n in N if n.type == 'EMISSION').inputs['Color'])

    clay = pass_material(bpy, 'near_clay', None)
    N, K = clay.node_tree.nodes, clay.node_tree.links
    df = next(n for n in N if n.type == 'BSDF_DIFFUSE')
    tr, mx, lf, half = N.new('ShaderNodeBsdfTranslucent'), N.new('ShaderNodeMixShader'), N.new('ShaderNodeAttribute'), N.new('ShaderNodeMath')
    tr.inputs['Color'].default_value = (.3, .3, .3, 1)
    lf.attribute_name = 'leaf'
    half.operation = 'MULTIPLY'
    half.inputs[1].default_value = .45
    K.new(lf.outputs['Fac'], half.inputs[0])
    K.new(half.outputs[0], mx.inputs[0])
    K.new(df.outputs[0], mx.inputs[1])
    K.new(tr.outputs[0], mx.inputs[2])
    K.new(mx.outputs[0], next(n for n in N if n.type == 'OUTPUT_MATERIAL').inputs[0])

    data = {o.data for o in objs} | {m for ps in protos.values() for m in ps}

    def wear(m):
        for q in data:
            q.materials.clear()
            q.materials.append(m)
    panorama(bpy, sc, a0, a1, e0, e1, scale)
    sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.transmission_bounces = 1, 1, 1
    p = lambda k: os.path.join(WORK, f'{tag}_{k}.exr')
    wear(alb)
    shoot(bpy, sc, p('alb'), int(spp), False)
    wear(haze)
    shoot(bpy, sc, p('haze'), int(spp) // 2, False)
    wear(clay)
    az, el = np.radians(SUN_NEAR)
    s = sun_lamp(bpy, sc, (np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)))
    shoot(bpy, sc, p('sun'), int(spp), True)
    bpy.data.objects.remove(s)
    sky_dome(sc)
    shoot(bpy, sc, p('sky'), int(spp), True)


SLICES = 4


def near_all(spp=24):
    """The strip in slices, each in its own process so memory stays small."""
    import subprocess
    step = 2 * AZ / SLICES
    for i in range(SLICES):
        a0 = -AZ + i * step
        subprocess.run([sys.executable, os.path.abspath(__file__), 'near', f'near{i}', str(a0), str(a0 + step), '100', '480', '1.0', str(spp)], check=True)


# ── Relight, for judging ─────────────────────────────────────────────────────
MOODS = {  # sun colour, sky fill, haze colour, how much haze, sky zenith, sky at the horizon, exposure
    'gold': ((5.2, 3.15, 1.55), (.34, .48, .72), (.86, .74, .62), .82, (.22, .40, .70), (1.30, 1.06, .78), .95),
    'rain': ((.0, .0, .0), (.72, .77, .82), (.56, .61, .65), 1.15, (.50, .55, .60), (.68, .73, .765), .95),
    'night': ((.16, .20, .30), (.040, .056, .092), (.026, .038, .062), .85, (.008, .013, .028), (.036, .05, .075), 1.7),
}


def read_exr(path):
    import bpy
    im = bpy.data.images.load(path, check_existing=False)
    im.colorspace_settings.name = 'Non-Color'
    w, h = im.size
    a = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    return a.reshape(h, w, 4)[::-1]


def relight(layers, mood, el0=EL0, el1=EL1):
    """layers: back to front, (albedo rgb, alpha, sun, sky, haze) in linear light."""
    sun, sky, hz, amt, zen, hor, ev = (np.array(q) if isinstance(q, tuple) else q for q in MOODS[mood])
    h, w = layers[0][1].shape
    el = np.linspace(el1, el0, h)[:, None, None]
    out = np.broadcast_to(hor + (zen - hor) * smooth(-1, 24, el), (h, w, 3)).copy()
    for alb, a, R, G, B in layers:
        c = alb * (R[..., None] * sun + G[..., None] * sky)
        b = np.clip(B * amt, 0, 1)[..., None]
        c = c * (1 - b) + hz * b
        out = out * (1 - a[..., None]) + c * a[..., None]
    out *= ev
    out = out * (1 + out / 6.0) / (1 + out)
    out = out * 1.12
    out = np.clip(out, 0, 1) ** (1 / 2.2)
    return out * .55 + .45 * out * out * (3 - 2 * out)


def look(tag='far', mood='gold', e0=EL0, e1=EL1, *_):
    """Relight one set of raw passes."""
    from PIL import Image
    p = lambda k: read_exr(os.path.join(WORK, f'{tag}_{k}.exr'))
    A, S, K, B = p('alb'), p('sun'), p('sky'), p('haze')
    a = np.clip(A[..., 3], 0, 1)
    u = np.maximum(a, 1e-4)
    im = relight([(A[..., :3] / u[..., None], a, S[..., 0] / u / .3, K[..., 0] / u / .3, B[..., 0] / u)], mood, float(e0), float(e1))
    Image.fromarray((im * 255).astype(np.uint8)).save(os.path.join(WORK, f'{tag}_{mood}.png'))


# ── Pack ─────────────────────────────────────────────────────────────────────
def spread(c, a, lo=0.0, hi=0.25):
    """Fill uncovered pixels from the nearest covered ones, so filtering never pulls in a
    dark fringe. Coverage between lo and hi fades from the neighbours' value to the pixel's own."""
    import scipy.ndimage as nd
    levels = [(c * a[..., None], a)]
    while min(levels[-1][1].shape) > 2:
        p, w = levels[-1]
        h, n = p.shape[0] // 2 * 2, p.shape[1] // 2 * 2
        q = lambda z: z[:h, :n].reshape(h // 2, 2, n // 2, 2, *z.shape[2:]).mean((1, 3))
        levels.append((q(p), q(w)))
    p, w = levels[-1]
    out = p / np.maximum(w, 1e-6)[..., None]
    for p, w in levels[-2::-1]:
        up = np.repeat(np.repeat(out, 2, 0), 2, 1)
        up = np.pad(up, ((0, max(0, p.shape[0] - up.shape[0])), (0, max(0, p.shape[1] - up.shape[1])), (0, 0)), 'edge')[:p.shape[0], :p.shape[1]]
        up = nd.uniform_filter(up, (3, 3, 1), mode='nearest')
        k = np.clip((w - lo) / (hi - lo), 0, 1)[..., None]
        out = np.where(w[..., None] > 1e-6, p / np.maximum(w, 1e-6)[..., None], 0) * k + up * (1 - k)
    return out


def gather(tags, r0, r1):
    """Raw passes on the full canvas: albedo, alpha, (sun, sky, haze)."""
    A, S, K, B = (np.concatenate([read_exr(os.path.join(WORK, f'{t}_{k}.exr')) for t in tags], 1) for k in ('alb', 'sun', 'sky', 'haze'))
    a = np.clip(A[..., 3], 0, 1)
    a = np.where(a > 0.996, 1, np.where(a < 0.008, 0, a))
    u = np.maximum(a, 1e-4)[..., None]
    ok = a * (S[..., 3] > 0.004) * (K[..., 3] > 0.004)
    lit = np.stack([S[..., 0] / np.maximum(S[..., 3], 1e-3) / .3, K[..., 0] / np.maximum(K[..., 3], 1e-3) / .3, B[..., 0] / u[..., 0]], -1)
    alb, lit = spread(A[..., :3] / u, a), spread(np.clip(lit, 0, 1.2), ok, 0.3, 0.8)
    top, bot = H - r1, r0
    pad = lambda z, m: np.pad(z, ((top, bot),) + ((0, 0),) * (z.ndim - 1), m)
    return pad(alb, 'edge'), pad(a, 'constant'), pad(lit, 'edge')


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= .0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - .055)


def pack(qfa=90, qna=85, qnl=92):
    """The far light map is lossless. Lossy WebP halves the chroma, which here means that every hard
    shadow line on the cliffs would be printed into the haze channel as well."""
    from PIL import Image
    from scipy.ndimage import distance_transform_edt
    os.makedirs(OUT, exist_ok=True)
    total = 0
    u8 = lambda z: (np.clip(z, 0, 1) * 255 + .5).astype(np.uint8)
    for name, tags, r0, r1, qa in (('far', ['far'], 0, 600, qfa), ('near', [f'near{i}' for i in range(SLICES)], 100, 480, qna)):
        alb, a, lit = gather(tags, r0, r1)
        p, q = (os.path.join(OUT, f'{name}-{k}.webp') for k in ('albedo', 'light'))
        Image.fromarray(np.dstack([u8(srgb(alb)), u8(a)])).save(
            p, quality=int(qa), alpha_quality=95, method=6, use_sharp_yuv=True, exact=True)
        if name == 'far':
            lit[..., :2] = np.round(np.clip(lit[..., :2], 0, 1) * 127) / 127
            lit[distance_transform_edt(a < .004) > 24] = (.5, 1, .5)
            Image.fromarray(u8(lit)).save(q, lossless=True, quality=100, method=6)
        else:
            Image.fromarray(u8(lit)).save(q, quality=int(qnl), method=6, use_sharp_yuv=True)
        for f in (p, q):
            total += os.path.getsize(f)
            print(os.path.basename(f), (W, H), os.path.getsize(f), 'bytes')
    print('total', total, 'bytes')


def unpack(name):
    from PIL import Image
    im = np.asarray(Image.open(os.path.join(OUT, f'{name}-albedo.webp')).convert('RGBA'), np.float32) / 255
    l = np.asarray(Image.open(os.path.join(OUT, f'{name}-light.webp')).convert('RGB'), np.float32) / 255
    c = im[..., :3]
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4), im[..., 3], l[..., 0], l[..., 1], l[..., 2]


def preview(which='far,near'):
    """Read back the shipped files, relight them, and look through the site's lens over a mirror of water."""
    from PIL import Image
    from scipy.ndimage import map_coordinates
    layers = [unpack(n) for n in which.split(',')]
    for mood in MOODS:
        im = relight(layers, mood).astype(np.float32)
        Image.fromarray((im * 255).astype(np.uint8)).save(os.path.join(WORK, f'strip_{mood}.png'))
        w, h = 1600, 900
        f = h / 2 / np.tan(np.radians(15))
        for tag, yaw in (('rest', -4.0), ('left', -40.0), ('right', 38.0)):
            px, py = np.meshgrid(np.arange(w) - w / 2 + .5, h * .5 - np.arange(h) - .5)
            el = np.degrees(np.arctan2(py, np.hypot(px, f))) + 0.8
            az = np.degrees(np.arctan2(px, f)) + yaw
            wl = -1.10
            mirror = np.where(el < wl, 2 * wl - el, el)
            row, col = (EL1 - mirror) / (EL1 - EL0) * H - .5, (az + AZ) / (2 * AZ) * W - .5
            v = np.stack([map_coordinates(im[..., k], [np.clip(row, 0, H - 1), col], order=1, mode='nearest') for k in range(3)], -1)
            v = np.where((el < wl)[..., None], v * .82, v)
            Image.fromarray((v * 255).astype(np.uint8)).save(os.path.join(WORK, f'view_{mood}_{tag}.png'))


if __name__ == '__main__':
    globals()[sys.argv[1]](*sys.argv[2:])
