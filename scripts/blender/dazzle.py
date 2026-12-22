"""The Ghost print: dazzle, drawn as facets. Each facet carries stripes at its
own angle and pitch, and the facets deliberately ignore the garment's outline.
python dazzle.py out.webp"""
import sys
import numpy as np
from PIL import Image

S, SS = 1024, 3
rng = np.random.default_rng(41)
n = S * SS
y, x = np.mgrid[0:n, 0:n] / n
pts = rng.uniform(0, 1, (26, 2))
ang = rng.uniform(0, np.pi, 26)
best = np.full((n, n), 9.0)
cell = np.zeros((n, n), int)
for i, (px, py) in enumerate(pts):
    dx, dy = (x - px + .5) % 1 - .5, (y - py + .5) % 1 - .5
    c, s = np.cos(ang[i]), np.sin(ang[i])
    u, v = c * dx + s * dy, -s * dx + c * dy
    d = np.maximum(np.abs(u) * .62 + np.abs(v) * .38, np.abs(v) * 1.35) + rng.uniform(-.03, .03)
    m = d < best
    best[m], cell[m] = d[m], i
out = np.zeros((n, n))
for i, (px, py) in enumerate(pts):
    m = cell == i
    dx, dy = (x[m] - px + .5) % 1 - .5, (y[m] - py + .5) % 1 - .5
    a = rng.uniform(0, np.pi)
    t = np.cos(a) * dx + np.sin(a) * dy
    pitch = rng.choice([.020, .030, .044, .064])
    duty = rng.uniform(.38, .62)
    # stripes widen across a facet, which is what bends the surface
    t = t + rng.uniform(-1.2, 1.2) * t * t
    q = np.where((t / pitch + rng.uniform()) % 1 < duty, 1.0, 0.0)
    if rng.random() < .16:
        rng.choice([0.0, 1.0])  # was a flat facet; a bald patch gives the outline away
    out[m] = q
img = out.reshape(S, SS, S, SS).mean((1, 3))
lo, hi = np.array([.055, .058, .066]), np.array([.90, .895, .875])
rgb = lo + (hi - lo) * img[..., None]
Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8)).save(sys.argv[1], quality=82)
