import sand3d as s3d


def looks():
    cracks = s3d.pattern("plates", 14, seed=3).warp(s3d.pattern("perlin", 20), 2).steps(0.12)
    shade = 0.5 + 0.5 * s3d.pattern("perlin", 22, octaves=2, seed=4)
    bond = s3d.pattern("bricks", (24, 10), density=0.12, seed=5)
    return {
        "lava": ("rock", s3d.texture(50, px=512, color=(cracks, "#ffb020", "#2a2420"),
                                     emission=(1 - cracks, "#ff6a18", 6))),
        "engraving": ("plastic", s3d.texture(50, px=512, color=(shade.hatch(2.2), "#f2e8d5", "#2a2420"))),
        "halftone": ("plastic", s3d.texture(50, px=512, color=(shade.halftone(3.5), "#f2584a", "#5a1020"))),
        "bricks": ("rock", s3d.texture(50, px=512, color=(bond, "#d8d0c0", "#7a3020", "#b0583a"))),
    }


def effects():
    parts = []
    for (name, (kind, tex)), frame in zip(looks().items(), s3d.grid(2, 2, 85, -85)):
        piece = s3d.box(name, 66, 66, 50) if name == "bricks" else s3d.sphere(name, 66)
        s3d.material(piece, kind, texture=tex)
        s3d.unwrap(piece)
        parts.append(s3d.at(piece, on=frame, z=0 if name == "bricks" else 33))
    return s3d.assembly("effects", parts)
