"""Physically based surface finishes for the Cycles shop.

Use continuous stage-space UVs so adjacent keys, cheeks and panels cannot
share an identical patch of grain. Spun parts use object-local machining.
"""

import math
from pathlib import Path

import bpy

PBR = Path(__file__).resolve().parents[1] / ".cache" / "pbr"


def node(tree, kind, **props):
    n = tree.nodes.new("ShaderNode" + kind)
    for k, v in props.items():
        setattr(n, k, v)
    return n


def link(tree, start, sock, end, dest):
    tree.links.new(start.outputs[sock], end.inputs[dest])


def bitmap(path, raw=True):
    if not (PBR / path).is_file():
        raise RuntimeError("First run scripts/fetch-materials.sh to populate .cache/pbr/")
    img = bpy.data.images.load(str(PBR / path), check_existing=True)
    if raw:
        img.colorspace_settings.name = "Non-Color"
    return img


# Source response means in linear-light RGB, measured roughness, field width,
# normal strength. Steel stock supplies the rolling marks on warm anodized
# alloy, with reflectance and clear oxide calibrated separately below.
MAPS = {
    "stock": ("Metal009_4K-JPG", (0.288, 0.300, 0.314), 0.467, 2130, 0.36),
    "bright": ("Metal011_2K-JPG", (0.332, 0.357, 0.376), 0.537, 1390, 0.67),
    "spun": ("Metal009_4K-JPG", (0.288, 0.300, 0.314), 0.467, 0, 0.067),
    "fibre": ("Paper001_2K-JPG", (0.91, 0.90, 0.89), 0.63, 674, 0.14),
    "rubber": ("Plastic001_2K-JPG", (0.0044, 0.0103, 0.0194), 0.30, 1643, 0.54),
    "lacquer": ("Smear001_2K-JPG", (0.011, 0.011, 0.011), 0.28, 2027, 0.033),
    "walnut": ("smoked_walnut_veneer", (0.491, 0.319, 0.209), 0.706, 1712, 0.56),
}


class Finishes:
    def material(
        self,
        name,
        rgb,
        metal=0,
        rough=0.4,
        coat=0,
        maps="bright",
        diameter=0,
        anisotropy=0,
        emission=None,
    ):
        prefix, albedo, mean, field, strength = MAPS[maps]
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        t = m.node_tree
        p = t.nodes.get("Principled BSDF")
        p.inputs["Coat Weight"].default_value = coat
        p.inputs["Coat Roughness"].default_value = 0.225
        if emission:
            p.inputs["Emission Color"].default_value = (*emission[0], 1)
            p.inputs["Emission Strength"].default_value = emission[1]
        coords = node(t, "TexCoord")
        space = node(t, "Mapping")
        if maps == "spun":
            # Bend the 4K rolling grain into a single tool path around
            # each spindle. The black cap and bright bearing use a finer
            # radial feed than the flange.
            xy = node(t, "SeparateXYZ")
            link(t, coords, "Object", xy, 0)
            theta = node(t, "Math", operation="ARCTAN2")
            link(t, xy, 1, theta, 0)
            link(t, xy, 0, theta, 1)
            radial = node(t, "VectorMath", operation="MULTIPLY")
            radial.inputs[1].default_value = (1, 1, 0)
            link(t, coords, "Object", radial, 0)
            length = node(t, "VectorMath", operation="LENGTH")
            link(t, radial, 0, length, 0)
            uv = node(t, "CombineXYZ")
            link(t, theta, 0, uv, 0)
            link(t, length, "Value", uv, 1)
            space.inputs["Scale"].default_value = (1 / math.tau, 1 / (diameter * 1.55), 1.0)
            space.inputs["Location"].default_value = (0.5, 0.181 + diameter * 0.00039, 0)
            link(t, uv, 0, space, 0)
        else:
            space.inputs["Scale"].default_value = (1 / field, 1 / field, 1 / field)
            space.inputs["Location"].default_value = (0.5, 0.5, 0)
            if maps == "walnut":
                space.inputs["Rotation"].default_value = (0, 0, math.pi / 2)
                space.inputs["Location"].default_value = (0.527, 0.264, 0)
            elif maps == "stock":
                space.inputs["Scale"].default_value = (1 / field, 1 / 1280, 1 / field)
            link(t, node(t, "NewGeometry"), "Position", space, 0)

        def sample(kind):
            if maps == "walnut":
                chan = {
                    "Color": "diff",
                    "Roughness": "rough",
                    "NormalGL": "nor_gl",
                    "Displacement": "disp",
                }[kind]
                path = f"{prefix}_{chan}_4k.jpg"
            else:
                path = f"{prefix}_{kind}.jpg"
            tex = node(t, "TexImage", image=bitmap(path, kind != "Color"))
            link(t, space, 0, tex, 0)
            return tex

        tint = node(t, "VectorMath", operation="MULTIPLY")
        tint.inputs[1].default_value = tuple(c / s for c, s in zip(rgb, albedo))
        link(t, sample("Color"), 0, tint, 0)
        # The oxide, resin tint or varnish is distinct from the underlying
        # scratched material. Keep the scratch component below the top coat.
        blend = node(t, "MixRGB", blend_type="MIX")
        blend.inputs[0].default_value = {
            "rubber": 0.22,
            "lacquer": 0.035,
            "bright": 0.76,
            "stock": 0.81,
            "spun": 0.56,
        }.get(maps, 1.0)
        blend.inputs[1].default_value = (*rgb, 1)
        link(t, tint, 0, blend, 2)
        # The deep rack traps return light between the front plate, drum
        # and mechanics. Derive the cavity response from traced geometry.
        if maps in ("stock", "bright", "rubber", "fibre", "spun", "walnut"):
            ao = node(t, "AmbientOcclusion", samples=4)
            ao.inputs["Distance"].default_value = 59 if maps == "stock" else 34
            contrast = node(t, "Math", operation="POWER")
            contrast.inputs[1].default_value = 2.1 if maps == "stock" else 1.18
            link(t, ao, "AO", contrast, 0)
            occlude = node(t, "VectorMath", operation="SCALE")
            link(t, blend, 0, occlude, 0)
            link(t, contrast, 0, occlude, "Scale")
            link(t, occlude, 0, p, "Base Color")
        else:
            link(t, blend, 0, p, "Base Color")
        adapt = node(t, "Math", operation="MULTIPLY_ADD")
        gain = {"stock": 0.72, "rubber": 0.42, "lacquer": 0.15, "spun": 0.55}.get(maps, 0.64)
        adapt.inputs[1].default_value = gain
        adapt.inputs[2].default_value = rough - mean * gain
        link(t, sample("Roughness"), 0, adapt, 0)
        link(t, adapt, 0, p, "Roughness")
        if maps in ("stock", "bright", "spun"):
            reflect = node(t, "Math", operation="MULTIPLY")
            reflect.inputs[1].default_value = metal
            link(t, sample("Metalness"), 0, reflect, 0)
            link(t, reflect, 0, p, "Metallic")
        else:
            p.inputs["Metallic"].default_value = metal
        if maps == "spun":
            n = node(t, "Bump")
            n.inputs["Strength"].default_value = 0.68
            n.inputs["Distance"].default_value = strength * min(1.0, diameter / 405)
            link(t, sample("Displacement"), 0, n, "Height")
        else:
            n = node(t, "NormalMap", space="TANGENT")
            n.inputs["Strength"].default_value = strength
            link(t, sample("NormalGL"), 0, n, "Color")
        if maps == "walnut":
            relief = node(t, "Bump")
            relief.inputs["Strength"].default_value = 0.38
            relief.inputs["Distance"].default_value = 0.66
            link(t, sample("Displacement"), 0, relief, "Height")
            link(t, n, 0, relief, "Normal")
            n = relief
        link(t, n, 0, p, "Normal")
        if anisotropy:
            (
                p.inputs.get("Anisotropic") or p.inputs["Anisotropic IOR Level"]
            ).default_value = anisotropy
            if maps == "spun":
                # Per-shading-point tangent avoids interpolation across the
                # long triangles formed by the kidney-shaped punch-outs.
                cross = node(t, "VectorMath", operation="CROSS_PRODUCT")
                cross.inputs[1].default_value = (0, 0, 1)
                link(t, coords, "Object", cross, 0)
                tangent = node(t, "VectorMath", operation="NORMALIZE")
                link(t, cross, 0, tangent, 0)
            else:
                tangent = node(t, "Tangent", direction_type="UV_MAP", axis="Z")
            link(t, tangent, 0, p, "Tangent")
        return m

    def materials(self):
        m = self.material
        self.panel = m(
            "Hairline anodized alloy",
            (0.67, 0.658, 0.61),
            0.903,
            0.325,
            0.13,
            "stock",
            anisotropy=0.43,
        )
        self.key = m(
            "Satin extruded aluminium",
            (0.67, 0.68, 0.67),
            0.86,
            0.294,
            0.11,
            "stock",
            anisotropy=0.32,
        )
        self.reel = m(
            "Turned duralumin", (0.672, 0.681, 0.69), 0.975, 0.245, 0.028, "spun", 504, 0.967
        )
        self.steel = m("Polished nickel", (0.57, 0.59, 0.6), 0.97, 0.172)
        self.silver = m("Bright cut edge", (0.8, 0.794, 0.77), 0.96, 0.218)
        self.gun = m("Oxidized steel", (0.127, 0.135, 0.142), 0.8, 0.305)
        self.charcoal = m("Black enamel", (0.032, 0.036, 0.04), 0.48, 0.34, 0.14, "rubber")
        self.rubber = m("Neoprene", (0.012, 0.013, 0.014), 0.01, 0.59, 0, "rubber")
        self.black = m("Blacked aluminium", (0.012, 0.014, 0.016), 0.45, 0.345)
        self.dark = m("Deep recess", (0.0015, 0.0018, 0.002), 0, 0.87, 0, "rubber")
        self.shiny = m("Piano lacquer", (0.008, 0.009, 0.009), 0.15, 0.21, 0.32, "lacquer")
        self.gold = m("Aged brass", (0.54, 0.30, 0.105), 0.93, 0.29)
        self.wood = m("Oiled smoked walnut", (0.179, 0.047, 0.013), 0.01, 0.39, 0.34, "walnut")
        self.perspex = m("Smoked display lens", (0.004, 0.011, 0.009), 0.20, 0.24, 0.14, "lacquer")
        self.stock = m("Ivory scale stock", (0.62, 0.53, 0.378), 0.015, 0.71, 0, "fibre")
        self.ribbon = m("Mylar edge", (0.041, 0.014, 0.006), 0.32, 0.38, 0.08, "lacquer")
        self.red = m("Ruby lens", (0.295, 0.006, 0.002), 0.14, 0.23, 0.3, "lacquer")
        self.jewel = m("Indicator lens", (0.026, 0.036, 0.028), 0.19, 0.21, 0.23, "lacquer")
        self.pin = m("Blackened pointer", (0.003, 0.002, 0.001), 0.2, 0.38)
        self.glass = m("Faceplate glass", (0.001, 0.001, 0.001), 0.85, 0.15, 0.15, "lacquer")

    def concentric(self, name, color, diameter, rough=0.285):
        return self.material(name, color, 0.93, rough, 0.055, "spun", diameter, 0.79)

    def environment(self, world):
        t = world.node_tree
        sky = t.nodes["Background"]
        env = node(t, "TexEnvironment", image=bitmap("studio_small_09_2k.hdr", False))
        orient = node(t, "Mapping")
        orient.inputs["Rotation"].default_value = (1.27, 0.14, 2.46)
        link(t, node(t, "TexCoord"), "Generated", orient, 0)
        link(t, orient, 0, env, 0)
        link(t, env, 0, sky, 0)
        sky.inputs[1].default_value = 0.072
