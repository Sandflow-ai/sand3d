"""Patterns tile and repeat; a texture's maps say what its patterns say; a GLB carries them at scale."""
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path

import bpy
import numpy as np
import sand3d as s3d
from sand3d import _core, textures, uvs


def gltf(root, colors="material"):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "thing.glb"
        s3d.export(root, path, colors=colors)
        raw = path.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    return json.loads(raw[20:20 + n])


ALL = [("perlin", 4), ("ridged", 6), ("turbulence", (5, 2)), ("cells", 5), ("creases", 12), ("strands", (6, 0.5)),
       ("bubbles", 10), ("stripes", 7.5), ("plates", (8, 12)), ("bricks", (13, 7)), ("scales", (6, 4))]


class Patterns(unittest.TestCase):
    def test_every_pattern_repeats_over_its_tile(self):
        u, v = np.meshgrid(np.linspace(0, 60, 40, endpoint=False), np.linspace(0, 40, 30, endpoint=False))
        for kind, size in ALL:
            spec = s3d.pattern(kind, size, octaves=2, seed=3).spec
            here = textures.evaluate(spec, u, v, [60, 40])
            there = textures.evaluate(spec, u + 60, v - 40, [60, 40])
            self.assertLess(np.abs(here - there).max(), 1e-9, kind)
            self.assertGreater(np.ptp(here), 0.2, kind)
            self.assertLessEqual(np.abs(here).max(), 1 + 1e-9, kind)

    def test_plates_crack_where_cells_meet(self):
        u, v = np.meshgrid(np.linspace(0, 40, 200, endpoint=False), np.linspace(0, 40, 200, endpoint=False))
        values = textures.evaluate(s3d.pattern("plates", 10).spec, u, v, [40, 40])
        self.assertLess(values.min(), 0.01)
        self.assertEqual(values.max(), 1.0)
        cracks = (values < 0.1).mean()
        self.assertTrue(0.03 < cracks < 0.3, cracks)

    def test_scales_overlap_in_rows(self):
        u, v = np.meshgrid(np.linspace(0, 30, 300, endpoint=False), np.linspace(0, 20, 200, endpoint=False))
        values = textures.evaluate(s3d.pattern("scales", (6, 4)).spec, u, v, [30, 20])
        self.assertGreaterEqual(values.min(), 0.0)
        self.assertGreater(values.max(), 0.95)
        rims = (values < 0.15).mean()
        self.assertTrue(0.05 < rims < 0.45, rims)
        # each row overlaps the next: no gap between scales
        self.assertEqual((values == 0).mean(), 0.0)

    def test_steps_cut_flat_tones(self):
        u, v = np.meshgrid(np.linspace(0, 40, 400, endpoint=False), np.zeros(2))
        values = textures.evaluate(s3d.pattern("stripes", 10).steps(-0.5, 0.5).spec, u, v, [40, 40])
        flat = values[np.abs(values - np.round(values * 2) / 2) < 1e-9]
        self.assertEqual(set(np.round(flat, 6)), {0.0, 0.5, 1.0})
        self.assertGreater(flat.size, 0.9 * values.size)            # the edges are a hair wide

    def test_shift_scale_and_turn_keep_the_tile(self):
        u, v = np.meshgrid(np.linspace(0, 60, 30, endpoint=False), np.linspace(0, 40, 20, endpoint=False))
        base = s3d.pattern("perlin", 7, octaves=2, seed=2)
        for moved in (base.shift(3, -2), base.scale(2), base.scale((1, 3)), base.turn(90), base.turn(-90), base.turn(180)):
            here = textures.evaluate(moved.spec, u, v, [60, 40])
            there = textures.evaluate(moved.spec, u + 60, v - 40, [60, 40])
            self.assertLess(np.abs(here - there).max(), 1e-9, moved.spec[0])

    def test_shift_scale_and_turn_move_the_pattern(self):
        x, y = np.meshgrid(np.arange(12.0) + 0.3, np.arange(9.0) + 0.6)
        p = s3d.pattern("perlin", 5, seed=4)
        self.assertLess(np.abs(p.shift(2, 1)(x, y) - p(x - 2, y - 1)).max(), 1e-12)
        self.assertLess(np.abs(p.scale(3)(x, y) - p(x / 3, y / 3)).max(), 1e-12)
        self.assertLess(np.abs(p.turn(90)(x, y) - p(y, -x)).max(), 1e-12)
        stripes = s3d.pattern("stripes", 4).turn(90)(x, y)
        self.assertLess(np.ptp(stripes, axis=1).max(), 1e-12)        # stripes now run along U, vary along V
        self.assertIs(p.turn(360), p)

    def test_bricks_lay_a_running_bond(self):
        u, v = np.meshgrid(np.linspace(0, 80, 400, endpoint=False) + 0.01, np.linspace(0, 40, 200, endpoint=False) + 0.01)
        values = textures.evaluate(s3d.pattern("bricks", (20, 10), density=0.1).spec, u, v, [80, 40])
        joints = values == 0
        self.assertTrue(0.08 < joints.mean() < 0.2, joints.mean())
        self.assertTrue(((values == 0) | ((values >= 0.6) & (values <= 1))).all())
        row = values[30]                                      # one row: a joint every 20
        other = values[80]                                    # the next row: half a brick along
        starts = lambda r: set(np.flatnonzero((r[1:] > 0) & (r[:-1] == 0)) // 50)
        self.assertNotEqual(starts(row), starts(other))

    def test_halftone_follows_the_pattern(self):
        u, v = np.meshgrid(np.linspace(0, 60, 300, endpoint=False), np.linspace(0, 60, 300, endpoint=False))
        for draw in (lambda p: p.halftone(4),):
            light, dark = (textures.evaluate(draw(s3d.pattern("stripes", 1e6) * 0 + level).spec, u, v, [60, 60]).mean()
                           for level in (0.2, 0.8))
            self.assertLess(light, dark)
            self.assertLess(light, 0.5)
        for draw in (lambda p: p.halftone(4),):
            none, full = (textures.evaluate(draw(s3d.pattern("perlin", 5) * 0 + level).spec, u, v, [60, 60])
                          for level in (0, 1))
            self.assertEqual(none.max(), 0.0)                       # 0 draws nothing
            self.assertEqual(full.min(), 1.0)                       # 1 is solid

    def test_dots_come_in_every_size(self):
        u, v = np.meshgrid(np.linspace(0, 80, 640, endpoint=False), np.linspace(0, 80, 640, endpoint=False))
        dots = textures.evaluate(s3d.pattern("dots", 8, density=0.2).spec, u, v, [80, 80]) > 0.5
        self.assertTrue(0.1 < dots.mean() < 0.5, dots.mean())
        widths = [len(r) for row in dots for r in "".join("1" if d else "0" for d in row).split("0") if r]
        self.assertGreater(max(widths), 2.5 * np.median(widths))     # small and large dots alike

    def test_the_seed_sets_the_pattern(self):
        u, v = np.meshgrid(np.arange(20.0), np.arange(20.0))
        a, b, c = (s3d.pattern("perlin", 3, seed=s)(u + 0.3, v + 0.3) for s in (1, 1, 2))
        self.assertTrue((a == b).all())
        self.assertGreater(np.abs(a - c).max(), 0.1)

    def test_they_add_up(self):
        p, q = s3d.pattern("perlin", 5), s3d.pattern("cells", 7)
        x, y = np.meshgrid(np.arange(10) + 0.4, np.arange(10) + 0.7)
        a, b = p(x, y), q(x, y)
        for got, want in ((2 * p + q / 4 - 1, 2 * a + b / 4 - 1), (1 - p, 1 - a), (-p, -a), (abs(p), abs(a)),
                          (p.max(q), np.maximum(a, b)), (p.min(0), np.minimum(a, 0)), (p.clip(0, 0.1), np.clip(a, 0, 0.1))):
            self.assertLess(np.abs(got(x, y) - want).max(), 1e-12)
        self.assertEqual(set(np.unique(s3d.pattern("stripes", 2).levels(-2, -1.5)(x, y))), {1.0})

    def test_a_pattern_displaces(self):
        s3d.empty_scene()
        ob = s3d.displace(s3d.box("b", 40, 40, 2), 3, 5, noise=s3d.pattern("bubbles", 10), direction="+Z", step=2)
        self.assertGreater(max(v.co.z for v in ob.data.vertices), 4.5)

    def test_arguments(self):
        for bad in (lambda: s3d.pattern("marble", 3), lambda: s3d.pattern("perlin", 0), lambda: s3d.pattern("perlin", 3, octaves=0),
                    lambda: s3d.pattern("perlin", 3, density=2), lambda: s3d.pattern("bubbles", 3, density=2),
                    lambda: s3d.texture(tile=10), lambda: s3d.texture(tile=0, height=s3d.pattern("perlin", 1)),
                    lambda: s3d.pattern("perlin", 1).levels(1, 0), lambda: s3d.pattern("perlin", 1).steps(),
                    lambda: s3d.pattern("perlin", 1).steps(0.5, 0.2), lambda: s3d.pattern("perlin", 1).turn(45),
                    lambda: s3d.pattern("perlin", 1).scale(0), lambda: s3d.pattern("perlin", 1).shift(float("inf")),
                    lambda: s3d.pattern("bricks", 5, density=0.6),
                    lambda: s3d.pattern("dots", 5, density=0.8),
                    lambda: s3d.texture(10, height=s3d.pattern("perlin", 1)).variants(0),
                    lambda: s3d.texture(10, height=s3d.pattern("perlin", 1)).variants(3, size=1.5),
                    lambda: s3d.texture(10, height=s3d.pattern("perlin", 1)).hue(float("nan")), lambda: s3d.pattern("perlin", 1).halftone(0),
                    lambda: s3d.pattern("perlin", 1).halftone(-1),
                    lambda: s3d.texture(10, emission=(s3d.pattern("perlin", 1), "#ff0000", 0)),
                    lambda: s3d.texture(10, height=s3d.pattern("perlin", 1)).layer(s3d.pattern("perlin", 1), -1, 1),
                    lambda: s3d.texture(10, height=s3d.pattern("perlin", 1)).bevel(1),
                    lambda: s3d.texture(10, color=(s3d.pattern("perlin", 1), "#000000", "#ffffff"),
                                        tint=(s3d.pattern("perlin", 1), 0.5, 1))):
            self.assertRaises(ValueError, bad)
        for bad in (lambda: s3d.texture(tile=10, height=1), lambda: s3d.texture(tile=10, color="#ffffff"),
                    lambda: s3d.texture(tile=10, roughness=(s3d.pattern("perlin", 1), 0, 2)),
                    lambda: s3d.material(s3d.box("b", 1, 1, 1), "plastic", texture="wood"),
                    lambda: s3d.texture(10, tint=(s3d.pattern("perlin", 1), -1, 1)),
                    lambda: s3d.texture(10, tint=("#ffffff", 1, 2)),
                    lambda: s3d.texture(10, emission=("#ff0000",)),
                    lambda: s3d.texture(10, height=s3d.pattern("perlin", 1)).layer("#000000", 0, 1),
                    lambda: s3d.texture(10, height=s3d.pattern("perlin", 1)).dab("#000000", "#ffffff")):
            self.assertRaises(TypeError, bad)


class Textures(unittest.TestCase):
    def setUp(self):
        s3d.empty_scene()

    def test_maps(self):
        stripes = s3d.pattern("stripes", 10)
        maps = textures.maps(s3d.texture(tile=20, px=64, height=0.5 * stripes, color=(0.5 + 0.5 * stripes, "#000000", "#ffffff"),
                                         roughness=(0.5 + 0.5 * stripes, 0.2, 0.6)).spec)
        self.assertAlmostEqual(maps["color"].max(), 254, delta=2)
        self.assertEqual(maps["roughness"][..., 1].min(), 51)
        n = maps["normal"] / 127.5 - 1
        slope = -n[..., 0] / n[..., 2]
        self.assertAlmostEqual(np.abs(slope).max(), 0.5 * 2 * np.pi / 10, delta=0.02)   # a relief in millimetres
        self.assertLess(np.abs(n[..., 1]).max(), 0.01)

    def test_a_tile_keeps_its_size_on_every_part(self):
        paint = s3d.texture(tile=30, px=32, height=0.1 * s3d.pattern("perlin", 5))
        a, b = s3d.box("a", 50, 50, 50), s3d.at(s3d.box("b", 400, 20, 20), y=200)
        s3d.material([a, b], "plastic", texture=paint)
        for parts in (a, b):
            s3d.unwrap(parts)
            side = json.loads(parts[uvs.REPORT])["side_mm"]
            place = parts.data.materials[0].node_tree.nodes["Tile"]
            self.assertAlmostEqual(place.inputs["Scale"].default_value[0], side / 30, places=4)
        self.assertEqual(len({m.node_tree.nodes["normal"].image.name for p in (a, b) for m in p.data.materials}), 1)

    def test_a_glb_carries_the_maps(self):
        w = s3d.pattern("perlin", 5)
        ob = s3d.material(s3d.box("a", 50, 50, 50), "steel", coat=0.5, texture=s3d.texture(
            tile=25, px=32, height=0.1 * w, color=(w, "#102030", "#405060"), roughness=(w, 0.1, 0.5)))
        j = gltf(s3d.unwrap(ob))
        mat, = j["materials"]
        self.assertIn("normalTexture", mat)
        pbr = mat["pbrMetallicRoughness"]
        self.assertIn("baseColorTexture", pbr)
        self.assertIn("metallicRoughnessTexture", pbr)
        self.assertEqual(pbr.get("metallicFactor", 1), 1)
        self.assertIn("KHR_texture_transform", pbr["baseColorTexture"]["extensions"])
        self.assertNotIn("extras", mat)
        self.assertFalse(any("extras" in x for x in j["images"]))

    def test_the_maps_stay_whatever_colours_the_part(self):
        w = s3d.pattern("cells", 8)
        skin = s3d.texture(tile=32, px=32, height=0.5 * w, roughness=(w, 0.16, 0.6))
        painted = s3d.texture(tile=32, px=32, height=0.5 * w, color=(w, "#102030", "#405060"))
        cases = [({"color": "#a8abb0"}, skin, "material"), ({"color": lambda x, y, z: "#a8abb0"}, skin, "material"),
                 ({"color": "#a8abb0"}, skin, "vertex"), ({"color": lambda x, y, z: "#a8abb0"}, skin, "vertex"),
                 ({}, painted, "vertex")]
        for colour, texture, colors in cases:
            s3d.empty_scene()
            ob = s3d.unwrap(s3d.material(s3d.box("slab", 56, 40, 4), "steel", texture=texture, **colour))
            mat, = gltf(ob, colors)["materials"]
            self.assertIn("normalTexture", mat, (colour, colors))
            if "roughness" in texture.spec:
                self.assertIn("metallicRoughnessTexture", mat["pbrMetallicRoughness"], (colour, colors))
            if "color" in texture.spec:
                self.assertIn("baseColorTexture", mat["pbrMetallicRoughness"], (colour, colors))

    def test_the_mean_colour_reads_the_whole_map(self):
        fine = s3d.texture(tile=16, color=(s3d.pattern("stripes", 1), "#000000", "#ffffff"))   # a 1 mm wave
        grey = int(textures.mean_color(fine.spec)[1:3], 16)
        self.assertLess(abs(grey - 255 / math.pi), 2)        # its values below 0 count as 0: the mean is 1/π

    def test_a_format_without_textures_says_so(self):
        import warnings
        ob = s3d.unwrap(s3d.material(s3d.box("slab", 20, 20, 4), "steel", texture=s3d.texture(
            tile=16, px=32, color=(s3d.pattern("perlin", 4), "#000000", "#ffffff"))))
        with tempfile.TemporaryDirectory() as tmp:
            for suffix, said in ((".obj", True), (".usda", True), (".stl", False), (".glb", False)):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    s3d.export(ob, Path(tmp) / f"slab{suffix}")
                texts = [str(w.message) for w in caught if "textures left out" in str(w.message)]
                self.assertEqual(bool(texts), said, suffix)
                if said:
                    self.assertIn(f"{suffix} does not carry them yet; mean colour instead ('slab')", texts[0])

    def test_a_tint_takes_each_material_s_colour(self):
        rings = s3d.pattern("stripes", 6)
        stone = s3d.texture(tile=24, px=32, tint=(rings, 0.6, 1.0, 1.5))
        red = s3d.unwrap(s3d.material(s3d.box("red", 30, 30, 30), "rock", color="#a03020", texture=stone))
        grey = s3d.unwrap(s3d.at(s3d.material(s3d.box("grey", 30, 30, 30), "rock", color="#808080", texture=stone), x=50))
        from sand3d import materials
        looks = [materials.look(m.data.materials[0][materials.TAG]) for m in (red, grey)]
        self.assertEqual([look["texture"]["color"][1] for look in looks], ["#a03020", "#808080"])
        self.assertNotIn("tint", looks[0]["texture"])
        r, g = textures.maps(looks[0]["texture"])["color"][..., :2].reshape(-1, 2).min(axis=0)
        self.assertGreater(r, g)                                     # darker, still red
        j = gltf(s3d.group("both", red, grey))
        self.assertEqual(sum("baseColorTexture" in m["pbrMetallicRoughness"] for m in j["materials"]), 2)

    def test_a_tint_mixes_its_factors_in_linear_light(self):
        half = s3d.pattern("stripes", 5) * 0 + 0.5                   # halfway between the stops
        tex = s3d.texture(tile=20, px=16, tint=(half, 0.5, 1.5))
        mid = textures.maps(textures.tinted(tex.spec, "#808080"))["color"]
        self.assertEqual(int(mid[..., 0].mean()), 0x80)               # factor 1: the colour itself
        quarter = s3d.texture(tile=20, px=16, tint=(half * 0.5, 0.5, 1.5))   # factor 0.75
        dim = textures.maps(textures.tinted(quarter.spec, "#808080"))["color"]
        linear = ((0x80 / 255 + 0.055) / 1.055) ** 2.4 * 0.75
        self.assertEqual(int(dim[..., 0].mean()), round(255 * (1.055 * linear ** (1 / 2.4) - 0.055)))

    def test_a_tint_needs_a_plain_colour(self):
        tint = s3d.texture(tile=24, px=16, tint=(s3d.pattern("stripes", 6), 0.8, 1.2))
        with self.assertRaises(ValueError):
            s3d.material(s3d.box("b", 9, 9, 9), "plastic", color=lambda x, y, z: (x / 9, 0.5, 0.5), texture=tint)

    def test_a_glb_carries_the_glow(self):
        cracks = s3d.pattern("plates", 8).steps(0.1)
        lava = s3d.texture(tile=24, px=32, color=(cracks, "#ff5010", "#2a2420"), emission=(1 - cracks, "#ff6020", 4))
        j = gltf(s3d.unwrap(s3d.material(s3d.box("lava", 30, 30, 10), "rock", texture=lava)))
        mat, = j["materials"]
        self.assertIn("emissiveTexture", mat)
        self.assertEqual(mat["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"], 4)
        glow = textures.maps(lava.spec)["emission"]
        self.assertEqual(glow[..., 2].max(), 0x20)                # the colour, where it glows
        self.assertEqual(glow.min(), 0)                           # and none on the plates

    def test_layers_work_the_colour(self):
        flat = s3d.texture(tile=20, px=32, color=(s3d.pattern("stripes", 5) * 0, "#808080", "#808080"))
        half = textures.maps(flat.layer(s3d.pattern("stripes", 5) * 0 + 1, 1.0, 0.5).spec)["color"]
        self.assertEqual(int(half[..., 0].mean()), 92)                # half of 0x80's light, back in sRGB
        both = flat.layer(s3d.pattern("stripes", 5) * 0, 0.5, 1).layer(s3d.pattern("stripes", 5) * 0 + 1, 1, 2)
        self.assertEqual(len(both.spec["paint"]), 2)
        self.assertEqual(int(textures.maps(both.spec)["color"][..., 0].mean()), 0x80)
        self.assertNotIn("paint", flat.spec)                           # a layer makes a new texture

    def test_layers_and_dabs_paint_in_the_order_given(self):
        flat = s3d.texture(tile=20, px=16, color=(s3d.pattern("stripes", 5) * 0, "#808080", "#808080"))
        everywhere = s3d.pattern("stripes", 5) * 0 + 1
        dark_dab = flat.dab(everywhere, "#ffffff").layer(everywhere, 0.5, 0.5)
        bright_dab = flat.layer(everywhere, 0.5, 0.5).dab(everywhere, "#ffffff")
        self.assertLess(textures.maps(dark_dab.spec)["color"].max(), 0xff)   # the layer darkened the dab
        self.assertEqual(textures.maps(bright_dab.spec)["color"].min(), 0xff)  # the dab covered the layer

    def test_the_plain_colour_keeps_the_layers_and_dabs(self):
        flat = s3d.texture(tile=20, px=16, color=(s3d.pattern("stripes", 5) * 0, "#808080", "#808080"))
        everywhere = s3d.pattern("stripes", 5) * 0 + 1
        self.assertEqual(textures.mean_color(flat.dab(everywhere, "#204060").spec), "#204060")
        self.assertLess(textures.mean_color(flat.layer(everywhere, 0.5, 0.5).spec), "#808080")

    def test_a_layer_on_a_texture_without_colour_works_the_material_s(self):
        relief = s3d.texture(tile=20, px=16, height=0.1 * s3d.pattern("perlin", 5)).vary(60)
        self.assertEqual(relief.spec["tint"], [0.0, 1.0, 1.0])
        ob = s3d.unwrap(s3d.material(s3d.box("b", 20, 20, 20), "rock", color="#406080", texture=relief))
        from sand3d import materials
        self.assertEqual(materials.look(ob.data.materials[0][materials.TAG])["texture"]["color"][1:], ["#406080"] * 2)

    def test_bevel_lights_the_tops_and_darkens_the_bottoms(self):
        rows = s3d.pattern("stripes", 10).turn(90).steps(0)               # bands along U, 10 apart up V
        tex = s3d.texture(tile=40, px=200, color=(rows, "#606060", "#a0a0a0"))
        plain = textures.maps(tex.spec)["color"][..., 0].astype(int)
        raised = textures.maps(tex.bevel(1.2, 0.5).spec)["color"][..., 0].astype(int)
        change = (raised - plain)[:, 0]                                # one column, up V
        self.assertGreater(change.max(), 20)
        self.assertLess(change.min(), -20)
        self.assertGreater(np.mean(change == 0), 0.5)                  # only along the edges
        lit = np.flatnonzero(change > 0)
        self.assertGreater(plain[lit, 0].mean(), plain[:, 0].mean())   # the light edge is on the band

    def test_vary_and_grain_keep_the_colour_on_the_whole(self):
        tex = s3d.texture(tile=40, px=128, color=(s3d.pattern("stripes", 10) * 0, "#7a6a5a", "#7a6a5a"))
        for worked in (tex.vary(30, 0.2), tex.grain(1.5, 0.1)):
            m = textures.maps(worked.spec)["color"][..., 1].astype(float)
            self.assertGreater(m.std(), 1)
            self.assertLess(abs(m.mean() - 0x6a), 6)

    def test_a_worked_texture_goes_in_the_glb(self):
        stone = s3d.texture(tile=24, px=32, tint=(s3d.pattern("plates", 6).steps(0.1), 0.7, 1.1)).bevel(0.5).grain(0.8)
        j = gltf(s3d.unwrap(s3d.material(s3d.box("b", 30, 30, 30), "rock", color="#8a7a6a", texture=stone)))
        self.assertIn("baseColorTexture", j["materials"][0]["pbrMetallicRoughness"])

    def test_a_dab_lays_its_own_colour(self):
        flat = s3d.texture(tile=20, px=64, color=(s3d.pattern("stripes", 5) * 0, "#204020", "#204020"))
        dotted = flat.dab(s3d.pattern("cells", 5).steps(0.6), "#ff80c0")
        m = textures.maps(dotted.spec)["color"].reshape(-1, 3)
        pink = (m == [0xff, 0x80, 0xc0]).all(axis=1)
        green = (m == [0x20, 0x40, 0x20]).all(axis=1)
        self.assertGreater(pink.mean(), 0.02)
        self.assertGreater(green.mean(), 0.5)
        self.assertNotIn("paint", flat.spec)
        tinted = s3d.texture(tile=20, px=16, height=0.1 * s3d.pattern("perlin", 5)).dab(s3d.pattern("cells", 5), "#ffffff")
        self.assertIn("tint", tinted.spec)

    def test_hue_turns_the_texture_s_own_colours(self):
        tex = s3d.texture(tile=20, px=16, color=(s3d.pattern("perlin", 5), "#ff0000", "#00ff00"))
        tex = tex.dab(s3d.pattern("cells", 5), "#0000ff")
        turned = tex.hue(120)
        self.assertEqual(turned.spec["color"][1:], ["#00ff00", "#0000ff"])
        self.assertEqual(turned.spec["paint"][0][2], "#ff0000")
        self.assertEqual(tex.spec["color"][1], "#ff0000")                 # a new texture
        self.assertEqual(tex.hue(0, saturation=-1).spec["color"][1], "#ffffff")
        tinted = s3d.texture(tile=20, px=16, tint=(s3d.pattern("perlin", 5), 0.8, 1.2))
        self.assertEqual(tinted.hue(90).spec["tint"], tinted.spec["tint"])

    def test_variants_differ_and_repeat(self):
        tex = s3d.texture(tile=24, px=32, color=(s3d.pattern("cells", 6), "#204020", "#80c060"),
                          height=0.1 * s3d.pattern("perlin", 6))
        a, b = tex.variants(4, seed=3), tex.variants(4, seed=3)
        self.assertIs(a[0], tex)
        self.assertEqual([v.spec for v in a], [v.spec for v in b])
        maps = [textures.maps(v.spec)["color"] for v in a]
        for k in range(1, 4):
            self.assertGreater(np.abs(maps[k].astype(int) - maps[0]).mean(), 2)
        u, v = np.meshgrid(np.linspace(0, 24, 20, endpoint=False), np.linspace(0, 24, 20, endpoint=False))
        moved = a[2].spec["color"][0]
        self.assertLess(np.abs(textures.evaluate(moved, u, v, [24, 24]) - textures.evaluate(moved, u + 24, v - 24, [24, 24])).max(), 1e-9)

    def test_without_uvs_the_part_is_plain(self):
        ob = s3d.material(s3d.box("a", 50, 50, 50), "plastic",
                          texture=s3d.texture(tile=25, px=32, color=(s3d.pattern("stripes", 5), "#000000", "#ffffff")))
        self.assertNotIn("images", gltf(ob))


def glb_with_data(root):
    """The JSON of a GLB, and a reader of its float accessors."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "thing.glb"
        s3d.export(root, path)
        raw = path.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    j = json.loads(raw[20:20 + n])
    blob = raw[20 + n + 8:]

    def floats(index):
        acc = j["accessors"][index]
        view = j["bufferViews"][acc["bufferView"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        return np.frombuffer(blob, np.float32, acc["count"] * width, start).reshape(acc["count"], width)
    return j, floats


class Flow(unittest.TestCase):
    def setUp(self):
        s3d.empty_scene()

    def water(self, flow, tile=40):
        tex = s3d.texture(tile, px=16, height=0.2 * s3d.pattern("perlin", 10), flow=flow)
        return s3d.unwrap(s3d.material(s3d.box("water", 100, 100, 2), "water", texture=tex))

    def test_the_loop_closes_on_whole_tiles(self):
        self.assertEqual(textures.loop({"tile": [40, 40], "flow": [0, 10]}), (96, 0, 1))
        self.assertEqual(textures.loop({"tile": [40, 20], "flow": [-10, 10]}), (96, -1, 2))
        self.assertEqual(textures.loop({"tile": [30, 30], "flow": [7, 0.5]}), (1440, 14, 1))

    def test_a_glb_slides_the_texture_over_its_loop(self):
        j, floats = glb_with_data(self.water(10))
        self.assertIn("KHR_animation_pointer", j["extensionsUsed"])
        anim, = j["animations"]
        self.assertTrue(anim["channels"])
        for channel in anim["channels"]:
            pointer = channel["target"]["extensions"]["KHR_animation_pointer"]["pointer"]
            self.assertTrue(pointer.endswith("/extensions/KHR_texture_transform/offset"), pointer)
            sampler = anim["samplers"][channel["sampler"]]
            times, offsets = floats(sampler["input"]), floats(sampler["output"])
            self.assertAlmostEqual(float(times[-1, 0] - times[0, 0]), 4.0, places=3)
            moved = offsets[-1] - offsets[0]
            self.assertAlmostEqual(abs(float(moved[1])), 1.0, places=4)     # one tile along V
            self.assertAlmostEqual(float(moved[0]), 0.0, places=4)

    def test_every_flow_in_a_file_shares_one_loop(self):
        fast = self.water(10)
        slow = s3d.at(s3d.unwrap(s3d.material(s3d.box("slow", 100, 100, 2), "water", texture=s3d.texture(
            60, px=16, height=0.2 * s3d.pattern("perlin", 10), flow=(1, 0)))), x=200)
        j, floats = glb_with_data(s3d.group("both", fast, slow))
        anim, = j["animations"]
        ends = {round(float(floats(s["input"])[-1, 0]), 3) for s in anim["samplers"]}
        self.assertEqual(ends, {60.0})
        self.assertFalse(any(m.node_tree.animation_data for m in bpy.data.materials if m.node_tree))  # put back

    def test_still_textures_export_no_animation(self):
        j, _ = glb_with_data(s3d.unwrap(s3d.material(s3d.box("still", 10, 10, 2), "water", texture=s3d.texture(
            40, px=16, height=0.2 * s3d.pattern("perlin", 10)))))
        self.assertNotIn("animations", j)

    def test_the_same_flow_twice_gives_the_same_file(self):
        a, _ = glb_with_data(self.water((3, 5)))
        s3d.empty_scene()
        b, _ = glb_with_data(self.water((3, 5)))
        self.assertEqual(a["animations"], b["animations"])

    def test_arguments(self):
        for bad in ((0, 0), 0, (1, 2, 3), "fast", (1, float("nan")), True):
            self.assertRaises(ValueError, lambda: s3d.texture(10, height=s3d.pattern("perlin", 1), flow=bad))


if __name__ == "__main__":
    unittest.main()
