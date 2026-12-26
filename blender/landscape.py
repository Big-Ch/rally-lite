"""Local course dressing for the ford. All dimensions are in metres, colors in linear RGB."""

import sys
import random
from pathlib import Path
import numpy as np
from math import sin, cos, tau
import bpy as b
from mathutils import Vector as V

root = Path.cwd()
sys.path.insert(0, str(root / "scene"))
import build as kit
import settings
import base
import channels

settings.for_build(kit.load_json("contracts.json")[0], ["weather=rain"])
s = b.context.scene
C = base.course_of()
data = channels.load("scene/data")
lo, hi = data.at("path", 20)[0] - 31, data.at("path", 30)[0] + 158
R = random.Random(517)
u = R.uniform
coll = b.data.collections.new("Ford | glen")
s.collection.children.link(coll)


def log(*a):
    print("GLEN", *a, flush=True)


def obj(mesh, p=(0, 0, 0), sc=1, a=0):
    ob = b.data.objects.new(mesh.name, mesh)
    coll.objects.link(ob)
    ob.location = p
    ob.scale = (sc, sc, sc) if isinstance(sc, (float, int)) else sc
    ob.rotation_euler[2] = a
    return ob


def mat(name, col, rough=0.68, glow=0, fade=1):
    m = b.data.materials.new(name)
    m.use_nodes = True
    ns = m.node_tree.nodes
    edge = m.node_tree.links.new
    new = lambda typ: ns.new("ShaderNode" + typ)
    p = ns.get("Principled BSDF")
    p.inputs["Base Color"].default_value = (*col, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Specular IOR Level"].default_value = 0.25
    if glow:
        p.inputs["Emission Color"].default_value = (*col, 1)
        p.inputs["Emission Strength"].default_value = glow
    if fade:
        d = new("CameraData")
        dist = new("MapRange")
        dist.inputs[1].default_value = 4
        dist.inputs[2].default_value = 112
        dist.inputs[3].default_value = 0
        dist.inputs[4].default_value = 0.98
        edge(d.outputs["View Distance"], dist.inputs[0])
        fog = new("Emission")
        fog.inputs[0].default_value = (0.30, 0.39, 0.46, 1)
        mix = new("MixShader")
        edge(dist.outputs[0], mix.inputs[0])
        edge(p.outputs[0], mix.inputs[1])
        edge(fog.outputs[0], mix.inputs[2])
        edge(mix.outputs[0], ns.get("Material Output").inputs[0])
    return m


def ground(name, low, high, wet=False):
    m = mat(name, low)
    n = m.node_tree.nodes
    edge = m.node_tree.links.new
    p = n.get("Principled BSDF")
    if wet:
        p.inputs["Specular IOR Level"].default_value = 0.53
    new = lambda typ: n.new("ShaderNode" + typ)
    tc = new("TexCoord")

    def noise(scale, detail, stretch):
        nn = new("TexNoise")
        nn.inputs["Scale"].default_value = scale
        nn.inputs["Detail"].default_value = detail
        nn.inputs["Roughness"].default_value = 0.64
        xyz = new("VectorMath")
        xyz.operation = "MULTIPLY"
        xyz.inputs[1].default_value = stretch
        edge(tc.outputs["UV"], xyz.inputs[0])
        edge(xyz.outputs[0], nn.inputs[0])
        return nn.outputs[0]

    a = noise(1.8 if wet else 2.6, 5, (0.25 if wet else 1, 1, 1))
    gr = noise(75, 2, (1, 1, 1))

    def ramp(inp, c1, c2, rng):
        r = new("ValToRGB")
        for k, c, loc in zip(r.color_ramp.elements, (c1, c2), rng):
            k.position = loc
            k.color = (*c, 1)
        edge(inp, r.inputs[0])
        return r.outputs[0]

    edge(ramp(a, low, high, (0.26, 0.72)), p.inputs["Base Color"])
    if wet:
        edge(ramp(a, (0.055,) * 3, (0.39,) * 3, (0.39, 0.64)), p.inputs["Roughness"])
    bu = new("Bump")
    bu.inputs["Strength"].default_value = 0.27 if wet else 0.65
    bu.inputs["Distance"].default_value = 0.0014 if wet else 0.018
    edge(gr, bu.inputs["Height"])
    edge(bu.outputs[0], p.inputs["Normal"])
    return m


class Shape:
    def __init__(self):
        self.v = []
        self.f = []
        self.m = []

    def face(self, mi, *vs):
        i = len(self.v)
        self.v.extend(vs)
        self.f.append(tuple(range(i, len(self.v))))
        self.m.append(mi)

    def rod(self, mi, a, z, r, t, N=6):
        a = V(a)
        z = V(z)
        d = (z - a).normalized()
        u = d.orthogonal().normalized()
        v = d.cross(u)
        l = [u * cos(tau * i / N) + v * sin(tau * i / N) for i in range(N)]
        k = len(self.v)
        self.v.extend([a + r * x for x in l] + [z + t * x for x in l])
        for i in range(N):
            j = (i + 1) % N
            self.f.append((k + i, k + j, k + N + j, k + N + i))
            self.m.append(mi)
        self.f.append(tuple(range(k + N, k + 2 * N)))
        self.m.append(mi)

    def create(self, name, mats):
        me = b.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        for m in mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", np.array(self.m, dtype="i"))
        me.update()
        return me


def road():
    log("terrain", lo, hi)
    rm = [
        ground("Wet aggregate", (0.018, 0.022, 0.026), (0.125, 0.127, 0.119), True),
        ground("Wheel ruts", (0.010, 0.014, 0.017), (0.079, 0.078, 0.067), True),
        ground("Shale shoulder", (0.039, 0.027, 0.019), (0.21, 0.158, 0.094)),
        ground("Bracken litter", (0.014, 0.021, 0.009), (0.088, 0.082, 0.025)),
    ]
    ds = np.array(
        [
            0,
            0.25,
            0.53,
            0.715,
            0.8,
            1.02,
            1.18,
            1.32,
            1.65,
            1.92,
            2.16,
            2.35,
            2.48,
            2.65,
            2.85,
            3.1,
            3.42,
            3.75,
            4.25,
            4.8,
            5.6,
            6.5,
            7.8,
            9.25,
            11,
            13,
            15,
            18,
            22,
            27,
            34,
            42,
            53,
            70,
        ]
    )
    ds = np.r_[-ds[:0:-1], ds]
    ss = np.arange(lo, hi, 0.315)
    A, D = np.meshgrid(ss, ds, indexing="ij")
    D = (
        D
        + 0.039 * np.sin(A * 1.07 + D)
        + 0.023 * np.cos(A * 3.71 - D)
        + 0.039 * np.cos(0.41 * A)
    )
    P = C.offset(A, D)
    assert np.isfinite(P).all()
    k = len(ds)
    m = b.data.meshes.new("A wet single track")
    f = []
    ix = []
    for i in range(len(ss) - 1):
        for j in range(k - 1):
            a = i * k + j
            d = abs(0.5 * (ds[j] + ds[j + 1]))
            f.append((a, a + k, a + k + 1, a + 1))
            ix.append(3 if d > 2.87 else 2 if d > 2.35 else 1 if 0.76 < d < 1.18 else 0)
    m.from_pydata(P.reshape(-1, 3).tolist(), [], f)
    for t in rm:
        m.materials.append(t)
    m.polygons.foreach_set("material_index", np.array(ix, dtype="i"))
    m.polygons.foreach_set("use_smooth", np.ones(len(f), dtype=bool))
    uv = m.uv_layers.new()
    coords = np.stack((A.ravel(), D.ravel()), axis=1)
    uv.data.foreach_set("uv", np.asarray(coords[np.array(f)].ravel(), dtype="f"))
    m.update()
    obj(m)
    ford = C.features("ford")[0]
    Q = np.array(ford["outline"][0])
    pl = C.offset(Q[:, 0], Q[:, 1])
    pl[:, 2] = ford["level"] + 0.003
    sh = Shape()
    sh.face(0, *pl)
    obj(sh.create("Blackwater", [mat("Peat water", (0.043, 0.036, 0.024), 0.045)]))
    log("road ready")


road()
bark = mat("Rain soaked bark", (0.039, 0.023, 0.014))
birch = mat("Silver bark", (0.21, 0.20, 0.165))
spruce = [
    mat("Fir", x, 0.68, 0.09)
    for x in [
        (0.008, 0.024, 0.017),
        (0.018, 0.044, 0.022),
        (0.043, 0.065, 0.020),
        (0.027, 0.049, 0.026),
    ]
]
leaves = [
    mat("Alder", x, 0.6, 0.12)
    for x in [
        (0.057, 0.080, 0.017),
        (0.108, 0.139, 0.023),
        (0.225, 0.165, 0.028),
        (0.31, 0.26, 0.047),
        (0.050, 0.084, 0.021),
    ]
]
grass = [
    mat("Bracken", x, 0.58, 0.13)
    for x in [
        (0.027, 0.051, 0.017),
        (0.069, 0.09, 0.025),
        (0.17, 0.145, 0.027),
        (0.21, 0.127, 0.033),
    ]
]
Z = V((0, 0, 1))


def pine():
    sh = Shape()
    h = u(13.0, 19.0)
    lean = V((u(-0.7, 0.7), u(-0.5, 0.5), h))
    sh.rod(0, -Z * 0.65, lean, 0.18, 0.018, 9)
    for k in range(142):
        t = 0.105 + k * 0.0062
        base = lean * t
        a = k * 2.39996 + u(-0.5, 0.5)
        X = V((cos(a), sin(a), 0))
        Y = X.cross(Z)
        L = u(1.16, 2.96) * (1.12 - t) ** 0.59
        end = base + L * X + Z * (t - 0.74) * L
        sh.rod(0, base, end, 0.032, 0.004, 3)
        if t < 0.24 and u(0, 1) < 0.7:
            continue
        for side in (-1, 1):
            for j in range(11):
                q = j / 11
                p = base.lerp(end, q)
                width = (1 - q * 0.8) * u(0.28, 0.60) * L
                tip = (
                    p
                    + X * (0.63 * width)
                    + Y * (side * 0.57 * width)
                    - Z * u(-0.14, 0.39)
                )
                tone = R.choices([1, 2, 3, 4], [5, 5, 1, 3])[0]
                sh.face(
                    tone,
                    p - X * 0.09,
                    tip + Z * 0.09,
                    tip + X * 0.11 - Z * 0.16,
                    p + X * 0.21,
                )
                sh.face(
                    tone, p + Z * 0.13, tip - Z * u(0.07, 0.32), p + X * 0.25 - Z * 0.08
                )
    return sh.create("Sitka", [bark] + spruce)


def alder(gold):
    sh = Shape()
    lean = V((u(-1, 1), u(-0.9, 0.9), u(8, 14)))
    sh.rod(0, -Z * 0.55, lean, 0.128, 0.03, 8)
    for k in range(32):
        t = u(0.21, 0.99)
        a = k * 2.399 + u(-0.38, 0.38)
        X = V((cos(a), sin(a), 0))
        Y = X.cross(Z)
        base = lean * t
        q = base + X * u(0.65, 1.7) + Z * u(0.4, 1.4)
        sh.rod(0, base, q, 0.044, 0.017, 4)
        for side in (-1, 0, 1):
            e = q + X * u(0.3, 1.15) + Y * side * u(0.4, 1.4) + Z * u(0.28, 1.67)
            sh.rod(0, q, e, 0.018, 0.002, 3)
            color = R.choice([1, 2, 3, 3, 4] if gold else [1, 1, 2, 2, 5])
            for i in range(35):
                p = e + V((u(-0.72, 0.72), u(-0.69, 0.69), u(-0.64, 0.64)))
                v = V((u(-0.29, 0.29), u(-0.24, 0.24), u(-0.19, 0.19)))
                m = v.orthogonal().normalized() * u(0.08, 0.24)
                sh.face(color, p - v, p + m, p + v + Z * 0.07, p - m)
    return sh.create("Birch" if gold else "Alder", [birch if gold else bark] + leaves)


def bush():
    sh = Shape()
    for k in range(115):
        a = u(0, tau)
        X = V((cos(a), sin(a), 0))
        Y = X.cross(Z)
        base = X * u(0, 0.36) - Z * 0.08
        q = base + X * u(0.02, 0.36) + Z * u(0.17, 0.67)
        co = R.randrange(4)
        sh.face(co, base - Y * 0.024, base + Y * 0.026, q + Y * 0.027, q - Y * 0.019)
        sh.face(
            co, q + Y * 0.028, q + X * u(0.06, 0.31) + Z * u(-0.12, 0.20), q - Y * 0.023
        )
    return sh.create("Tuft", grass)


def outcrops():
    sh = Shape()
    top = Z * u(0.36, 0.86)
    ring = [
        V(
            (
                u(0.58, 1.03) * cos(i * tau / 7),
                u(0.5, 0.9) * sin(i * tau / 7),
                u(0.07, 0.32),
            )
        )
        for i in range(7)
    ]
    for i, a in enumerate(ring):
        d = ring[(i + 1) % 7]
        sh.face(0, a, d, top)
        sh.face(0, d, a, a * 0.88 - Z * 0.4, d * 0.88 - Z * 0.4)
    return sh.create("Stone", [mat("Gneiss", (0.082, 0.079, 0.072), 0.42)])


firs = [pine() for i in range(4)]
alders = [alder(i < 2) for i in range(4)]
bushes = [bush() for i in range(5)]
rocks = [outcrops() for i in range(4)]
forest = []
for side in (-1, 1):
    for i in range(1470):
        st = u(lo, hi)
        d = side * u(4.2, 44.0)
        if side < 0 and 798 < st < 933 and abs(d) < 23 and R.random() < 0.89:
            continue
        golden = st < 643 and R.random() < 0.72
        decid = golden or (st < 777 and R.random() < 0.25)
        mesh = R.choice(alders[:2] if golden else alders[2:] if decid else firs)
        sc = u(0.51, 1.33) * (0.76 if abs(d) < 6.8 else 1)
        forest.append((st, d, mesh, sc))
    for i in range(2900):
        st = u(lo, hi)
        d = side * (2.68 + 5.4 * R.random() ** 2)
        sc = u(0.25, 0.94) * min(1, abs(d) - 2.21)
        if R.random() < 0.19:
            mesh = R.choice(rocks)
            sc *= u(0.1, 0.84)
        else:
            mesh = R.choice(bushes)
            sc *= u(0.67, 1.9)
        forest.append((st, d, mesh, sc))
S, D, *_ = zip(*forest)
positions = C.offset(np.array(S), np.array(D))
near = C.locate(positions[:, :2])[1]
for (_, d, mesh, sc), p, dst in zip(forest, positions, near):
    if abs(dst) < 2.52 or abs(dst) < 3.8 and abs(d) > 4.15:
        continue
    obj(mesh, p, sc, u(0, tau))
log("forest", len(coll.objects))
white = mat("Ivory retroreflector", (0.67, 0.66, 0.56), 0.28, 0.18)
black = mat("Black paint", (0.009, 0.014, 0.016), 0.34)
red = mat("Vermilion stripe", (0.82, 0.04, 0.004), 0.27, 0.26)
yellow = mat("Flag yellow", (0.93, 0.49, 0.006), 0.29, 0.32)
sh = Shape()
for z1, z2, col in [(-0.15, 0.59, 0), (0.59, 0.84, 1), (0.84, 0.97, 0)]:
    sh.rod(col, (0, 0, z1), (0, 0, z2), 0.059, 0.059, 6)
sh.rod(2, (0, 0, 0.68), (0, 0, 0.79), 0.061, 0.061, 6)
post = sh.create("Distance", [white, black, red])
for st in list(np.arange(lo, hi, 26.0)) + [720.0, 732.0]:
    for side in (-1, 1):
        ob = obj(post, C.offset(st, side * 2.92), u(0.87, 1.07))
        ob.rotation_euler[1] = u(-0.09, 0.09)


def corner_sign(st, side):
    a = C.at(st)
    t = V(a.tan)
    left = V(a.left)
    sh = Shape()
    sh.rod(0, (0, 0, -0.23), (0, 0, 1.59), 0.042, 0.042)

    def quad(mi, x, y, w, h, advance):
        p = x * left + y * Z - t * advance
        sh.face(mi, p, p + Z * h, p + Z * h + left * w, p + left * w)

    quad(1, -0.43, 0.88, 0.86, 0.72, 0.05)
    quad(2, -0.4, 0.91, 0.8, 0.66, 0.054)
    for k in (-1, 1):
        sh.face(
            1,
            *[
                left * (-side * x) + Z * (1.24 + k * y) - t * 0.061
                for x, y in [(0.29, 0), (0.02, 0), (-0.265, 0.331), (0.004, 0.331)]
            ],
        )
    obj(sh.create("Bend", [bark, black, yellow]), C.offset(st, 3.53 * side))


sts = np.arange(lo + 20, hi - 20, 1.0)
ts = C.at(sts).tan
kappa = np.cross(ts[:-12], ts[12:])[:, 2]
peaks = []
for idx in np.argsort(-abs(kappa)):
    st = sts[idx + 6]
    if abs(kappa[idx]) < 0.09 or any(abs(p - st) < 68 for p in peaks):
        continue
    peaks.append(st)
    for e in (-8, 0, 8):
        corner_sign(st + e, -float(np.sign(kappa[idx])))
log("bends", peaks)
s.render.engine = "CYCLES"
s.render.use_persistent_data = True
s.render.use_motion_blur = True
s.render.motion_blur_shutter = 0.29
s.render.image_settings.file_format = "PNG"
s.render.image_settings.color_mode = "RGB"
s.render.image_settings.color_depth = "8"
s.render.image_settings.compression = 14
s.render.film_transparent = False
s.render.fps = 24
s.render.fps_base = 1
s.render.use_border = False
s.cycles.samples = 12
s.cycles.time_limit = 0
s.cycles.max_bounces = 6
s.cycles.diffuse_bounces = 2
s.cycles.glossy_bounces = 2
s.cycles.transmission_bounces = 6
s.cycles.transparent_max_bounces = 32
s.cycles.use_denoising = True
s.cycles.denoiser = "OPENIMAGEDENOISE"
s.cycles.denoising_use_gpu = True
s.cycles.use_adaptive_sampling = True
s.cycles.adaptive_min_samples = 4
s.cycles.adaptive_threshold = 0.12
s.cycles.sample_clamp_indirect = 3.0
s.cycles.caustics_refractive = False
s.cycles.caustics_reflective = False
s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = (
    1280,
    720,
    100,
)
s.frame_start, s.frame_end = 481, 720
s.frame_set(481)
log("camera", s.camera.name, s.camera.data.lens, s.view_settings.exposure)
b.ops.wm.save_as_mainfile(filepath=str(root / "rally.blend"), compress=False)
