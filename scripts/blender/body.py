"""The invisible wearer: one signed distance field, in metres, y up, facing +z.

Used three times: as the collider the garments are draped on in Blender, as the
source of the capsule set the browser simulation collides with, and (never) as
anything visible.
"""
import numpy as np
from scipy.interpolate import CubicSpline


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
    # smooth in height: a kink here prints a hard line across the back of a coat
    yc = np.clip(y, ys[0], ys[-1])
    a, b, c = (CubicSpline(ys, q, bc_type='natural')(yc) for q in (half_w, half_d, zc))
    x, z = np.abs(p[..., 0]) / a, np.abs(p[..., 2] - c) / b
    r = (x ** power + z ** power) ** (1 / power)
    d = (r - 1) * np.minimum(a, b)
    if cap:
        d = np.maximum(d, np.maximum(ys[0] - y, y - ys[-1]))
    return d


# Relaxed A-stance: arms about 14 degrees off the torso, elbows a little bent.
SHOULDER = np.array([0.170, 1.432, -0.012])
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


ARM_R = ([0, 0.5, 0.62, 1], [0.055, 0.043, 0.043, 0.029])


def arm_capsules(raise_deg=0.0, n=7):
    """One arm as (n, 8) rows of ax ay az bx by bz ra rb, plus a loose hand that
    keeps the cuff open. `raise_deg` lifts it sideways about the shoulder."""
    a = arm_path(n)
    r = np.interp(np.linspace(0, 1, n), *ARM_R)
    d = (a[-1] - a[-2]) / np.linalg.norm(a[-1] - a[-2])
    a = np.r_[a, [a[-1] + d * 0.05, a[-1] + d * 0.16]]
    r = np.r_[r, 0.029, 0.029]
    t = np.radians(raise_deg)
    q = a - SHOULDER
    a = SHOULDER + np.stack([q[:, 0] * np.cos(t) - q[:, 1] * np.sin(t), q[:, 0] * np.sin(t) + q[:, 1] * np.cos(t), q[:, 2]], 1)
    return np.c_[a[:-1], a[1:], r[:-1], r[1:]]


def core_sdf(p):
    """Everything but the arms, which move while a garment is being fitted."""
    d = loft(p, TORSO_Y, TORSO_W, TORSO_D, TORSO_Z)
    d = smin(d, capsule(p, [0, 1.49, -0.018], [0, 1.62, 0.004], 0.058, 0.055), 0.03)
    for m in (lambda v: v, mirror):
        d = smin(d, capsule(p, m(np.array([0.055, 1.480, -0.016])), m(SHOULDER), 0.050, 0.055), 0.04)
        d = smin(d, capsule(p, m(HIP), m(KNEE), 0.088, 0.058), 0.03)
        d = smin(d, capsule(p, m(KNEE), m(ANKLE), 0.056, 0.040), 0.02)
    return d


def padded_sdf(p, trunk=(0.174, 0.120)):
    """The same torso dressed the way a stylist fills a coat: a pad on each
    shoulder and wadding round the waist (`trunk`, half width and half depth). A
    coat cut square hangs from a shelf; on a bare sloping shoulder it slides off
    and the neck gapes."""
    d = core_sdf(p)
    w, z = trunk
    d = smin(d, loft(p, [0.78, 0.95, 1.15, 1.33], [w, w, w, w * 0.97], [z, z, z, z * 0.95], [-0.008, -0.004, 0.0, -0.004]), 0.03)
    q = p.copy()
    q[..., 2] = (p[..., 2] + 0.016) * 0.80 - 0.016
    for s in (1.0, -1.0):
        d = smin(d, capsule(q, [s * 0.050, 1.4770, -0.016], [s * 0.190, 1.4640, -0.016], 0.043, 0.040), 0.028)
    return d


def body_sdf(p):
    d = core_sdf(p)
    for m in (lambda v: v, mirror):
        for i, c in enumerate(arm_capsules()[:6]):
            d = smin(d, capsule(p, m(c[:3]), m(c[3:6]), c[6], c[7]), 0.03 if i == 0 else 0.008)
    return d


def capsules():
    """The same body as a short capsule list for the browser's collider."""
    out = [
        # pelvis, waist, ribs, chest: each a horizontal capsule, so the torso
        # keeps its flat front instead of becoming a barrel
        ([-0.070, 0.930, -0.012], [0.070, 0.930, -0.012], 0.106),
        ([-0.050, 1.060, 0.005], [0.050, 1.060, 0.005], 0.100),
        ([-0.052, 1.190, 0.005], [0.052, 1.190, 0.005], 0.103),
        ([-0.066, 1.320, -0.002], [0.066, 1.320, -0.002], 0.110),
        ([-0.095, 1.440, -0.014], [0.095, 1.440, -0.014], 0.078),
        ([0, 1.49, -0.018], [0, 1.60, 0.0], 0.057),
    ]
    for m in (lambda v: v, mirror):
        out += [
            (m(SHOULDER), m(ELBOW), 0.052),
            (m(ELBOW), m(WRIST), 0.037),
            (m(HIP), m(KNEE), 0.073),
            (m(KNEE), m(ANKLE), 0.049),
        ]
    return [(list(map(float, a)), list(map(float, b)), float(r)) for a, b, r in out]
