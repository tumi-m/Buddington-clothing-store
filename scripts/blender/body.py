"""The invisible wearer: one signed distance field, in metres, y up, facing +z.

Used three times: as the collider the garments are draped on in Blender, as the
source of the capsule set the browser simulation collides with, and (never) as
anything visible.
"""
import numpy as np


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)


def capsule(p, a, b, ra, rb=None):
    """Tapered capsule from a to b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    rb = ra if rb is None else rb
    ab = b - a
    t = np.clip(((p - a) @ ab) / (ab @ ab), 0, 1)
    d = np.linalg.norm(p - (a + t[..., None] * ab), axis=-1)
    return d - (ra + (rb - ra) * t)


def loft(p, ys, half_w, half_d, zc, power=2.35, cap=True):
    """Superelliptic column: half width, half depth and centre depth by height."""
    y = p[..., 1]
    a = np.interp(y, ys, half_w)
    b = np.interp(y, ys, half_d)
    c = np.interp(y, ys, zc)
    x, z = np.abs(p[..., 0]) / a, np.abs(p[..., 2] - c) / b
    r = (x ** power + z ** power) ** (1 / power)
    d = (r - 1) * np.minimum(a, b)
    if cap:
        d = np.maximum(d, np.maximum(ys[0] - y, y - ys[-1]))
    return d


# Relaxed A-stance: arms about 14 degrees off the torso, elbows a little bent.
SHOULDER = np.array([0.180, 1.442, -0.012])
ELBOW = np.array([0.258, 1.172, -0.026])
WRIST = np.array([0.296, 0.915, 0.030])
HIP = np.array([0.092, 0.935, 0.0])
KNEE = np.array([0.108, 0.510, 0.012])
ANKLE = np.array([0.120, 0.095, -0.025])


def arm_path(n=7):
    """Shoulder to wrist as one soft curve: a sharp elbow prints a corner into
    every sleeve hung on it."""
    c = 2 * ELBOW - (SHOULDER + WRIST) / 2
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 2 * SHOULDER + 2 * t * (1 - t) * c + t * t * WRIST


def mirror(v):
    return v * np.array([-1.0, 1, 1])


TORSO_Y = [0.84, 0.93, 1.03, 1.12, 1.24, 1.34, 1.42, 1.485, 1.52]
TORSO_W = [0.150, 0.172, 0.156, 0.146, 0.158, 0.170, 0.162, 0.115, 0.060]
TORSO_D = [0.095, 0.116, 0.104, 0.098, 0.108, 0.116, 0.104, 0.080, 0.058]
TORSO_Z = [-0.010, -0.012, 0.004, 0.006, 0.004, -0.002, -0.012, -0.018, -0.016]


def body_sdf(p):
    d = loft(p, TORSO_Y, TORSO_W, TORSO_D, TORSO_Z)
    d = smin(d, capsule(p, [0, 1.49, -0.018], [0, 1.62, 0.004], 0.058, 0.055), 0.03)
    for m in (lambda v: v, mirror):
        d = smin(d, capsule(p, m(np.array([0.055, 1.480, -0.016])), m(SHOULDER), 0.052, 0.058), 0.04)
        a = arm_path()
        r = np.interp(np.linspace(0, 1, len(a)), [0, 0.5, 0.62, 1], [0.058, 0.043, 0.043, 0.029])
        for i in range(len(a) - 1):
            d = smin(d, capsule(p, m(a[i]), m(a[i + 1]), r[i], r[i + 1]), 0.03 if i == 0 else 0.008)
        d = smin(d, capsule(p, m(HIP), m(KNEE), 0.088, 0.058), 0.03)
        d = smin(d, capsule(p, m(KNEE), m(ANKLE), 0.056, 0.040), 0.02)
    return d


def capsules():
    """The same body as a short capsule list for the browser's collider."""
    out = []
    for y0, y1 in zip(TORSO_Y[:-1], TORSO_Y[1:]):
        pass
    core = [
        # pelvis, waist, ribs, chest: each a horizontal capsule, so the torso
        # keeps its flat front instead of becoming a barrel
        ([-0.070, 0.930, -0.012], [0.070, 0.930, -0.012], 0.106),
        ([-0.050, 1.060, 0.005], [0.050, 1.060, 0.005], 0.100),
        ([-0.052, 1.190, 0.005], [0.052, 1.190, 0.005], 0.103),
        ([-0.066, 1.320, -0.002], [0.066, 1.320, -0.002], 0.110),
        ([-0.095, 1.440, -0.014], [0.095, 1.440, -0.014], 0.078),
        ([0, 1.49, -0.018], [0, 1.60, 0.0], 0.057),
    ]
    out += core
    for m in (lambda v: v, mirror):
        out += [
            (m(SHOULDER), m(ELBOW), 0.052),
            (m(ELBOW), m(WRIST), 0.037),
            (m(HIP), m(KNEE), 0.073),
            (m(KNEE), m(ANKLE), 0.049),
        ]
    return [(list(map(float, a)), list(map(float, b)), float(r)) for a, b, r in out]
