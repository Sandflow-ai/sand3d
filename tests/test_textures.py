"""Patterns tile and repeat; a texture's maps say what its patterns say; a GLB carries them at scale."""
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path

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
       ("bubbles", 10), ("stripes", 7.5)]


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
                    lambda: s3d.pattern("perlin", 1).levels(1, 0)):
            self.assertRaises(ValueError, bad)
        for bad in (lambda: s3d.texture(tile=10, height=1), lambda: s3d.texture(tile=10, color="#ffffff"),
                    lambda: s3d.texture(tile=10, roughness=(s3d.pattern("perlin", 1), 0, 2)),
                    lambda: s3d.material(s3d.box("b", 1, 1, 1), "plastic", texture="wood")):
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

    def test_without_uvs_the_part_is_plain(self):
        ob = s3d.material(s3d.box("a", 50, 50, 50), "plastic",
                          texture=s3d.texture(tile=25, px=32, color=(s3d.pattern("stripes", 5), "#000000", "#ffffff")))
        self.assertNotIn("images", gltf(ob))


if __name__ == "__main__":
    unittest.main()
