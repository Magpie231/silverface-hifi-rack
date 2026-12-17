"""Blender-only machine shop. Positive Z comes out of the panel towards camera."""

import math
import random
from math import atan2, cos, pi, radians, sin

import bmesh
import bpy
from finishes import Finishes
from mathutils import Vector

TAU = 2 * pi


def polar(x, y, r, deg):
    a = radians(deg)
    return x + r * sin(a), y - r * cos(a)


class Workshop(Finishes):
    def __init__(self, scene, w, h):
        self.scene, self.w, self.h = scene, w, h
        self.groups = {}
        self.materials()
        self.cache = {}

    def xyz(self, x, y, z):
        return x - self.w / 2, self.h / 2 - y, z

    def group(self, name):
        if name not in self.groups:
            col = bpy.data.collections.new(name)
            self.scene.collection.children.link(col)
            self.groups[name] = col
        self.col = self.groups[name]

    def studio(self):
        self.scene.world = bpy.data.worlds.new("Slate studio")
        world = self.scene.world
        world.use_nodes = True
        self.environment(world)

        def soft(name, xyz, aim, sizes, power, col):
            light = bpy.data.lights.new(name, "AREA")
            light.shape = "RECTANGLE"
            light.size, light.size_y = sizes
            light.energy = power
            light.color = col
            obj = bpy.data.objects.new(name, light)
            self.scene.collection.objects.link(obj)
            obj.location = self.xyz(*xyz)
            a = Vector(self.xyz(*aim)) - obj.location
            obj.rotation_euler = a.to_track_quat("-Z", "Y").to_euler()
            if name.startswith("Strip"):
                obj.rotation_euler.rotate_axis("Z", 0.43)

        # Full-width flags and asymmetric warm/cool strip boxes give rolled
        # edges an unbroken highlight while the gaps read in polished hubs.
        soft("Key", (270, -350, 1280), (775, 400, 0), (1740, 710), 3.05e6, (1, 0.91, 0.815))
        soft("Cool silk", (1800, 520, 1500), (1100, 510, 0), (850, 1800), 1.14e6, (0.81, 0.915, 1))
        soft("Left kicker", (-260, 185, 430), (570, 460, 0), (1450, 185), 1.05e6, (1, 0.94, 0.86))
        soft("Ceiling strip", (850, 43, 1770), (850, 400, 0), (2350, 93), 0.66e6, (1, 0.986, 0.92))
        soft("Floor bounce", (800, 1450, 580), (800, 750, 0), (2030, 245), 0.76e6, (0.85, 0.9, 1))
        soft("Narrow card", (1160, 580, 1820), (1150, 500, 0), (1770, 260), 0.19e6, (1, 0.92, 0.79))

        soft("Strip A", (436, 402, 875), (436, 402, 0), (131, 1520), 0.55e6, (1, 0.974, 0.922))
        soft("Strip B", (1510, 542, 1010), (1510, 542, 0), (102, 1510), 0.36e6, (0.9, 0.95, 1))
        soft("Rim", (950, -65, 304), (959, 336, 0), (1760, 58), 0.67e6, (1, 0.96, 0.86))
        soft("Reflection", (660, 223, 1130), (660, 223, 0), (90, 531), 0.11e6, (0.88, 0.937, 1))
        soft("Spark", (42, -45, 310), (555, 335, 0), (630, 54), 0.22e6, (1, 0.855, 0.72))

    def obj(self, name, mesh, material, x=960, y=540, z=0, angle=0):
        obj = bpy.data.objects.new(name, mesh)
        self.col.objects.link(obj)
        obj.location = self.xyz(x, y, z)
        obj.rotation_euler.z = -radians(angle)
        if len(mesh.materials) == 0:
            mesh.materials.append(material)
        obj.material_slots[0].link = "OBJECT"
        obj.material_slots[0].material = material
        return obj

    def mesh(self, key, vs, fs, bevel=0, segments=4, smooth=False):
        if key in self.cache:
            return self.cache[key]
        mesh = bpy.data.meshes.new(str(key[0]))
        mesh.from_pydata(vs, [], fs)
        mesh.update()
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        if bevel:
            edge = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0) > 0.37]
            bmesh.ops.bevel(
                bm,
                geom=edge,
                offset=bevel,
                segments=segments,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        uv = bm.loops.layers.uv.new("Brush")
        for face in bm.faces:
            axis = max(range(3), key=lambda i: abs(face.normal[i]))
            for loop in face.loops:
                q = loop.vert.co
                loop[uv].uv = (q.y if axis == 0 else q.x, q.y if axis == 2 else q.z)
        bm.to_mesh(mesh)
        bm.free()
        for poly in mesh.polygons:
            poly.use_smooth = smooth or (
                abs(poly.normal.z) < 0.99995 and len(poly.vertices) <= 4 and bevel > 0
            )
        mesh.update()
        self.cache[key] = mesh
        return mesh

    def box(self, name, x, y, z, w, h, depth, mat, bevel=0, angle=0):
        # z is always the front face.
        key = ("milled", w, h, depth, bevel)
        if key not in self.cache:
            vs = [
                (a * w / 2, c * h / 2, k)
                for k in (-depth, 0)
                for a, c in ((-1, -1), (1, -1), (1, 1), (-1, 1))
            ]
            fs = [(3, 2, 1, 0), (4, 5, 6, 7)] + [
                (i, (i + 1) % 4, 4 + (i + 1) % 4, i + 4) for i in range(4)
            ]
            self.mesh(key, vs, fs, bevel, 5)
        return self.obj(name, self.cache[key], mat, x, y, z, angle)

    def turn(self, name, x, y, z, profile, mat, bevel=0, n=128, angle=0):
        # Closed annular radial section, (radius, height) in local space.
        key = ("turned", tuple(profile), bevel, n)
        if key not in self.cache:
            N = len(profile)
            vs = [
                (r * cos(TAU * i / n), r * sin(TAU * i / n), h)
                for i in range(n)
                for r, h in profile
            ]
            fs = [
                (
                    i * N + j,
                    ((i + 1) % n) * N + j,
                    ((i + 1) % n) * N + (j + 1) % N,
                    i * N + (j + 1) % N,
                )
                for i in range(n)
                for j in range(N)
            ]
            self.mesh(key, vs, fs, bevel, 4)
        return self.obj(name, self.cache[key], mat, x, y, z, angle)

    def ring(self, name, x, y, z, R, r, depth, mat, bevel=0.35, n=128):
        return self.turn(name, x, y, z, [(r, -depth), (R, -depth), (R, 0), (r, 0)], mat, bevel, n)

    def disc(self, name, x, y, z, r, depth, mat, bevel=0.5, n=96):
        key = ("disc", r, depth, bevel, n)
        if key not in self.cache:
            vs = [
                (r * cos(TAU * i / n), r * sin(TAU * i / n), h)
                for h in (-depth, 0)
                for i in range(n)
            ]
            fs = [list(reversed(range(n))), list(range(n, n * 2))]
            fs += [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
            self.mesh(key, vs, fs, bevel, 5)
        return self.obj(name, self.cache[key], mat, x, y, z)

    def beam(self, name, p, q, z, width, depth, mat, bevel=0.3):
        x, y = p
        u, v = q
        return self.box(
            name,
            (x + u) / 2,
            (y + v) / 2,
            z,
            math.hypot(u - x, v - y),
            width,
            depth,
            mat,
            bevel,
            math.degrees(atan2(v - y, u - x)),
        )

    def screw(self, x, y, z, r=6, angle=27, dark=False, cross=False):
        D = self.disc
        D("Countersink", x, y, z + 0.25, r * 1.15, 1.1, self.dark, 0.24, 48)
        D("Screw", x, y, z + 1.7, r, 2.2, self.gun if dark else self.steel, r * 0.16, 48)
        for i in range(2 if cross else 1):
            self.box(
                "Milled slot",
                x,
                y,
                z + 1.76,
                r * (1.29 if cross else 1.72),
                r * 0.325,
                0.45,
                self.dark,
                0.14,
                angle + 90 * i,
            )
            self.box(
                "Blade glint",
                x,
                y + r * 0.12,
                z + 1.78,
                r * (1.29 if cross else 1.6),
                r * 0.072,
                0.41,
                self.gun if dark else self.silver,
                0.03,
                angle + 90 * i,
            )

    def fluted(self, x, y, z, r, length, depth, mat, teeth=144, ridge=1.6):
        # Facets are real cuts with alternating surface normals, including a
        # bright top bevel on each ridge.
        n = 2 * teeth
        key = ("knurl", r, length, depth, teeth, ridge)
        if key not in self.cache:
            profile = [
                (r - length, -depth),
                (r, -depth),
                (r, -ridge),
                (r - ridge, 0),
                (r - length, 0),
            ]
            k = len(profile)
            vs = [
                (
                    (s - (i % 2) * ridge * (j in (1, 2, 3))) * cos(TAU * i / n),
                    (s - (i % 2) * ridge * (j in (1, 2, 3))) * sin(TAU * i / n),
                    h,
                )
                for i in range(n)
                for j, (s, h) in enumerate(profile)
            ]
            fs = [
                (
                    i * k + j,
                    ((i + 1) % n) * k + j,
                    ((i + 1) % n) * k + (j + 1) % k,
                    i * k + (j + 1) % k,
                )
                for i in range(n)
                for j in range(k)
            ]
            self.mesh(key, vs, fs)
        return self.obj("Diamond knurl", self.cache[key], mat, x, y, z)

    def mill(self, obj, paths, bevel):
        # Batch through cuts in the face. Curves are true holes; transparency
        # is produced by the camera, never by painting a slot on the flange.
        vs, fs = [], []
        for loop in paths:
            k = len(vs)
            n = len(loop)
            vs.extend((x, -y, h) for h in (-30, 30) for x, y in loop)
            fs.extend([list(range(k, k + n)), list(reversed(range(k + n, k + 2 * n)))])
            fs.extend((k + i, k + (i + 1) % n, k + n + (i + 1) % n, k + n + i) for i in range(n))
        mesh = self.mesh(("cutter", obj.name), vs, fs)
        cutter = self.obj("Mill", mesh, self.black)
        cutter.location = obj.location.copy()
        obj.data = obj.data.copy()
        md = obj.modifiers.new("Mill", "BOOLEAN")
        md.operation = "DIFFERENCE"
        md.solver = "EXACT"
        md.object = cutter
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=md.name)
        bpy.data.objects.remove(cutter, do_unlink=True)
        bevel_mod = obj.modifiers.new("Edge break", "BEVEL")
        bevel_mod.width = bevel
        bevel_mod.segments = 5
        bevel_mod.limit_method = "ANGLE"
        bevel_mod.angle_limit = 0.42
        bevel_mod.use_clamp_overlap = False
        bevel_mod.harden_normals = True
        obj.modifiers.new("Face weighted", "WEIGHTED_NORMAL")

    def nab(self, x, y, z, R):
        D, B, F = self.disc, self.box, self.ring
        flange = D("10½ in · drilled flange", x, y, z, R, 7, self.reel, 0, 512)
        paths = []
        for i in range(3):
            center = 120 * i + 18
            # Map a rounded rectangle to an annular sector. Long outer
            # edges follow the circumference of the NAB reel.
            path = []
            for cx, cy, start in [(1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)]:
                for j in range(17):
                    t = radians(start + 90 * j / 16)
                    u = cx * 29.5 + 8.0 * cos(t)
                    v = 169 + cy * 22 + 26 * sin(t)
                    path.append(polar(0, 0, v, center + u))
                if cy == cx:
                    path.extend(
                        polar(0, 0, 169 + cy * 48, center + cx * (29.5 - 59 * j / 48))
                        for j in range(1, 48)
                    )
            paths.append(path)
            for angle, r, hole in [
                (center + 60, 197, 10.25),
                (center + 60, 137, 5.3),
                (center + 52, 217, 3.9),
                (center + 68, 217, 3.9),
            ]:
                u, v = polar(0, 0, r, angle)
                paths.append([polar(u, v, hole, j * 360 / 48) for j in range(48)])
        self.mill(flange, paths, 2.25)
        # A second camera-invisible copy of the exact cut flange casts
        # raking light onto the oxide. It is sampled as a separate pass.
        shadow = flange.copy()
        self.groups["reel"].objects.link(shadow)
        self.shadow_cast(shadow)
        shadow.location.z -= 6
        self.window_cast = shadow
        F("Rolled flange edge", x, y, z + 0.8, R - 0.8, R - 4, 2, self.silver, 0.5, 512)
        F("Oxide witness line", x, y, z + 0.21, R - 7.1, R - 8.4, 0.5, self.gun, 0.08, 512)
        F("Polish", x, y, z + 0.33, R - 8.4, R - 9.1, 0.5, self.silver, 0.08, 512)
        F("Cut track", x, y, z + 0.12, 114, 112.7, 0.3, self.steel, 0.13, 256)
        F("Cut track", x, y, z + 0.16, 110, 109.1, 0.3, self.gun, 0.09, 256)
        F("Central aperture", x, y, z + 1.3, 81, 54, 2, self.gun, 0.6, 256)
        for i in range(6):
            a = 120 * (i // 2) + (1 if i % 2 == 0 else -1) * 17 + 18
            self.screw(*polar(x, y, 96, a), z, 5.6, 18 + i * 79, False, True)
        # Black NAB clamp, three radial jaws and centre axis.
        D("Rubber seat", x, y, z + 3, 77, 3.5, self.rubber, 1.3, 192)
        F("Retainer", x, y, z + 5, 74, 65, 4, self.steel, 1.2, 192)
        D("Clamp body", x, y, z + 7, 68, 6, self.black, 2.1, 192)
        self.fluted(x, y, z + 11, 67, 7, 6, self.charcoal, 112, 1.1)
        D("Bakelite", x, y, z + 12, 60, 5, self.shiny, 2.1)
        for i in range(3):
            a = 120 * i + 78
            u, v = polar(x, y, 57, a)
            B("NAB lug", u, v, z + 14, 30, 36, 12, self.black, 5.7, a)
            B("Jaw inlay", u, v, z + 14.4, 15, 22, 2, self.gun, 0.9, a)
            self.screw(u, v, z + 14.5, 4.9, a + 15, True)
        F("Milled rim", x, y, z + 15, 47, 43, 6, self.silver, 1.45)
        D("Spindle face", x, y, z + 17, 43, 6, self.gun, 2.4)
        D(
            "Spun bearing",
            x,
            y,
            z + 19,
            38,
            5,
            self.concentric("Spin finish", (0.48, 0.485, 0.49), 76, 0.285),
            1.75,
        )
        F("E clip", x, y, z + 19.5, 23.9, 22.3, 1, self.black, 0.21)
        D("Axis", x, y, z + 21, 17, 6, self.black, 2.3)
        D("Brass tip", x, y, z + 23, 9.5, 5, self.silver, 2.1)
        D("Center drill", x, y, z + 23.5, 3.2, 1, self.gun, 0.35)

    def tape_pack(self, x, y, z, core, outer):
        self.groups["reel"].objects.unlink(self.window_cast)
        self.col.objects.link(self.window_cast)
        # Individual ridges are bundles of windings standing fractionally
        # proud of the face. Aperiodic size and offset model edge scatter.
        mat = self.material(
            "Wound ferric oxide", (0.106, 0.038, 0.013), 0.175, 0.39, 0.1, "spun", outer * 2, 0.54
        )
        rng = random.Random(1977)
        profile = [(core, -14), (outer, -14), (outer, 0)]
        r = outer
        while r > core + 1:
            r -= rng.uniform(0.24, 0.87)
            h = rng.gauss(0.0, 0.067)
            if rng.random() < 0.075:
                h += rng.uniform(0.11, 0.24)
            profile.append((r, h))
        profile.append((core, 0))
        self.turn("Edge pack", x, y, z, profile, mat, 0, 512)

    def socket(self, x, y, z):
        self.disc("Bushing", x, y, z + 1.3, 20, 3, self.black, 1)
        self.ring("Jack recess", x, y, z + 3.5, 18.6, 12.5, 3, self.gun, 0.73)
        self.ring("Hex nut", x, y, z + 6, 17.8, 12, 4, self.silver, 0.83, 6)
        self.ring("Phone jack", x, y, z + 7.5, 12.8, 8.6, 6, self.steel, 0.61)
        self.ring("Insulator", x, y, z + 7.8, 11.7, 9.5, 3, self.rubber, 0.53)
        self.ring("Contact", x, y, z + 4, 9.45, 7.35, 3, self.gold, 0.36)
        self.disc("Deep bore", x, y, z + 2, 8, 3, self.dark, 0.68)

    def vent(self, x, y, z, len_, height=5):
        self.box("Louvre bevel", x, y, z + 0.7, len_, height + 1.4, 1.9, self.silver, 0.91)
        self.box("Louvre lip", x, y - 0.48, z + 1, len_ - 0.5, height + 0.3, 2, self.gun, 0.92)
        self.box(
            "Louvre throat", x, y - 0.5, z + 1.22, len_ - 2, height - 1.3, 1.6, self.dark, 0.78
        )
        self.box(
            "Upper return", x, y - height / 2 + 0.3, z + 1.5, len_ - 4, 0.95, 1, self.black, 0.44
        )

    def spindle(self, x, y, z, r=18, tyre=False):
        self.disc("Shoulder", x, y, z + 1, r + 2, 5, self.black, 1.2)
        self.disc("Raised collar", x, y, z + 6, r, 7, self.rubber if tyre else self.gun, 1.8)
        self.ring(
            "Roller", x, y, z + 9, r - 0.7, r * 0.58, 6, self.rubber if tyre else self.steel, 1.34
        )
        self.ring("Bearing", x, y, z + 10, r * 0.63, r * 0.31, 3, self.silver, 0.72)
        self.disc("Capstan", x, y, z + 12, r * 0.48, 5, self.gun, 0.97)
        self.disc("Axis", x, y, z + 13.4, r * 0.29, 4, self.steel, 0.71)
        self.disc("Dimple", x, y, z + 13.7, r * 0.094, 1, self.black, 0.25, 36)

    def shadow_cast(self, obj):
        obj.visible_camera = False
        return obj

    def jewel_light(self, x, y, z, r, glass=None):
        self.disc("Ferrule", x, y, z + 0.38, r + 2.2, 2.4, self.gun, 0.58)
        self.ring("Bright bezel", x, y, z + 1.17, r + 1.75, r + 0.18, 2.8, self.steel, 0.56, 80)
        self.disc("Socket", x, y, z + 1.22, r + 0.25, 3, self.dark, 0.7, 80)
        self.disc("Domed indicator", x, y, z + 2.87, r, 3, glass or self.jewel, 1.42, 80)

    def keycap(self, x, y, w, h, down):
        top = 6 if down else 16
        # The front wall disappears as the key slides into the interlock.
        self.box("Switch well", x, y, 1, w + 4, h + 3, 6, self.dark, 1.3)
        self.box("Skirt", x, y, top - 2, w + 1, h, top + 2, self.gun, 2.5)
        face = h - 11 if down else h - 8
        cy = y + 3 if down else y - 2
        self.box("Piano key", x, cy, top, w - 1, face, 9, self.key, 3.4)
        if not down:
            self.box("Folded edge", x, y + h / 2 - 5, top - 2, w - 4, 8, 6, self.steel, 1.58)
            self.box("Cut face", x, y + h / 2 - 5.5, top - 0.9, w - 6, 4.7, 3, self.gun, 1.4)
            self.box("Toe", x, y + h / 2 - 2.7, top - 1.2, w - 6, 1.33, 3, self.silver, 0.49)
        else:
            self.box("Exposed well", x, y - h / 2 + 2.9, top + 1, w, 6, 4, self.black, 1.47)
        for off in (-1, 1):
            self.box(
                "Finger ridge",
                x + off * (w / 2 - 6.6),
                cy,
                top + 0.42,
                1.15,
                face - 7,
                2,
                self.silver,
                0.38,
            )
        self.jewel_light(x - 39, cy - 7, top, 4.2)
        return cy, top

    def meter_case(self, x, y):
        B = self.box
        # Folded bright lip, soft Bakelite gasket and a deeply raked black
        # inner bevel. The paper and front retainer have separate depth.
        B("VU cut-out", x, y, 1, 392, 264, 5, self.black, 2.4)
        B("Machine edge", x, y, 4, 389, 261, 6, self.steel, 2.89)
        B("Gasket", x, y, 7, 384, 256, 6, self.dark, 2.83)
        B("Housing", x, y, 13, 380, 252, 11, self.charcoal, 5.26)
        B("Inner black lip", x, y, 14, 373, 245, 7, self.black, 3.15)
        for hand in (-1, 1):
            B("VU side chamfer", x + hand * 182, y, 15.8, 6, 235, 5, self.gun, 2.4)
            B(
                "VU top chamfer",
                x,
                y + hand * 118,
                16.1,
                367,
                5,
                5,
                self.gun if hand < 0 else self.steel,
                2.4,
            )
        B("Inner lining", x, y, 16.5, 364, 233, 7, self.dark, 2.7)

    def paper(self, x, y):
        self.box("Stock", x, y, 17, 362, 230, 2, self.stock, 0.88)
        for sign in (-1, 1):
            self.shadow_cast(
                self.box("Case sides", x + sign * 184, y, 34, 9, 235, 18, self.dark, 2)
            )
            self.shadow_cast(self.box("Case top", x, y + sign * 119, 34, 373, 10, 18, self.dark, 2))

    def lens(self, x, y, kind):
        # Continuous double curvature plus the short rolled edge. Receiver
        # ink sits on the paper, entirely behind this convex surface.
        from finishes import link, node

        m = self.material(
            "Bowed mineral glass", (0.001, 0.001, 0.001), 0.18, 0.134, 0.37, "lacquer"
        )
        if kind != "spec":
            t = m.node_tree
            p = t.nodes["Principled BSDF"]
            em = node(t, "Emission")
            if kind == "normal":
                norm = node(t, "VectorMath", operation="MULTIPLY_ADD")
                norm.inputs[1].default_value = (0.5, 0.5, 0.5)
                norm.inputs[2].default_value = (0.5, 0.5, 0.5)
                link(t, p.inputs["Normal"].links[0].from_node, 0, norm, 0)
                link(t, norm, 0, em, 0)
            else:
                link(t, p.inputs["Roughness"].links[0].from_node, 0, em, 0)
            link(t, em, 0, t.nodes["Material Output"], "Surface")
        key = ("glass",)
        if key not in self.cache:
            verts, faces = [], []
            nx, ny = 182, 116
            for i in range(nx + 1):
                u = 2 * i / nx - 1
                for j in range(ny + 1):
                    v = 2 * j / ny - 1
                    z = 10.4 * (1 - u * u) + 3.9 * (1 - v * v) - 2.6 * (u**40 + v**24)
                    verts.append((u * 180, v * 114, z))
                    k = i * (ny + 1) + j
                    if i * j > 0:
                        faces.append((k - ny - 2, k - 1, k, k - ny - 1))
            self.mesh(key, verts, faces, smooth=True)
        return self.obj("Curved glass", self.cache[key], m, x, y, 38)

    def pointer(self, x, y, z, shadow=False):
        mat = self.pin
        if shadow:
            mat = self.material("Silhouette", (0.001, 0.001, 0.001), 0, 0.91, 0, "rubber")
        path = [
            (-3.1, 8),
            (-3.1, -20),
            (-1.42, -48),
            (-1.18, -173),
            (-0.75, -186),
            (0, -188),
            (0.75, -186),
            (1.18, -173),
            (1.42, -48),
            (3.1, -20),
            (3.1, 8),
        ]
        n = len(path)
        vs = [(a, -b, c) for c in (-1, 0) for a, b in path]
        fs = [list(range(n)), list(reversed(range(n, n * 2)))]
        fs.extend((i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n))
        mesh = self.mesh(("knife edge pointer",), vs, fs, 0.145)
        self.obj("Knife edge pointer", mesh, mat, x, y, z)
        self.disc("Counterweight", x, y, z + 0.9, 6.8, 1.5, self.black, 0.65, 64)
        if not shadow:
            self.box("Edge glint", x - 0.89, y - 105, z + 0.27, 0.35, 116, 0.45, self.gun, 0.11)

    def escutcheon(self, x, y):
        # The needle rotates *under* this arched metal bearing cover.
        self.box("Movement foot", x, y + 12, 30, 126, 27, 6, self.black, 2.8)
        self.disc("Movement hood", x, y + 14, 32, 35, 8, self.charcoal, 3.5)
        self.disc("Dust cover", x, y + 9, 33, 25, 4, self.black, 1.6)
        self.disc("Pivot well", x, y, 34, 14, 5, self.gun, 2)
        self.ring("Jewel seat", x, y, 35.2, 11.4, 5.4, 3, self.gold, 0.75)
        self.screw(x, y, 35.3, 6.9, 18, True)
        for sign in [-1, 1]:
            self.screw(x + sign * 49, y + 11, 31, 4.5, sign * 80, True)

    def volume(self, x, y, z, pressed):
        cap = self.concentric("Diamond turned cap", (0.63, 0.634, 0.609), 148, 0.223)
        dep = 4 if pressed else 0
        r = 88 - dep * 0.45
        z -= dep
        self.disc("Collar", x, y, z + 1, r, 8, self.gun, 2, 256)
        self.ring("Inlaid rim", x, y, z + 3, r - 0.9, r - 6, 4, self.silver, 0.9, 256)
        self.fluted(x, y, z + 11, r - 0.5, 15, 11, self.steel, 132, 1.69)
        self.turn(
            "Rolled front edge",
            x,
            y,
            z + 11,
            [(66, -8), (76, -8), (77.6, -3.4), (76, 0), (75.3, 1.3), (66, 1.3)],
            self.silver,
            0.41,
            256,
        )
        self.ring("Shadow line", x, y, z + 12.5, 74.8, 70, 3, self.gun, 0.4, 256)
        self.disc("Turned face", x, y, z + 15, 73.3, 6, cap, 2.3, 320)
        self.ring("Scribe", x, y, z + 15.1, 70.35, 69.66, 0.45, self.steel, 0.12, 256)
        self.box("Position marker bevel", x, y - 60, z + 15.24, 6, 23, 0.87, self.steel, 0.35)
        self.box("Black enamel index", x, y - 60, z + 15.48, 4.1, 23, 0.83, self.black, 0.37)
        self.box("Clear hairline", x, y - 60, z + 15.5, 1.27, 18, 0.52, self.rubber, 0.19)

    def switch(self, x, y, z, state, pressed):
        # Sliding die cast paddle over a black phenolic escutcheon.
        n = (-1, 0, 1)[state]
        cap = x + n * 54
        self.box("Upper gate", x, y, z, 182, 49, 6, self.black, 2.9)
        self.box("Escutcheon", x, y, z + 1.4, 176, 40, 4, self.gun, 1.7)
        self.box("Felt", x, y, z + 2, 166, 30, 5, self.rubber, 2)
        self.box("Switch track", x, y, z + 3, 151, 9, 3, self.dark, 1.37)
        h = z + (7 if pressed else 15)
        self.box("Lever post", cap, y, z + 6, 35, 29, 6, self.steel, 2)
        self.box("Paddle", cap, y, h, 45, 53, 9, self.silver, 3.9)
        self.box(
            "Paddle face",
            cap,
            y + int(pressed) * 2,
            h + 2,
            41,
            49 if not pressed else 43,
            5,
            self.key,
            2.1,
        )
        for j in range(-3, 4):
            self.box(
                "Paddle fluting", cap + j * 4.4, y + 3, h + 2.62, 2.15, 25, 1.8, self.steel, 0.87
            )
        self.box("Index", cap, y - 18, h + 2.6, 8, 3, 1.9, self.black, 0.84)

    def nameglass(self, x, y, z, w, h, material):
        for dep, diff, mat in [
            (1, 0, self.gun),
            (2.6, 2.6, self.silver),
            (4, 6, self.black),
            (6, 10, self.charcoal),
            (7, 14, self.dark),
            (7.4, 17, material),
        ]:
            self.box("Glazing", x, y, z + dep, w - diff, h - diff, 5, mat, 2.25)

    def reflection_rig(self):
        for x, y in ((555, 289), (1624, 914)):
            for offset, power, width, angle, color in [
                ((-219, -90, 980), 2.35e5, 77, 0.38, (1, 0.906, 0.79)),
                ((124, 202, 890), 1.59e5, 64, 1.04, (0.72, 0.87, 1)),
                ((355, -123, 1089), 2.6e5, 110, -0.45, (1, 0.976, 0.89)),
            ]:
                light = bpy.data.lights.new("Studio strip", "AREA")
                light.shape = "RECTANGLE"
                light.size, light.size_y = width, 24
                light.energy = power
                light.color = color
                obj = bpy.data.objects.new(light.name, light)
                self.col.objects.link(obj)
                ox, oy, oz = offset
                obj.location = self.xyz(x + ox, y + oy, oz)
                vec = Vector(self.xyz(x, y, 31)) - obj.location
                obj.rotation_euler = vec.to_track_quat("-Z", "Y").to_euler()
                obj.rotation_euler.rotate_axis("Z", angle)
