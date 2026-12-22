"""Studio stills of the digital samples, path traced.

    python stills.py <sample id> <draped.npz> <out dir> [views] [samples] [scale%]

Views: front back side detail. Every full view shares one scale (pixels per
metre), so a coat is longer than a blazer on the page as well. Colours are the
same numbers as src/world/samples.ts; keep the two in step.
"""
import os
import sys

import bpy
import mathutils
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PUB = os.path.join(HERE, '..', '..', 'public')
TILE, N = 0.2, 2048
W, H, PXM = 1200, 1500, 1500 / 1.33

SAMPLES = {
    'obsidian-coat': dict(weave='melton', outer='#292a30', lining='#6a6058', metal='#0f0f10', rough=.92, sheen=.30, spec=.10, matte=.8, felled=True, fuzz=(230000, .0021, .000017)),
    'void-jacket': dict(weave='shell', outer='#33363b', lining='#777a7c', trim='#2a2c30', rib='#222428', tape='#5a5f66', metal='#15161a', rough=.46, sheen=.03),
    'dusk-trousers': dict(weave='twill', outer='#43443a', lining='#8d8880', metal='#121215', rough=.84, sheen=.12),
    'ashford-blazer': dict(weave='mohair', outer='#a29b8e', lining='#5f5a55', metal='#3a332c', rough=.8, sheen=.22, felled=True, fuzz=(26000, .0034, .000014)),
    'monolith-knit': dict(weave='merino', outer='#34363a', lining='#2b2d30', rib='#303236', metal='#111111', rough=.95, sheen=.36, spec=.22, matte=.25, fuzz=(90000, .0026, .000014)),
    'verge-overshirt': dict(weave='waxed', outer='#5a666e', lining='#8b8a80', metal='#1d2226', rough=.56, sheen=.03),
    'ghost-01': dict(weave='shell', outer='#ffffff', lining='#2a2b2e', tape='#101114', metal='#0c0c0e', rough=.55, sheen=.03, dazzle=True),
    'ghost-02': dict(weave='fleece', outer='#ffffff', lining='#1d1e21', tape='#101114', metal='#0c0c0e', rough=.9, sheen=.15, dazzle=True),
    'ghost-03': dict(weave='twill', outer='#ffffff', lining='#232427', tape='#101114', metal='#0c0c0e', rough=.8, sheen=.08, dazzle=True),
}
# Where the macro looks: point on the cloth (x, y, metres) and width of view.
DETAIL = {  # x, y of a feature worth a close look, and how wide the frame is, in metres
    'obsidian-coat': (.015, .93, .19), 'void-jacket': (-.165, 1.36, .24), 'dusk-trousers': (-.10, .965, .22),
    'ashford-blazer': (.003, 1.141, .116), 'monolith-knit': (-.02, 1.44, .24), 'verge-overshirt': (-.13, 1.245, .22),
    'ghost-01': (.0, 1.28, .34), 'ghost-02': (-.03, 1.36, .34), 'ghost-03': (.0, .86, .34),
}

# Each macro stands a little to the right at f/5.6 unless it says otherwise: that
# side offset and the stop it takes. The blazer shows both of its fronts, and
# the far one turns away: from the side, wide open, its weave blurs along the
# rows and the denoiser wipes the rest. So: nearly square on, and stopped down.
STAND = {'ashford-blazer': (-.09, 32)}
# A worked buttonhole and a horn button, for the piece whose macro is about them:
# panel, centre of the button (pattern metres), its radius, and where the hole ends.
HOLE = {'ashford-blazer': ('front+1', .0, 1.084, .0105, .0225)}

# Dark cloth is metered for itself, as a photographer would, in stops.
LIFT = {'obsidian-coat': .6, 'void-jacket': .4, 'monolith-knit': .5, 'dusk-trousers': .3}


def lin(h):
    c = np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


# ── Cloth, one 20 cm tile at a time ─────────────────────────────────────────

def noise(period, seed):
    r = np.random.default_rng(seed).random((period, period))
    t = np.arange(N) / N * period
    i = t.astype(int); f = t - i; f = f * f * (3 - 2 * f)
    a = r[np.ix_(i % period, i % period)]; b = r[np.ix_(i % period, (i + 1) % period)]
    c = r[np.ix_((i + 1) % period, i % period)]; d = r[np.ix_((i + 1) % period, (i + 1) % period)]
    fx, fy = f[None, :], f[:, None]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def fibres(count, mm, width, seed, bias=None):
    """Loose fibre: thousands of short bent hairs laid on one another."""
    r = np.random.default_rng(seed)
    out = np.zeros((N, N), np.float32)
    steps = max(8, int(mm / 1000 / TILE * N / 1.1))
    p = r.random((count, 2)) * N
    a = r.random(count) * 2 * np.pi if bias is None else bias + r.normal(0, .5, count)
    k = r.normal(0, .035, count)
    top = r.random(count).astype(np.float32)
    for s in range(steps):
        a += k; k += r.normal(0, .006, count)
        p += np.stack([np.cos(a), np.sin(a)], 1) * 1.05
        fade = np.sin(np.pi * (s + .5) / steps) ** .5
        q = p.astype(int) % N
        np.maximum.at(out, (q[:, 1], q[:, 0]), top * fade)
    if width > 0:
        from scipy.ndimage import gaussian_filter
        out = gaussian_filter(out, width, mode='wrap')
    return out / max(out.max(), 1e-6)


def cloth(kind):
    """Height 0..1 and a yarn-tone multiplier for each weave."""
    v, u = np.mgrid[0:N, 0:N] / N
    T = 2 * np.pi
    a, b, c = noise(8, 1), noise(32, 2), noise(110, 3)
    if kind == 'melton':
        # Milled until the weave is gone: a felt of short hair brushed one way,
        # longer hairs lying over it, and the unevenness the fulling leaves.
        nap = fibres(170000, 3, .45, 5, bias=np.pi / 2)
        felt = fibres(120000, 2.4, .5, 15)
        stray = fibres(9000, 7, .4, 25)
        pale = fibres(2600, 5, .4, 35)
        mill = .6 * noise(14, 41) + .4 * noise(46, 42)
        h = .34 * nap + .26 * felt + .16 * stray + .10 * c + .30 * mill
        t = .62 + .42 * nap + .30 * felt + .22 * stray + .55 * pale + .18 * (mill - .5) + .08 * (a - .5)
        return h, t * 1.12 / t.mean()
    if kind == 'mohair':
        # Hopsack: twisted yarns laid in pairs, two over and two under. No yarn is
        # quite straight or quite as thick as the next, and long hair lies over it.
        x = u * 146 + .34 * (noise(26, 51) - .5) + .20 * (noise(100, 52) - .5)
        y = v * 128 + .34 * (noise(24, 53) - .5) + .20 * (noise(94, 54) - .5)
        i, j = np.floor(x * 2), np.floor(y * 2)
        s, r = x * 2 - i, y * 2 - j                               # across a warp yarn, across a weft yarn
        over = (np.floor(x) + np.floor(y)) % 2 == 0
        a_, l_ = np.where(over, s, r), np.where(over, y, x)       # across and along whichever lies on top
        round_ = np.sqrt(np.clip(1 - (2 * a_ - 1) ** 2, 0, 1))
        arch = np.sin(np.pi * (l_ - np.floor(l_))) ** .55
        twist = .5 + .5 * np.sin((l_ * 2.6 + a_ * 1.1) * T)
        yarn = np.where(over, np.random.default_rng(12).random(292)[i.astype(int) % 292], np.random.default_rng(13).random(256)[j.astype(int) % 256])
        f = fibres(24000, 9, .5, 6)
        h = round_ * (.40 + .24 * arch) * (.70 + .30 * twist) + .26 * f + .05 * c
        t = .68 + .17 * round_ * (.4 + .6 * arch) + .09 * twist * round_ + .24 * f + .12 * (yarn - .5) + np.where(over, .025, -.025)
        return h, t * .985 / t.mean()
    if kind in ('merino', 'fleece'):
        cols, rows = (30, 40) if kind == 'merino' else (96, 124)
        x = (u * cols) % 1 - .5
        y = (v * rows - np.abs(x) * 1.25) % 1
        leg = np.exp(-((np.abs(x) - .235) / .15) ** 2)
        loop = np.sin(np.pi * np.clip(y, 0, 1)) ** .7
        ply = .5 + .5 * np.sin((y * 2.2 + np.sign(x) * x * 5.5) * T)
        f = fibres(26000 if kind == 'merino' else 60000, 6, .6, 8)
        h = leg * loop * (.80 + .20 * ply) + .16 * f
        return h / h.max(), .62 + .42 * leg * loop + .22 * f + .10 * (b - .5)
    if kind == 'waxed':
        x, y = u * 150, v * 150
        over = (x.astype(int) + y.astype(int)) % 2
        plain = np.where(over == 0, np.abs(np.sin(x * np.pi)), np.abs(np.sin(y * np.pi))) ** .7
        crease = np.exp(-np.abs(noise(9, 21) - .5) * 26) + .6 * np.exp(-np.abs(noise(23, 22) - .5) * 22)
        h = .52 * plain + .10 * (1 - np.clip(crease, 0, 1)) + .26 * a + .08 * c
        return h, .90 + .12 * plain + .05 * np.clip(crease, 0, 1) + .20 * (a - .5) + .14 * (b - .5)
    if kind == 'shell':
        x, y = u * 220, v * 220
        over = (x.astype(int) + y.astype(int)) % 2
        plain = np.where(over == 0, np.abs(np.sin(x * np.pi)), np.abs(np.sin(y * np.pi)))
        rip = np.maximum(np.cos(u * 40 * T), np.cos(v * 40 * T)); rip = np.clip((rip - .90) * 10, 0, 1)
        h = .34 * plain + .15 * rip + .22 * a + .08 * b
        return h, .93 + .06 * plain + .07 * rip
    d = (u * 118 + v * 118) % 1                                   # twill
    rib = np.sin(np.pi * d) ** .8
    seg = .5 + .5 * np.sin((u * 118 * 2 - v * 118) * T)
    f = fibres(12000, 5, .6, 11)
    h = .62 * rib * (.75 + .25 * seg) + .16 * f + .14 * b
    return h, .82 + .20 * rib + .12 * f + .14 * (b - .5)


def image(name, arr, tmp):
    """Through a file, so every material shares one small copy of it."""
    path = os.path.abspath(os.path.join(tmp, f'.{os.getpid()}-{name}.png'))
    arr = np.clip(arr, 0, 1)[::-1]
    if arr.ndim == 2:
        Image.fromarray((arr * 65535).astype(np.uint16)).save(path)
    else:
        Image.fromarray((arr * 255 + .5).astype(np.uint8)).save(path)
    im = bpy.data.images.load(path)
    im.colorspace_settings.name = 'Non-Color'
    TEMP.append(path)
    return im


TEMP = []


# ── Scene ───────────────────────────────────────────────────────────────────

class Nodes:
    def __init__(self, tree):
        self.t = tree

    def __call__(self, kind, **inputs):
        n = self.t.nodes.new('ShaderNode' + kind)
        for k, v in inputs.items():
            if k.startswith('_'):
                setattr(n, k[1:], v)
        for k, v in inputs.items():
            if k.startswith('_'):
                continue
            s = n.inputs[int(k[1:])] if k[0] == 'i' and k[1:].isdigit() else n.inputs[k.replace('__', ' ')]
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, s)
            else:
                s.default_value = v
        return n

    def math(self, op, a, b=0.0, clamp=False):
        return self('Math', _operation=op, _use_clamp=clamp, i0=a, i1=b).outputs[0]

    def line(self, d, at, w):
        """1 within w of `at`, soft at the edges."""
        return self.math('SUBTRACT', 1.0, self('MapRange', i0=self.math('ABSOLUTE', self.math('SUBTRACT', d, at)), i1=w * .5, i2=w * 1.5, i3=0.0, i4=1.0).outputs[0])


def materials(s, me, tmp, height, tone):
    hi, to = image('height', height, tmp), image('tone', tone * .5, tmp)
    dz = None
    if s.get('dazzle'):
        dz = bpy.data.images.load(os.path.abspath(os.path.join(PUB, 'world', 'dazzle.webp')))
    lab = np.ones((164, 512, 3), np.float32) * lin('#efece4')
    from PIL import ImageDraw, ImageFont
    pic = Image.new('L', (512, 164), 0); g = ImageDraw.Draw(pic)
    font = next((f for f in ('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') if os.path.exists(f)), None)
    if font:
        g.text((256, 74), 'Buddington', 255, ImageFont.truetype(font, 62), anchor='mm')
        g.text((256, 126), 'A/W 41', 255, ImageFont.truetype(font, 26), anchor='mm')
    m = np.asarray(pic)[::-1, :, None] / 255
    lab = lab * (1 - m) + lin('#0b0d12') * m
    li = image('label', lab, tmp)

    keys = ['outer', 'trim', 'outer', 'rib', 'tape', 'lining', 'metal', 'label']
    for k, key in enumerate(keys):
        mat = bpy.data.materials.new(key + str(k)); mat.use_nodes = True
        n = Nodes(mat.node_tree); p = mat.node_tree.nodes['Principled BSDF']; L = mat.node_tree.links
        col = tuple(lin(s.get(key, s['outer'])) if key != 'label' else (1, 1, 1)) + (1,)
        uv = n('UVMap', _uv_map='uv').outputs[0]
        if key == 'metal':
            p.inputs['Base Color'].default_value = col; p.inputs['Roughness'].default_value = .3
            me.materials.append(mat); continue
        if key == 'label':
            L.new(n('TexImage', _image=li, Vector=uv).outputs[0], p.inputs['Base Color'])
            p.inputs['Roughness'].default_value = .8; me.materials.append(mat); continue
        sc = n('Mapping', Vector=uv, Scale=(1 / TILE,) * 3).outputs[0]
        ht = n('TexImage', _image=hi, Vector=sc).outputs[0]
        tn = n('TexImage', _image=to, Vector=sc).outputs[0]
        base = n('RGB').outputs[0]; base.default_value = col
        if dz is not None and key in ('outer', 'trim', 'rib'):
            base = n('TexImage', _image=dz, Vector=n('Mapping', Vector=uv, Scale=(.92,) * 3).outputs[0]).outputs[0]
        c = n('Mix', _data_type='RGBA', _blend_type='MULTIPLY', i0=.55 if dz is not None else 1.0, i6=base, i7=n('Mix', _data_type='RGBA', _blend_type='ADD', i0=1.0, i6=tn, i7=tn).outputs[2]).outputs[2]
        seam = n('Attribute', _attribute_name='seam').outputs[2]; hem = n('Attribute', _attribute_name='hem').outputs[2]
        shell = key == 'outer' and k == 0
        rise = ht
        if shell:
            valley = n.line(seam, 0.0, .0009)
            xyz = n('SeparateXYZ', Vector=uv)
            run = n.math('ADD', xyz.outputs[0], xyz.outputs[1])
            dash = n('MapRange', i0=n.math('SINE', n.math('MULTIPLY', run, 2 * np.pi / .0052)), i1=-.55, i2=-.35, i3=0.0, i4=1.0).outputs[0]
            thread = n.math('MULTIPLY', n.math('MAXIMUM', n.line(seam, .0062, .00036), n.line(hem, .0210, .00036)), dash)
            groove = n.math('MAXIMUM', n.line(seam, .0062, .0010), n.line(hem, .0210, .0010))
            if s.get('felled'):      # pressed open and sewn from inside: nothing shows but the seam
                thread, groove = 0.0, 0.0
            c = n('Mix', _data_type='RGBA', _blend_type='MULTIPLY', i0=n.math('MULTIPLY', valley, .75), i6=c, i7=((.45,) * 3 if s.get('felled') else (.12,) * 3) + (1,)).outputs[2]
            ridge = n('MapRange', i0=seam, i1=.0012, i2=.0080, i3=1.0, i4=0.0).outputs[0]
            puff = n.math('SUBTRACT', n.math('MULTIPLY', ridge, 1.6), n.math('MULTIPLY', valley, 3.0))
            puff = n.math('SUBTRACT', puff, n.math('MULTIPLY', groove, 1.3))
            puff = n.math('ADD', puff, n.math('MULTIPLY', thread, 2.0))
            rise = n.math('ADD', ht, puff)
            back = n('NewGeometry').outputs[6]
            c = n('Mix', _data_type='RGBA', i0=back, i6=c, i7=tuple(lin(s['lining'])) + (1,)).outputs[2]
            rise = n.math('MULTIPLY', rise, n.math('SUBTRACT', 1.0, n.math('MULTIPLY', back, .94)))
        if key == 'lining':
            rise = n.math('MULTIPLY', ht, .05)
        if s.get('felled') and key != 'lining':
            # contact shadow under a turned edge: what makes a lapel legible on pale cloth
            ao = n('AmbientOcclusion', _samples=6, Distance=.011).outputs[1]
            c = n('Mix', _data_type='RGBA', _blend_type='MULTIPLY', i0=1.0, i6=c, i7=n('MapRange', i0=ao, i1=.35, i2=.95, i3=.30, i4=1.0).outputs[0]).outputs[2]
        depth = dict(melton=.00050, mohair=.00032, merino=.0016, fleece=.00045, waxed=.00040, shell=.00030, twill=.00042)[s['weave']]
        L.new(n('Bump', Strength=1.0, Distance=depth, Height=rise).outputs[0], p.inputs['Normal'])
        L.new(c, p.inputs['Base Color'])
        p.inputs['Roughness'].default_value = .5 if key == 'lining' else s['rough']
        p.inputs['Sheen Weight'].default_value = 0 if key == 'lining' else s['sheen']
        p.inputs['Sheen Roughness'].default_value = .45
        p.inputs['Specular IOR Level'].default_value = .30 if key == 'lining' else s.get('spec', .30)
        p.inputs['Diffuse Roughness'].default_value = 0 if key == 'lining' else s.get('matte', 0)
        me.materials.append(mat)


def seamlines(d):
    """The sewn and the open edges of every piece as smooth curves, sampled finely,
    in texture space with the piece number as third coordinate."""
    from scipy.interpolate import CubicSpline
    n = int(d['shell_n'])
    f, w, part, uv = d['f'][:int(d['shell_f'])], d['weld'], d['part'], d['uv'][:n]
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    seen = {}
    for a, b in np.sort(w[e], 1).tolist():
        seen[(a, b)] = seen.get((a, b), 0) + 1
    have = set(map(tuple, e.tolist()))
    out = {'seam': [], 'hem': []}
    nxt = {a: b for a, b in e.tolist() if (b, a) not in have}
    free = {a: seen[tuple(sorted((w[a], w[b])))] == 1 for a, b in nxt.items()}
    todo = set(nxt)
    while todo:
        a = next(iter(todo)); loop = []
        while a in todo:
            todo.discard(a); loop.append(a); a = nxt[a]
        q, op = uv[loop], np.array([free[i] for i in loop])
        t = np.roll(q, -1, 0) - q; t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-12
        turn = (t * np.roll(t, 1, 0)).sum(1) < .82
        cut = np.flatnonzero(turn | (op != np.roll(op, 1)))
        if not len(cut):
            cut = np.array([0])
        for i, c in enumerate(cut):
            end = cut[(i + 1) % len(cut)]
            k = np.arange(c, end + 1 if end > c else end + len(loop) + 1) % len(loop)
            p = q[k]; s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
            u = np.linspace(0, s[-1], max(int(s[-1] / .0003), 2))
            c2 = CubicSpline(s, p)(u) if len(p) > 2 else p[0] + (p[-1] - p[0]) * (u / s[-1])[:, None]
            out['hem' if op[c] else 'seam'].append(np.c_[c2, np.full(len(c2), part[loop[c]] * 9.0)])
    names = list(d['names'])
    for name, at in zip(d['crease_name'] if 'crease_name' in d else [], d['crease_at'] if 'crease_at' in d else []):
        i = names.index(name); m = part == i; q = d['flat'][m][:, :2]; o = (uv[m] - q)[0]
        on = np.abs(q[:, 0] - at) < 1e-6
        y = np.arange(q[on, 1].min(), q[on, 1].max(), .0003)
        out['seam'].append(np.c_[np.full(len(y), at) + o[0], y + o[1], np.full(len(y), i * 9.0)])
    return {k: np.concatenate(v) for k, v in out.items() if v}


def edges_cut(d, uv, thick):
    """The rim that joins cloth to facing leaves the drape with one place in the
    pattern for both its sides, which close to is a smear of drawn-out yarn. Give
    it its real width across the turn. Each edge of it is four points in a row."""
    f, uv = d['f'], uv.copy()
    k = np.arange(int(d['shell_f']), len(f) - 1)
    a = f[k, 0]
    k = a[(f[k] == np.c_[a, a + 2, a + 1]).all(1) & (f[k + 1] == np.c_[a, a + 3, a + 2]).all(1) & (d['kind'][a] == 1)]
    e = uv[k + 1] - uv[k]; e = np.c_[e[:, 1], -e[:, 0]] / (np.linalg.norm(e, axis=1, keepdims=True) + 1e-9) * thick
    uv[k + 2] += e; uv[k + 3] += e
    return uv


def redrawn(ob, d):
    """The mesh as the camera sees it, its seams and rows of stitching measured
    afresh from the true curve of each edge. Carried over from the drape they run
    in chords, and rounding the mesh slides them about under the line."""
    from scipy.spatial import cKDTree
    ob.modifiers['s'].uv_smooth = 'PRESERVE_CORNERS'     # texture and shape round off together
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    uv = np.empty(len(me.loops) * 2, np.float32); me.uv_layers['uv'].data.foreach_get('uv', uv)
    pan = np.empty(len(me.polygons), np.int32); me.attributes['piece'].data.foreach_get('value', pan)
    size = np.empty(len(me.polygons), np.int32); me.polygons.foreach_get('loop_total', size)
    pan = np.repeat(pan, size); on = pan >= 0
    at = np.c_[uv.reshape(-1, 2), pan * 9.0][on]
    lines = seamlines(d)
    if d['hem'].min() > .5:       # hems felled by hand carry no stitching
        lines.pop('hem', None)
    for key, line in lines.items():
        v = np.ones(len(pan), np.float32); v[on] = np.minimum(cKDTree(line).query(at)[0], 1)
        me.attributes[key].data.foreach_set('value', v)
    # a macro and four full views share this, so the drape itself can go
    me.name = 'g'
    ob.modifiers.clear(); ob.data = me


def sewn_edges(d, weld):
    """Edges of the rounded mesh that lie on a seam: where two pieces join, and
    down the middle of a piece that is cut in two but draped as one."""
    n = int(d['shell_n'])
    f, w, part = d['f'][:int(d['shell_f'])], d['weld'], d['part']
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    p = part[e[:, 0]]
    k = np.sort(w[e], 1); key = k[:, 0].astype(np.int64) * (w.max() + 1) + k[:, 1]
    _, inv, count = np.unique(key, return_inverse=True, return_counts=True)
    lo = np.full(len(count), 1 << 30); hi = np.full(len(count), -1)
    np.minimum.at(lo, inv.ravel(), p); np.maximum.at(hi, inv.ravel(), p)
    sew = (lo != hi)[inv.ravel()] & (count[inv.ravel()] == 2)
    for name, at in zip(d['crease_name'] if 'crease_name' in d else [], d['crease_at'] if 'crease_at' in d else []):
        q = np.abs(d['flat'][e][:, :, 0] - at).max(1) < 1e-6
        sew |= q & (p == list(d['names']).index(name))
    return np.unique(np.sort(weld[e[sew]], 1), axis=0)


def fuzz(ob, s, at, wide, tilt=.42):
    """Loose hair standing on the cloth inside the frame of a macro. It is what
    separates wool from rubber: every turned edge gets a soft outline."""
    count, long_, thick = s['fuzz']
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg); m = ev.to_mesh()
    v = np.empty(len(m.vertices) * 3, np.float32); m.vertices.foreach_get('co', v); v = v.reshape(-1, 3)
    m.calc_loop_triangles()
    t = np.empty(len(m.loop_triangles) * 3, np.int32); m.loop_triangles.foreach_get('vertices', t); t = t.reshape(-1, 3)
    k = np.empty(len(m.loop_triangles), np.int32); m.loop_triangles.foreach_get('material_index', k)
    ev.to_mesh_clear()
    c = v[t].mean(1)
    keep = (np.abs(c[:, 0] - at[0]) < wide * .60) & (np.abs(c[:, 2] - at[2]) < wide * .74) & (np.abs(c[:, 1] - at[1]) < .16) & (k < 4)
    t = t[keep]; q = v[t]
    n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]); area = np.linalg.norm(n, axis=1)
    r = np.random.default_rng(77)
    i = r.choice(len(t), count, p=area / area.sum())
    a, b = r.random((2, count)); flip = a + b > 1; a[flip], b[flip] = 1 - a[flip], 1 - b[flip]
    p = q[i, 0] + (q[i, 1] - q[i, 0]) * a[:, None] + (q[i, 2] - q[i, 0]) * b[:, None]
    n = n[i] / area[i][:, None]
    if n[:, 1].mean() > 0:
        n = -n
    d = r.normal(0, 1, (count, 3)) + np.array([0, 0, -.5])
    d -= n * (d * n).sum(1, keepdims=True); d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
    bend = r.normal(0, .6, (count, 3))
    ln = (long_ * np.exp(r.normal(0, .45, count)))[:, None]
    lean = np.clip(r.normal(tilt, .22, count), .05, 1.0)[:, None]
    pts = np.stack([p + ln * u * (d * (1 - .25 * u) + n * lean * (1 - .55 * u) + bend * u * u * .35) for u in np.linspace(0, 1, 5)], 1)
    hc = bpy.data.hair_curves.new('fuzz'); hc.add_curves([5] * count)
    hc.attributes['position'].data.foreach_set('vector', pts.astype(np.float32).ravel())
    rad = hc.attributes.get('radius') or hc.attributes.new('radius', 'FLOAT', 'POINT')
    rad.data.foreach_set('value', (thick * np.tile([1, .95, .8, .6, .25], count)).astype(np.float32))
    mat = bpy.data.materials.new('fuzz'); mat.use_nodes = True
    b = mat.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = tuple(np.clip((lin(s['outer']) * .5 + lin(s['outer']).mean() * .5) * 1.45 + .004, 0, 1)) + (1,)
    b.inputs['Roughness'].default_value = .8; b.inputs['Specular IOR Level'].default_value = .2
    hc.materials.append(mat)
    o = bpy.data.objects.new('fuzz', hc); bpy.context.scene.collection.objects.link(o)
    return o


def on_cloth(ob, d, panel):
    """A function from pattern space to the finished cloth: place and normal."""
    from scipy.interpolate import LinearNDInterpolator
    me, i = ob.data, list(d['names']).index(panel)
    off = np.array([(i * .37) % 1, (i * .61) % 1])
    pan = np.empty(len(me.polygons), np.int32); me.attributes['piece'].data.foreach_get('value', pan)
    size = np.empty(len(me.polygons), np.int32); me.polygons.foreach_get('loop_total', size)
    uv = np.empty(len(me.loops) * 2, np.float32); me.uv_layers['uv'].data.foreach_get('uv', uv)
    v = np.empty(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', v)
    co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co)
    no = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('normal', no)
    uv = uv.reshape(-1, 2) - off

    def at(q):
        q = np.asarray(q, float)
        m = (np.repeat(pan, size) == i) & (np.abs(uv - q.mean(0)) < np.ptp(q, axis=0) / 2 + .012).all(1)
        k, first = np.unique(v[m], return_index=True)
        n = LinearNDInterpolator(uv[m][first], np.c_[co.reshape(-1, 3)[k], no.reshape(-1, 3)[k]])(q)
        return n[:, :3], n[:, 3:] / np.linalg.norm(n[:, 3:], axis=1, keepdims=True)
    return at


def threads(name, runs, radius, colour, rough=.5):
    """Sewing thread: every run a list of points, drawn as round strands."""
    from scipy.interpolate import CubicSpline
    runs = [CubicSpline(np.linspace(0, 1, len(q)), q)(np.linspace(0, 1, max(len(q) * 3, 9))) for q in runs]
    hc = bpy.data.hair_curves.new(name); hc.add_curves([len(q) for q in runs])
    p = np.concatenate(runs)
    hc.attributes['position'].data.foreach_set('vector', p.astype(np.float32).ravel())
    rad = hc.attributes.get('radius') or hc.attributes.new('radius', 'FLOAT', 'POINT')
    rad.data.foreach_set('value', np.full(len(p), radius, np.float32))
    mat = bpy.data.materials.new(name); mat.use_nodes = True
    b = mat.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = tuple(colour) + (1,)
    b.inputs['Roughness'].default_value = rough; b.inputs['Sheen Weight'].default_value = .2
    hc.materials.append(mat)
    o = bpy.data.objects.new(name, hc); bpy.context.scene.collection.objects.link(o)


def buttonhole(ob, d, s, panel, bx, by, r, end):
    """The buttonhole worked by hand and the horn button through it. The hole runs
    from under the button, away from the front edge, to a bar of its own thread."""
    at = on_cloth(ob, d, panel)
    rng = np.random.default_rng(4)
    silk = lin(s['outer']) * .50

    def lift(q, h):
        p, n = at(q); return p + n * np.asarray(h)[:, None]
    purl, half, runs = .00034, .00175, []
    for side in (1, -1):
        for x in np.arange(bx + .002, end, .00040):
            x += rng.normal(0, .00003); w = half + rng.normal(0, .00007)
            y = by + side * np.array([w + .0001, w, (w + purl) * .55, purl + .0001, purl * .4])
            runs.append(lift(np.c_[x + np.array([-.00005, 0, 0, .00004, .00018]), y], [-.0002, .00022, .00048, .00050, .00010]))
        # the knots of the stitches lie along the lip as one twisted cord
        a = np.arange(bx + .002, end, .00007)
        for turn in (0, np.pi):
            ph = a / .00042 * np.pi + turn
            runs.append(lift(np.c_[a, by + side * (purl + .00012 * np.cos(ph))], .00052 + .00012 * np.sin(ph)))
    for x in np.arange(end - .0001, end + .0012, .00030):          # the bar that stops the hole
        w = half + rng.normal(.0001, .00006)
        runs.append(lift(np.c_[x + rng.normal(0, .00003, 5), by + np.array([-w - .0001, -w, 0, w, w + .0001])], [-.0002, .0003, .00078, .0003, -.0002]))
    threads('silk', runs, .000185, silk)
    # the cut itself, dark between its two lips
    a = np.linspace(bx, end, 60)
    v = np.r_[lift(np.c_[a, np.full(60, by - purl)], np.full(60, .0001)), lift(np.c_[a, np.full(60, by + purl)], np.full(60, .0001))]
    me = bpy.data.meshes.new('cut'); me.from_pydata(v.tolist(), [], [(i, i + 1, i + 61, i + 60) for i in range(59)])
    mat = bpy.data.materials.new('cut'); mat.use_nodes = True
    mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (.01, .009, .008, 1)
    me.materials.append(mat); bpy.context.scene.collection.objects.link(bpy.data.objects.new('cut', me))

    # The button on the drape is a plain disc. Close to, it is turned horn with
    # four holes, sewn along the line of the buttonhole.
    me = ob.data
    kind = np.empty(len(me.polygons), np.int32); me.polygons.foreach_get('material_index', kind)
    size = np.empty(len(me.polygons), np.int32); me.polygons.foreach_get('loop_total', size)
    v = np.empty(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', v)
    co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3)
    p, n = at(np.array([[bx, by], [bx + .001, by], [bx, by + .001]]))
    n = n[0]; e1 = p[1] - p[0]; e1 -= n * (e1 @ n); e1 /= np.linalg.norm(e1); e2 = np.cross(n, e1); base = p[0] + n * .0024
    old = np.unique(v[np.repeat(kind, size) == 6])
    co[old] = base - n * .012; me.vertices.foreach_set('co', co.ravel()); me.update()
    from scipy.interpolate import PchipInterpolator
    t, hole, gap = .0042, .00088, .00190
    prof = PchipInterpolator([0, .55, .66, .78, .88, .96, 1.0], np.array([.52, .54, .66, .92, 1.0, .90, .62]) * t)
    rings, m = np.r_[np.linspace(.0001, .52, 70), np.linspace(.53, 1, 44)], 256
    th = np.linspace(0, 2 * np.pi, m, endpoint=False)
    R, A = np.meshgrid(rings, th, indexing='ij')
    X, Y, Z = R * r * np.cos(A), R * r * np.sin(A), prof(R)
    for hx in (-gap, gap):
        for hy in (-gap, gap):
            q = np.hypot(X - hx, Y - hy) / hole
            k = np.clip((1.12 - q) / .26, 0, 1); Z = Z - .0021 * k * k * (3 - 2 * k)
    X, Y, Z = np.vstack([X, X[-1:] * .995, X[-1:] * .93]), np.vstack([Y, Y[-1:] * .995, Y[-1:] * .93]), np.vstack([Z, Z[-1:] * .5, Z[-1:] * 0])
    place = lambda x, y, z: base + x[..., None] * e1 + y[..., None] * e2 + z[..., None] * n
    P = place(X, Y, Z).reshape(-1, 3); k = len(X)
    f = [(i * m + j, (i + 1) * m + j, (i + 1) * m + (j + 1) % m, i * m + (j + 1) % m) for i in range(k - 1) for j in range(m)]
    f.append(tuple(range(m)))
    b = bpy.data.meshes.new('horn'); b.from_pydata(P.tolist(), [], f); b.update()
    b.polygons.foreach_set('use_smooth', [True] * len(f))
    mat = bpy.data.materials.new('horn'); mat.use_nodes = True
    N = Nodes(mat.node_tree); pb = mat.node_tree.nodes['Principled BSDF']
    pos = N('Mapping', Vector=N('NewGeometry').outputs[0], Scale=(170, 170, 620), Rotation=(.3, .7, .4)).outputs[0]
    vein = N('TexNoise', Vector=pos, Scale=1.0, Detail=5.0, Distortion=1.1).outputs[0]
    dark, pale = lin(s['metal']) * .45, lin(s['metal']) * np.array([2.3, 1.9, 1.5])
    mat.node_tree.links.new(N('Mix', _data_type='RGBA', i0=N('MapRange', i0=vein, i1=.42, i2=.70, i3=0.0, i4=1.0).outputs[0], i6=tuple(dark) + (1,), i7=tuple(pale) + (1,)).outputs[2], pb.inputs['Base Color'])
    pb.inputs['Roughness'].default_value = .30; pb.inputs['Specular IOR Level'].default_value = .5
    b.materials.append(mat); bpy.context.scene.collection.objects.link(bpy.data.objects.new('horn', b))
    top, runs = float(prof(0)), []
    for hy in (-gap, gap):
        for o in (-.00042, -.00014, .00014, .00042):
            x = np.array([-gap - .0001, -gap + .0001, -gap * .45, 0, gap * .45, gap - .0001, gap + .0001])
            z = top + np.array([-.0014, -.0001, .00036, .00044, .00036, -.0001, -.0014]) + (.00016 if abs(o) < .0002 else 0)
            runs.append(place(x + rng.normal(0, .00002, 7), hy + o + rng.normal(0, .00003, 7), z))
    threads('sewn', runs, .00017, silk)


def aim(ob, eye, at):
    ob.location = eye
    ob.rotation_euler = (mathutils.Vector(at) - mathutils.Vector(eye)).to_track_quat('-Z', 'Y').to_euler()


def main():
    name, src, out = sys.argv[1:4]
    views = (sys.argv[4] if len(sys.argv) > 4 else 'front,back,side,detail').split(',')
    spp = int(sys.argv[5]) if len(sys.argv) > 5 else 72
    pct = int(sys.argv[6]) if len(sys.argv) > 6 else 100
    s = SAMPLES[name]
    d = np.load(src)
    x, f, kind, uv = d['x'], d['f'], d['kind'].astype(int), d['uv']
    if name in HOLE:                                       # the one macro with a cut edge in the middle of it
        uv = edges_cut(d, uv, .0034)
    # Shell, edge and lining share borders but not vertices. Welded, the edge turns
    # as one rolled piece; loose, smoothing pulls the borders apart into teeth.
    first, weld = np.unique(np.round(x * 2e5).astype(np.int64), axis=0, return_index=True, return_inverse=True)[1:]
    corner, f = f, weld.ravel()[f]
    ok = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    corner, f = corner[ok], f[ok]
    x = x[first]
    B = np.stack([x[:, 0], -x[:, 2], x[:, 1]], 1)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    me = bpy.data.meshes.new('g'); me.from_pydata(B.tolist(), [], f.tolist()); me.update()
    ob = bpy.data.objects.new('g', me); sc.collection.objects.link(ob)
    me.polygons.foreach_set('use_smooth', [True] * len(f))
    lay = me.uv_layers.new(name='uv')
    li = corner.ravel()
    lay.data.foreach_set('uv', uv[li].astype(np.float32).ravel())
    for key in ('seam', 'hem'):
        at = me.attributes.new(key, 'FLOAT', 'CORNER'); at.data.foreach_set('value', d[key][li].astype(np.float32))
    piece = np.where(np.arange(len(d['f'])) < int(d['shell_f']), d['pan'][d['f'][:, 0]], -1)[ok]
    me.attributes.new('piece', 'INT', 'FACE').data.foreach_set('value', piece.astype(np.int32))
    materials(s, me, out, *cloth(s['weave']))
    me.polygons.foreach_set('material_index', kind[corner[:, 0]].tolist())
    sub = ob.modifiers.new('s', 'SUBSURF'); sub.levels = sub.render_levels = 2; sub.uv_smooth = 'NONE'; sub.boundary_smooth = 'PRESERVE_CORNERS'
    sub.use_limit_surface = False  # the limit surface costs 3.5 GB here and looks the same
    # a seam is one line of thread: it rounds off along itself, not into its neighbours
    sewn = set(map(tuple, sewn_edges(d, weld.ravel()).tolist()))
    ends = np.empty(len(me.edges) * 2, np.int32); me.edges.foreach_get('vertices', ends)
    me.attributes.new('crease_edge', 'FLOAT', 'EDGE').data.foreach_set(
        'value', np.array([.45 if (min(a, b), max(a, b)) in sewn else 0 for a, b in ends.reshape(-1, 2).tolist()], np.float32))
    redrawn(ob, d)
    if name in HOLE:
        buttonhole(ob, d, s, *HOLE[name])

    cam = bpy.data.objects.new('c', bpy.data.cameras.new('c')); sc.collection.objects.link(cam); sc.camera = cam
    rig = bpy.data.objects.new('rig', None); sc.collection.objects.link(rig)
    mid = float(B[:, 2].min() + B[:, 2].max()) / 2
    # One large window high on the left, a card opposite, a strip behind each shoulder.
    # On the smooth cloths (shell and waxed) the strip on the right turns the edge
    # of a sleeve white, which is lost on a white page. In the pictures now in
    # public/renders that edge of void-jacket, verge-overshirt and ghost-01 was held
    # down afterwards, towards the cloth just inside it. A new render needs it again.
    for loc, e, sx, sy in (((-2.3, -2.0, 2.9), 150, 1.3, 1.9), ((2.7, -1.7, 1.2), 26, 2.2, 2.2), ((-1.5, 2.1, 2.3), 62, .5, 1.8), ((1.9, 1.9, 2.0), 90, .5, 1.8)):
        l = bpy.data.lights.new('a', 'AREA'); l.energy = e; l.shape = 'RECTANGLE'; l.size, l.size_y = sx, sy
        lo = bpy.data.objects.new('a', l); sc.collection.objects.link(lo); aim(lo, loc, (0, 0, mid)); lo.parent = rig
    w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True
    bg = w.node_tree.nodes['Background']; bg.inputs[0].default_value = (.86, .89, .94, 1); bg.inputs[1].default_value = .42

    r = sc.render; r.engine = 'CYCLES'
    sc.cycles.samples = spp; sc.cycles.use_denoising = True; sc.cycles.use_adaptive_sampling = True; sc.cycles.adaptive_threshold = .035
    sc.cycles.max_bounces = 5; sc.cycles.diffuse_bounces = 3; sc.cycles.transparent_max_bounces = 2
    r.use_persistent_data = True; r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, pct
    r.threads_mode = 'FIXED'; r.threads = int(os.environ.get('THREADS', '4'))
    sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'; sc.view_settings.exposure = .35
    r.image_settings.file_format = 'PNG'; r.image_settings.color_mode = 'RGBA'

    tmp = os.path.join(out, f'.{name}.png')
    c = cam.data
    for view in views:
        if view == 'detail':
            px, py, wide = DETAIL[name]
            near = np.where((np.abs(x[:, 0] - px) < .02) & (np.abs(x[:, 1] - py) < .02))[0]
            z = x[near, 2].max() if len(near) else .1
            c.type = 'PERSP'; c.lens = 100; c.sensor_fit = 'HORIZONTAL'; c.sensor_width = 36
            dist = wide * 100 / 36
            turn, stop = STAND.get(name, (.20, 5.6))
            aim(cam, (px + dist * turn, -z - dist * .96, py + dist * .10), (px, -z, py))
            c.dof.use_dof = True; c.dof.focus_distance = dist; c.dof.aperture_fstop = stop
            rig.rotation_euler = (0, 0, 0); r.film_transparent = True
            sc.view_settings.exposure = .35 + LIFT.get(name, 0)
            hairs = fuzz(ob, s, (px, -z, py), wide) if 'fuzz' in s else None
            sc.cycles.adaptive_threshold = .012 if name in HOLE else .035     # let no yarn be taken for noise
        else:
            c.type = 'PERSP'; c.sensor_fit = 'VERTICAL'; c.sensor_height = 24; c.dof.use_dof = False
            D = 5.2; c.lens = 24 * D / (H / PXM)
            sc.view_settings.exposure = .35; sc.cycles.adaptive_threshold = .035
            t = dict(front=.10, back=np.pi - .10, side=-1.12)[view]
            aim(cam, (np.sin(t) * D, -np.cos(t) * D, mid + .10), (0, 0, mid))
            rig.rotation_euler = (0, 0, t); r.film_transparent = True
        r.filepath = tmp
        bpy.ops.render.render(write_still=True)
        im = Image.open(tmp)
        if view == 'detail' and hairs:
            bpy.data.objects.remove(hairs)
        if view == 'detail':
            fog = Image.new('RGBA', im.size, '#e6e8ec'); fog.alpha_composite(im.convert('RGBA'))
            fog.convert('RGB').save(f'{out}/{name}-detail.webp', quality=64 if name in HOLE else 84, method=6)     # its weave is most of the weight
        else:
            im.save(f'{out}/{name}-{view}.webp', quality=88, alpha_quality=95, method=6)
            if view == 'front':
                box = im.getbbox(); cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                h = max((box[3] - box[1]) * 1.12, (box[2] - box[0]) * 1.4)
                im.crop((int(cx - h * .4), int(cy - h * .5), int(cx + h * .4), int(cy + h * .5))).resize((192, 240), Image.LANCZOS).save(f'{out}/{name}-thumb.webp', quality=86)
        os.remove(tmp)
        print(name, view, flush=True)
    for path in TEMP:
        os.remove(path)


main()
