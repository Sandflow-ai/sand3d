import sand3d as s3d


def strata():
    """One texture, three stones: flat bands (steps) of layers turned to lie across (turn),
    worn as factors on each stone's own colour (tint)."""
    layers = s3d.pattern("stripes", 9).warp(s3d.pattern("perlin", 30, octaves=2), 4).turn(90)
    speckles = s3d.pattern("cells", 3, seed=5).shift(1.5, 0)
    tones = 0.75 * layers.steps(-0.4, 0.3) + 0.25 * speckles.steps(0.7)
    return s3d.texture(60, px=256, tint=(tones, 0.7, 0.9, 1.1, 1.35))


def stones():
    look = strata()
    parts = []
    for colour, frame in zip(("#a5523a", "#7d7f86", "#7a5f9a"), s3d.grid(3, 1, 90)):
        stone = s3d.extrude("stone", s3d.polygon(7, 64), 70)
        s3d.fillet(stone, 4)
        s3d.material(stone, "rock", color=colour, texture=look)
        s3d.unwrap(stone)
        parts.append(s3d.at(stone, on=frame))
    return s3d.assembly("stones", parts)
