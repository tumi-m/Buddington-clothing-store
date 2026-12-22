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
    'obsidian-coat': dict(weave='melton', outer='#292a30', lining='#6a6058', metal='#0f0f10', rough=.92, sheen=.35),
    'void-jacket': dict(weave='shell', outer='#33363b', lining='#777a7c', trim='#2a2c30', rib='#222428', tape='#5a5f66', metal='#15161a', rough=.46, sheen=.03),
    'dusk-trousers': dict(weave='twill', outer='#43443a', lining='#8d8880', metal='#121215', rough=.84, sheen=.12),
    'ashford-blazer': dict(weave='mohair', outer='#a29b8e', lining='#5f5a55', metal='#3a332c', rough=.8, sheen=.22),
    'monolith-knit': dict(weave='merino', outer='#34363a', lining='#2b2d30', rib='#303236', metal='#111111', rough=.95, sheen=.3),
    'verge-overshirt': dict(weave='waxed', outer='#5a666e', lining='#8b8a80', metal='#1d2226', rough=.56, sheen=.03),
    'ghost-01': dict(weave='shell', outer='#ffffff', lining='#2a2b2e', tape='#101114', metal='#0c0c0e', rough=.55, sheen=.03, dazzle=True),
    'ghost-02': dict(weave='fleece', outer='#ffffff', lining='#1d1e21', tape='#101114', metal='#0c0c0e', rough=.9, sheen=.15, dazzle=True),
    'ghost-03': dict(weave='twill', outer='#ffffff', lining='#232427', tape='#101114', metal='#0c0c0e', rough=.8, sheen=.08, dazzle=True),
}
# Where the macro looks: point on the cloth (x, y, metres) and width of view.
DETAIL = {  # x, y of a feature worth a close look, and how wide the frame is, in metres
    'obsidian-coat': (.015, .93, .19), 'void-jacket': (-.165, 1.36, .24), 'dusk-trousers': (-.10, .965, .22),
    'ashford-blazer': (.01, 1.09, .22), 'monolith-knit': (-.02, 1.44, .24), 'verge-overshirt': (-.13, 1.245, .22),
    'ghost-01': (.0, 1.28, .34), 'ghost-02': (-.03, 1.36, .34), 'ghost-03': (.0, .86, .34),
}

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
        f = fibres(90000, 5, .7, 5)
        h = .55 * f + .25 * c + .20 * b
        return h, .80 + .45 * f + .12 * (b - .5)
    if kind == 'mohair':
        w = np.abs(np.sin(u * 110 * np.pi)); q = np.abs(np.sin(v * 96 * np.pi))
        over = ((u * 110).astype(int) + (v * 96).astype(int)) % 2
        plain = np.where(over == 0, w ** .6 * (.6 + .4 * q), q ** .6 * (.6 + .4 * w))
        slub = noise(24, 9)[:, :1] * .5 + noise(160, 10)[:1, :] * .5
        f = fibres(9000, 9, .6, 6)
        h = .62 * plain + .3 * f + .1 * c
        return h, .84 + .12 * plain + .30 * f + .16 * (slub - .5) + .10 * (np.where(over == 0, noise(110, 12)[:1, :], noise(96, 13)[:, :1]) - .5)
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
            c = n('Mix', _data_type='RGBA', _blend_type='MULTIPLY', i0=n.math('MULTIPLY', valley, .75), i6=c, i7=(.12, .12, .12, 1)).outputs[2]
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
        depth = dict(melton=.00050, mohair=.00042, merino=.0016, fleece=.00045, waxed=.00040, shell=.00030, twill=.00042)[s['weave']]
        L.new(n('Bump', Strength=1.0, Distance=depth, Height=rise).outputs[0], p.inputs['Normal'])
        L.new(c, p.inputs['Base Color'])
        p.inputs['Roughness'].default_value = .5 if key == 'lining' else s['rough']
        p.inputs['Sheen Weight'].default_value = 0 if key == 'lining' else s['sheen']
        p.inputs['Sheen Roughness'].default_value = .45
        p.inputs['Specular IOR Level'].default_value = .30
        me.materials.append(mat)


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
    materials(s, me, out, *cloth(s['weave']))
    me.polygons.foreach_set('material_index', kind[corner[:, 0]].tolist())
    sub = ob.modifiers.new('s', 'SUBSURF'); sub.levels = sub.render_levels = 2; sub.uv_smooth = 'NONE'; sub.boundary_smooth = 'PRESERVE_CORNERS'
    sub.use_limit_surface = False  # the limit surface costs 3.5 GB here and looks the same

    cam = bpy.data.objects.new('c', bpy.data.cameras.new('c')); sc.collection.objects.link(cam); sc.camera = cam
    rig = bpy.data.objects.new('rig', None); sc.collection.objects.link(rig)
    mid = float(B[:, 2].min() + B[:, 2].max()) / 2
    # One large window high on the left, a card opposite, a strip behind each shoulder.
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
            aim(cam, (px + dist * .20, -z - dist * .96, py + dist * .10), (px, -z, py))
            c.dof.use_dof = True; c.dof.focus_distance = dist; c.dof.aperture_fstop = 5.6
            rig.rotation_euler = (0, 0, 0); r.film_transparent = True
            sc.view_settings.exposure = .35 + LIFT.get(name, 0)
        else:
            c.type = 'PERSP'; c.sensor_fit = 'VERTICAL'; c.sensor_height = 24; c.dof.use_dof = False
            D = 5.2; c.lens = 24 * D / (H / PXM)
            sc.view_settings.exposure = .35
            t = dict(front=.10, back=np.pi - .10, side=-1.12)[view]
            aim(cam, (np.sin(t) * D, -np.cos(t) * D, mid + .10), (0, 0, mid))
            rig.rotation_euler = (0, 0, t); r.film_transparent = True
        r.filepath = tmp
        bpy.ops.render.render(write_still=True)
        im = Image.open(tmp)
        if view == 'detail':
            fog = Image.new('RGBA', im.size, '#e6e8ec'); fog.alpha_composite(im.convert('RGBA'))
            fog.convert('RGB').save(f'{out}/{name}-detail.webp', quality=84, method=6)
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
