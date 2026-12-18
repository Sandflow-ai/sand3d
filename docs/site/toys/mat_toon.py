import math

import sand3d as s3d


def p(kind, size, octaves=1, seed=0, **extra):
    return s3d.pattern(kind, size, octaves=octaves, seed=seed, **extra)


def flat(tile, pattern, *tones, flow=None):
    """A toon texture in its own colours: no relief, flat tones picked by a stepped pattern."""
    return s3d.texture(tile, color=(pattern, *tones), px=256, flow=flow)


def tinted(tile, pattern, *factors):
    """A toon texture in the colour of what wears it: flat tones as factors on that colour."""
    return s3d.texture(tile, tint=(pattern, *factors), px=256)


#: The colour each sample of a tinted look wears here; in a game, the object's own.
COLOURS = {
    "rock": "#77746f", "granite": "#c49c93", "sandstone": "#c98b55", "mossy rock": "#8a8a82",
    "amethyst": "#b27ee8", "quartz": "#e8f4fa", "emerald": "#3ccf86", "citrine": "#ffb347",
    "grass": "#4f8f35", "sand": "#e6c48e", "cactus": "#4f9446", "strata": "#76628a", "snow": "#dfe8f6",
    "canyon floor": "#76628a", "leaves": "#3f7a55", "needles": "#2c5a44", "acacia leaves": "#6f7f34",
    "fir needles": "#25553f", "palm fronds": "#4f7a34", "shrub leaves": "#6f7040",
    "column stone": "#a39d90", "mossy column": "#8f9a78",
    "hard candy": "#d82c3e", "sugar coating": "#e94c82", "chocolate": "#5a3528", "frosting": "#f4b6cc",
    "crumb": "#e8b15c", "waffle": "#e4ac47", "ice cream": "#8ac9a3", "cotton candy": "#ef9dbd",
    "macaron": "#b1e0d7", "paper case": "#a48fc9",
    "mushroom cap": "#5a3fb0", "mushroom stem": "#d9cdea", "morel": "#c99a3d", "lantern bark": "#5b4570",
    "jungle leaves": "#2f7a5c", "moss": "#4f8a3a", "liana": "#7a5a3e", "fig root": "#a8a294",
    "leather": "#7a3328", "pages": "#efdfab", "slate": "#315d91", "wax": "#efe6cf",
}


def woods():
    def grain(seed, wobble):
        streaks = p("perlin", (8, 70), 2, seed).warp(p("perlin", (40, 120), 1, seed + 1), wobble)
        knots = p("cells", 80, seed=seed + 2).steps(0.8)
        return streaks.steps(-0.15, 0.25) - knots
    return {
        "oak": flat((60, 140), grain(1, 8), "#6b4426", "#8f5e33", "#b07a45"),
        "pine": flat((60, 140), grain(5, 5), "#b07a45", "#c99257", "#e0b072"),
        "walnut": flat((60, 140), grain(9, 12), "#3f2618", "#57351f", "#6e4630"),
        "birch": flat((60, 140), grain(13, 3), "#c4a776", "#d8c08f", "#ecd9b0"),
    }


#: How each of a bark's five variants differs from the first: its pattern drawn again from
#: other seeds, a little larger or smaller, and its colours turned (degrees of hue, shares of
#: saturation and of value).
VARIANTS = [(1.0, 0, 0.0, 0.0), (0.9, -4, 0.06, 0.06), (1.12, 5, -0.05, -0.06),
            (0.95, 2, -0.08, 0.03), (1.06, -3, 0.04, -0.04)]


def turned(tones, hue, saturation, value):
    """Colours turned a little: their hue by `hue` degrees, their saturation and value shifted."""
    import colorsys
    out = []
    for tone in tones:
        h, s, v = colorsys.rgb_to_hsv(*(int(tone[k:k + 2], 16) / 255 for k in (1, 3, 5)))
        r, g, b = colorsys.hsv_to_rgb((h + hue / 360) % 1, min(1, max(0, s + saturation)), min(1, max(0, v + value)))
        out.append("#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255)))
    return out


def barks(variant=0):
    """Barks after photographs, each kept to four flat tones: an oak's long ridges, a maritime
    pine's plates, a birch's dashes, a beech's moss, a willow's net of furrows, a palm's fibrous leaf
    bases, an acacia's flaking blocks. `variant`, 0 to 4, draws one of five of each."""
    size, hue, saturation, value = VARIANTS[variant]
    seed = 1000 * variant

    def bark(pattern, *tones):
        return flat((60, 120), pattern.scale(size), *turned(tones, hue, saturation, value))

    # Oak: rough grey-brown blocks, narrow and long, stacked up the trunk, between deep dark
    # furrows running its length, rusty along their edges.
    blocks = p("plates", (6, 22), 1, seed + 1).warp(p("perlin", (14, 50), 2, seed + 2), 1.4)
    furrow = p("ridged", (9, 110), 1, seed + 3).warp(p("perlin", (20, 60), 1, seed + 4), 1.5)
    oak = (furrow.steps(0.62) * (1 - furrow.steps(0.8))) / 3 + blocks.steps(0.14) * (1 - furrow.steps(0.62)) * (
        2 / 3 + p("perlin", (5, 12), 1, seed + 5).steps(0.1) / 3)
    # Maritime pine: long plates up the trunk between dark fissures, on each a skin flaking off
    # over a warmer layer, lighter where freshest.
    flakes = p("perlin", (7, 22), 2, seed + 12).warp(p("perlin", 10, 1, seed + 13), 1.5)
    pine = p("plates", (9, 60), 1, seed + 10).warp(p("perlin", (12, 40), 2, seed + 11), 1.5).steps(0.2) * (
        1 / 3 + flakes.steps(0.1) / 3 + flakes.steps(0.5) / 3)
    # Birch: cream skin, a few short black dashes across it, pink-grey where it peels, rough
    # black patches.
    dashes = p("strands", (12, 1.3), seed=seed + 20, density=1, spread=4).steps(0.3)
    scars = p("perlin", (26, 16), 2, seed + 22).warp(p("perlin", 10, 1, seed + 23), 3).steps(0.5)
    birch = (1 - dashes) * (1 - scars) * (1 - p("perlin", (45, 8), 2, seed + 21).steps(0.4) / 3)
    # Beech: smooth grey mottled in three greys, a rare wrinkle across; moss in soft patches down
    # the trunk, solid at heart, speckled at their edges, with lighter tufts.
    patch = p("perlin", (16, 50), 2, seed + 32).warp(p("perlin", 18, 1, seed + 33), 3)
    moss = patch.steps(0.17).max((patch + 0.35 * p("cells", 2.0, seed=seed + 34)).steps(0.25))
    smooth = (1 - p("strands", (10, 0.8), seed=seed + 31, density=1, spread=4).steps(0.8)) * (
        0.25 + 0.25 * p("perlin", (22, 34), 3, seed + 30).steps(-0.2, 0.25))
    beech = smooth * (1 - moss) + moss * (0.75 + 0.25 * (p("cells", 2.5, seed=seed + 35) + 0.3 * patch).steps(0.75))
    # Willow: a net of deep furrows in long diamonds, grey ridges, specks of lichen.
    willow = p("plates", (8, 36), 1, seed + 40).warp(p("perlin", (10, 30), 2, seed + 41), 1.2).steps(0.16) * (
        1 / 3 + p("perlin", (5, 20), 1, seed + 44).steps(0.0) / 3
        + p("cells", 3, seed=seed + 42).steps(0.8) * p("perlin", 30, 1, seed + 43).steps(0.1) / 3)
    # Palm: wavy bands of old leaf bases up the trunk, fibres hanging down each, a gap under
    # each band; four close browns, so it does not flicker from afar.
    band = p("stripes", 14).turn(90).warp(p("perlin", (30, 12), 2, seed + 50), 3)
    hanging = p("strands", (8, 0.7), seed=seed + 51, density=4, spread=12).turn(90)
    palm = (1 - band.steps(0.55)) * (1 / 3 + band.steps(-0.3) / 3 + hanging.steps(0.25) / 3)
    # Acacia: grey, in small blocks flaking off, dark between them.
    acacia = p("plates", (6, 9), 1, seed + 60).warp(p("perlin", 8, 1, seed + 61), 0.8).steps(0.14) * (
        1 / 3 + p("perlin", (6, 10), 2, seed + 62).steps(-0.1, 0.35) * 2 / 3)
    return {
        "oak bark": bark(oak, "#4a3a2e", "#5f4b3b", "#6e6052", "#82766a"),
        "pine bark": bark(pine, "#2b1910", "#735443", "#9e664c", "#c78a67"),
        "birch bark": bark(birch, "#26221f", "#b8a69a", "#e2d8c4", "#f4efe4"),
        "beech bark": bark(beech, "#5c5f5a", "#868984", "#a2a59f", "#56662f", "#7c8f45"),
        "willow bark": bark(willow, "#4a443c", "#5c554a", "#6e675c", "#848a74"),
        "palm bark": bark(palm, "#4e3826", "#6a4c30", "#7e5e3c", "#94734d"),
        "acacia bark": bark(acacia, "#55504a", "#6a645c", "#7c766c", "#928b80"),
    }


def masses(size, seed):
    """Three soft masses of tone, as a painter blocks a crown or a meadow in: 0, 0.5 and 1."""
    return p("perlin", size, 2, seed).warp(p("perlin", size * 0.6, 1, seed + 1), size * 0.15).steps(-0.2, 0.25)


def dots(spacing, radius, seed):
    """Round dots of every size around `radius`, about `spacing` apart: sand3d's dots."""
    return p("dots", spacing, seed=seed, density=radius / spacing)


def grounds():
    """Ground and desert: grass, sand, cactus skin and the layered rock of cliffs. The ground is
    painted as the crowns are: soft masses of tone and dots of every size; a meadow's grass has
    a few flowers dabbed over it, the sand a scatter of pebbles, the snow its sparkles."""
    ribs = p("perlin", (5, 300), 1, 94).warp(p("perlin", 60, 1, 95), 1)
    spines = p("cells", 6, seed=96)
    strata = p("perlin", (400, 10), 2, 97).warp(p("perlin", 80, 1, 98), 6)
    cracks = p("plates", 22, 1, 101).warp(p("perlin", 30, 1, 102), 2)
    stains = p("perlin", 50, 1, 103)
    return {
        "grass": tinted(80, masses(40, 104) * 2 / 3 + dots(6, 1.1, 105) / 3, 0.8, 0.93, 1.07, 1.24)
        .dab(dots(26, 1.0, 106), "#f6f0c8").dab(dots(34, 1.0, 107), "#e9a8d6").dab(dots(40, 0.9, 108), "#f4cf4a"),
        "sand": tinted(80, 1 / 3 + masses(70, 109) / 3 + dots(9, 0.8, 110) / 3, 0.82, 0.92, 1.0, 1.08),
        "cactus": tinted((60, 120), 0.5 * ribs.steps(0.0) + 0.5 * spines.steps(0.8), 0.59, 0.8, 1.61),
        "strata": tinted(80, strata.steps(-0.2, 0.25), 0.62, 0.93, 1.45),
        "snow": tinted(80, masses(60, 111) * 2 / 3 + dots(7, 0.5, 112) / 3, 0.86, 0.95, 1.03, 1.15),
        "canyon floor": tinted(80, 0.5 * cracks.steps(0.08) + 0.25 * stains.steps(0.2) + 0.25 * masses(50, 113),
                               0.72, 1.0, 1.22),
    }


def foliage():
    """Broad leaves as a painter blocks them in: three masses of tone, light dots of every size
    where they are lit; a blossoming crown with flowers dabbed over it in colours of their own.
    The rest after Eyvind Earle (Sleeping Beauty): a dark crown, large lighter spots on it, and
    small points lighter still inside the spots, shaped by the tree:
    tall ones with strokes for a pine, tiers for a fir, long ones lined for a palm's fronds,
    flat ones in layers for an acacia, small sparse ones for a shrub. Each in the tree's own
    colour: the crown a little darker, the spots as it is, the points lighter."""
    def spotted(spot, points, seed):
        spots = p("bubbles", spot, density=0.9).warp(p("perlin", 10, 1, seed), 1.6).steps(0.45)
        return 0.5 * spots + 0.5 * spots * points

    pine = spotted((11, 26), p("perlin", (1.2, 9), 1, 21).steps(0.35), 23)
    acacia = spotted((26, 10), p("cells", 2.6, seed=31).steps(0.5), 33)
    tier = p("perlin", (300, 9), 1, 41).warp(p("perlin", 30, 1, 42), 2).steps(0.0)
    fir = 0.5 * tier + 0.5 * tier * p("perlin", (1.2, 6), 1, 43).steps(0.4)
    palm = spotted((9, 30), p("perlin", (0.8, 40), 1, 51).steps(0.3), 53)
    shrub = spotted(8, p("cells", 1.6, seed=61).steps(0.45), 63)
    crown = (0.82, 1.0, 1.4)

    painted = masses(24, 81)
    broad = tinted(60, painted * 2 / 3 + dots(4, 1.0, 82) * painted.steps(0.4) / 3, 0.7, 0.92, 1.18, 1.5)
    return {
        "leaves": broad,
        "blossom": broad.dab(dots(10, 1.1, 83), "#fff4f7").dab(dots(13, 0.9, 84), "#c9457a"),
        "needles": tinted(60, pine, *crown),
        "acacia leaves": tinted(60, acacia, *crown),
        "fir needles": tinted(60, fir, *crown),
        "palm fronds": tinted(60, palm, *crown),
        "shrub leaves": tinted(60, shrub, *crown),
    }


def fungi():
    """The lantern wood's night forest, in the colour of what wears it (the game recolours its
    mushrooms one by one): a giant mushroom's cap mottled in soft masses, lighter speckles of
    every size over its lit masses; its stem in fine fibres running up it; a morel's honeycomb
    of dark pits between light ridges; a lantern tree's bark, twisted furrows between long
    blocks."""
    painted = masses(30, 201)
    cap = painted * 2 / 3 + dots(7, 1.4, 202) * painted.steps(0.4) / 3
    fibres = p("perlin", (1.6, 45), 1, 211).warp(p("perlin", (20, 80), 1, 212), 1.5)
    stem = 0.5 * fibres.steps(0.15) + 0.5 * masses(40, 213)
    pits = p("plates", 10, 1, 221).warp(p("perlin", 20, 1, 222), 1.5)
    morel = 1 - pits.steps(0.12, 0.45) / 2 - pits.steps(0.45) / 2
    blocks = p("plates", (7, 26), 1, 231).warp(p("perlin", (14, 50), 2, 232), 1.6)
    furrow = p("ridged", (8, 90), 1, 233).warp(p("perlin", (20, 60), 1, 234), 2.5)
    bark = (furrow.steps(0.6) * (1 - furrow.steps(0.8))) / 3 + blocks.steps(0.14) * (1 - furrow.steps(0.6)) * (
        2 / 3 + p("perlin", (5, 12), 1, 235).steps(0.1) / 3)
    return {
        "mushroom cap": tinted(60, cap, 0.68, 0.92, 1.15, 1.5),
        "mushroom stem": tinted((60, 120), stem, 0.86, 0.97, 1.06, 1.14),
        "morel": tinted(60, morel, 0.5, 0.85, 1.25),
        "lantern bark": tinted((60, 120), bark, 0.5, 0.8, 1.02, 1.3),
    }


def sweets():
    """The candy land, in the colour of what wears it (one look for a whole cake's cream, pink
    or white): hard candy with a broad sheen and fine sparkles; a gumdrop's sugar coating;
    chocolate, soft masses and a glossy streak; piped frosting in swirls; sponge cake and
    gingerbread full of small pores; a cone's waffle grid; a scoop of ice cream, softly dimpled;
    cotton candy in fluffy puffs; a macaron's fine grain; a cupcake's pleated paper case."""
    sheen = p("perlin", (30, 60), 1, 301).steps(0.35)
    sparkles = dots(8, 0.5, 302)
    granules = dots(2.5, 0.9, 303)
    streak = p("perlin", (60, 14), 1, 304).warp(p("perlin", 30, 1, 305), 6).steps(0.45)
    swirl = p("stripes", 10).warp(p("perlin", 20, 1, 306), 6).steps(0.0, 0.5)
    pores = p("bubbles", 3, density=0.7).warp(p("perlin", 6, 1, 315), 1.2).steps(0.5)
    ridge = p("stripes", 14).steps(0.7)
    grid = ridge.max(ridge.turn(90))
    dimples = p("bubbles", 6, density=0.5).warp(p("perlin", 10, 1, 316), 2.5).steps(0.6)
    puffs = p("bubbles", 12, density=0.9).warp(p("perlin", 15, 1, 307), 3).steps(0.4)
    return {
        "hard candy": tinted(60, 1 / 3 + sheen / 3 + sparkles / 3, 0.92, 1.0, 1.12, 1.4),
        "sugar coating": tinted(60, 0.5 * masses(30, 308) + 0.5 * granules, 0.85, 1.0, 1.1, 1.3),
        "chocolate": tinted(60, masses(40, 309) * 2 / 3 + streak / 3, 0.8, 0.95, 1.05, 1.35),
        "frosting": tinted(60, swirl, 0.88, 1.0, 1.08),
        "crumb": tinted(60, (1 - pores) * 2 / 3 + masses(30, 310) / 3, 0.72, 0.92, 1.0, 1.1),
        "waffle": tinted(60, grid, 0.8, 1.2),
        "ice cream": tinted(60, masses(30, 312) * 2 / 3 + (1 - dimples) / 3, 0.85, 1.0, 1.08, 1.15),
        "cotton candy": tinted(60, masses(20, 313) / 2 + puffs / 2, 0.85, 1.0, 1.1, 1.25),
        "macaron": tinted(60, dots(2, 0.6, 314), 0.92, 1.0, 1.06),
        "paper case": tinted(60, p("stripes", 8).steps(0.0), 0.85, 1.1),
    }


def jungle():
    """The jungle, under its roof of leaves. Two barks in their own colours: a kapok's smooth pale
    grey, ringed with thin dark scars, dotted with lenticels, green with algae in patches; a
    rainforest tree's red-brown, shallow fissures running up it, pale lichen in blotches. The rest
    in the colour of what wears it: big glossy leaves, three soft masses with a broad sheen and
    fine pale veins; cushions of moss in tufts; a liana's fibres twisting along it; a strangler
    fig's roots, long smooth strands braided together."""
    mottle = p("perlin", (30, 60), 2, 401).steps(-0.1, 0.3)
    ring = p("stripes", 20).turn(90).warp(p("perlin", (40, 10), 2, 402), 2).steps(0.82)
    lenticels = dots(7, 0.6, 403).steps(0.5)
    algae = p("perlin", (25, 40), 2, 404).warp(p("perlin", 15, 1, 405), 3).steps(0.45)
    kapok = (1 - ring) * ((1 - algae) * (0.25 + 0.25 * mottle + 0.25 * lenticels) + algae)
    fissure = p("ridged", (7, 80), 1, 411).warp(p("perlin", (16, 50), 1, 412), 2).steps(0.7)
    lichen = p("perlin", (18, 22), 2, 413).warp(p("perlin", 12, 1, 414), 2.5).steps(0.55)
    red = (1 - fissure) * ((1 - lichen) * (0.25 + 0.25 * p("perlin", (8, 30), 1, 415).steps(0.0)) + 0.75 * lichen)
    veins = p("ridged", (3, 40), 1, 421).warp(p("perlin", 20, 1, 422), 2).steps(0.86)
    sheen = p("perlin", (20, 40), 1, 423).warp(p("perlin", 14, 1, 424), 3).steps(0.5)
    leaves = 0.5 * masses(26, 425) + 0.25 * sheen + 0.25 * veins
    cushions = p("bubbles", 9, density=0.9).warp(p("perlin", 12, 1, 431), 2).steps(0.4)
    moss = cushions * 2 / 3 + p("cells", 2.2, seed=432).steps(0.6) / 3
    fibres = p("perlin", (1.4, 40), 1, 441).warp(p("perlin", (15, 60), 1, 442), 2).steps(0.1)
    twist = p("stripes", 10).warp(p("perlin", (30, 8), 1, 443), 4).steps(0.3)
    braid = p("perlin", (4, 90), 2, 451).warp(p("perlin", (30, 90), 1, 452), 4).steps(-0.2, 0.3)
    return {
        "kapok bark": flat((60, 120), kapok, "#3d3a35", "#8f8c84", "#a9a69c", "#c4c0b4", "#6f8a4a"),
        "jungle bark": flat((60, 120), red, "#2e1a12", "#6b3b26", "#82492e", "#b3a68c"),
        "jungle leaves": tinted(60, leaves, 0.7, 0.88, 1.05, 1.3, 1.6),
        "moss": tinted(60, moss, 0.7, 0.95, 1.2, 1.4),
        "liana": tinted((60, 120), 0.5 * fibres + 0.5 * twist, 0.7, 0.95, 1.2),
        "fig root": tinted((60, 120), braid * 0.8 + dots(9, 0.5, 453).steps(0.5) * 0.2, 0.72, 0.95, 1.1, 1.3),
    }


def library():
    """The wild library, in the colour of what wears it: a book's leather, soft masses of tone,
    a fine pebbled grain, paler where it is worn and dark creases across it; the pages' edges,
    fine lines of paper; slate tiles in overlapping rows, a dark rim where the next row covers
    each; candle wax, smooth, with runs of wax down it."""
    pebbles = p("cells", 2.5, seed=501).steps(0.55)
    worn = p("perlin", (30, 45), 2, 502).warp(p("perlin", 20, 1, 503), 3).steps(0.35)
    creases = p("creases", 18, 1, 504).steps(0.8)
    leather = (0.4 * masses(28, 505) + 0.3 * (1 - pebbles) + 0.3 * worn) * (1 - 0.7 * creases)
    lines = p("stripes", 1.6).steps(0.55)
    pages = 0.75 * lines + 0.25 * p("perlin", (40, 8), 1, 506).steps(0.2)
    slate = p("scales", (15, 10), seed=507).steps(0.12, 0.6)
    runs = p("strands", (6, 40), seed=508, density=1, spread=4).steps(0.5)
    wax = 0.6 * masses(30, 509) + 0.4 * runs
    return {
        "leather": tinted(60, leather, 0.62, 0.86, 1.0, 1.18),
        "pages": tinted(60, pages, 0.84, 1.04),
        "slate": tinted(60, slate, 0.6, 0.95, 1.15),
        "wax": tinted((40, 80), wax, 0.9, 1.0, 1.08),
    }


def ruins():
    """Masonry for columns and walls: cut blocks with their joints; on the shafts, moss
    running down from the joints."""
    blocks = p("plates", (30, 12), 1, 130)
    wear = p("perlin", 40, 1, 131)
    moss = p("perlin", (12, 60), 2, 132).warp(p("perlin", 30, 1, 133), 3).steps(0.35)
    masonry = 0.5 * blocks.steps(0.1) + 0.25 * wear.steps(0.3)
    return {
        "column stone": tinted(80, masonry, 0.54, 0.99, 1.47),
        "mossy column": tinted(80, masonry * (1 - moss) + 0.25 * moss, 0.46, 1.04, 1.51),
    }


def stones():
    """Rocks in the colour of what wears them: patches, specks, layers and moss, kept soft."""
    blotch = p("perlin", 30, 2, 60)
    dots = p("cells", 7, seed=61)
    layers = p("perlin", (300, 12), 1, 62).warp(p("perlin", 70, 1, 63), 5)
    moss = p("perlin", 40, 2, 64)
    return {
        "rock": tinted(80, blotch.steps(-0.2, 0.3), 0.84, 0.97, 1.19),
        "granite": tinted(40, 1 - 0.5 * dots.steps(0.55) - 0.5 * p("cells", 11, seed=65).steps(0.7),
                          0.8, 1.02, 1.18),
        "sandstone": tinted(80, layers.steps(-0.2, 0.25), 0.83, 0.98, 1.19),
        "mossy rock": tinted(80, 0.5 * blotch.steps(0.0) + 0.5 * moss.steps(0.2), 0.88, 1.04, 1.08),
    }


def crystals():
    """Gems in the colour of what wears them: facets in three flat tones."""
    facets = p("creases", 22, 1, 70).steps(-0.3, 0.45)
    return {
        "amethyst": tinted(40, facets, 0.51, 0.87, 1.62),
        "quartz": tinted(40, facets, 0.86, 1.01, 1.13),
        "emerald": tinted(40, facets, 0.59, 0.96, 1.44),
        "citrine": tinted(40, facets, 0.72, 0.97, 1.31),
    }


def precious():
    """Gold, marble and cut gems in flat tones: the sunken city's ruins and treasure."""
    glints = p("cells", 5, seed=150)
    sheen = p("perlin", (12, 40), 1, 151)
    veins = p("ridged", 80, 2, 152).warp(p("perlin", 50, 2, 153), 10)
    facets = p("creases", 16, 1, 155).steps(-0.25, 0.5)

    def cut(*tones):
        return flat(30, facets, *tones)
    return {
        "gold": flat(40, 0.5 * sheen.steps(-0.1) + 0.5 * glints.steps(0.85),
                     "#b07a1e", "#e0a832", "#ffe27a"),
        "marble": flat(100, 1 - veins.steps(0.75, 0.9), "#8f8c88", "#dcd8d0", "#f8f5ef"),
        "ruby": cut("#a3102a", "#d9264a", "#ff8aa0"),
        "sapphire": cut("#1a3f9e", "#2f62d6", "#8fb2ff"),
        "cut emerald": cut("#15804a", "#2fb86c", "#8af0b8"),
    }


def scales():
    """Scales of every kind and colour in flat tones: fish scales overlapping in rows (a dark rim
    where the next row covers them, a light heart), dragon scales split by cracks, small snake
    scales under bands of markings, a mermaid's changing colour from scale to scale."""
    fish = p("scales", (6, 4), seed=170).steps(0.12, 0.6)
    dragon = p("plates", (8, 6), 1, 171).steps(0.08, 0.45)
    snake = 0.5 * p("scales", (3, 2.2), seed=172).steps(0.15)
    bands = 0.5 * p("perlin", (60, 9), 1, 173).warp(p("perlin", 30, 1, 174), 4).steps(0.15)
    patches = p("perlin", 22, 1, 175).steps(0.0)

    def fish_scales(*tones):
        return flat((30, 40), fish, *tones)

    def dragon_scales(*tones):
        return flat((30, 40), dragon, *tones)

    def snake_scales(*tones):
        return flat((30, 40), snake + bands, *tones)

    mermaid = 0.5 * fish + 0.5 * patches
    return {
        "gold fish scales": fish_scales("#a8641a", "#f0b034", "#ffe49a"),
        "koi scales": fish_scales("#b8321a", "#f2683a", "#ffd2b8"),
        "blue fish scales": fish_scales("#1a4fa8", "#3f8ef0", "#bfe0ff"),
        "red dragon scales": dragon_scales("#3a0808", "#c8281e", "#ff7a4a"),
        "green dragon scales": dragon_scales("#0c2a14", "#3f9a42", "#b8e87a"),
        "black dragon scales": dragon_scales("#08080c", "#2c2c40", "#6a5a98"),
        "green snake scales": snake_scales("#1f4a12", "#4f8a22", "#e8e05a"),
        "coral snake scales": snake_scales("#a81c14", "#1a1414", "#f0c02c"),
        "sand lizard scales": snake_scales("#6e3e1c", "#c27a38", "#f2c47e"),
        "mermaid scales": flat((30, 40), mermaid, "#1f8a9a", "#5ad0c2", "#b07ad8", "#ff9ad0"),
        "pearl scales": fish_scales("#c8c0b8", "#f0ebe4", "#ffffff"),
    }


def waters():
    ripples = p("perlin", 25, 2, 80)
    current = p("perlin", (10, 40), 2, 81)
    crests = p("stripes", 24).warp(p("perlin", (30, 60), 2, 82), 8)
    algae = p("perlin", 30, 2, 83)
    return {
        "pond": flat(60, ripples.steps(0.1, 0.5), "#3f9fb5", "#4fb3c8", "#8fdbe6", flow=(2, 4)),
        "river": flat((40, 120), current.steps(-0.1, 0.45), "#3c95c2", "#56addb", "#eef8fb", flow=30),
        "sea": flat(80, crests.steps(0.1, 0.9), "#236fb0", "#2b7fc4", "#e8f6ff", flow=(16, 0)),
        "swamp": flat(60, algae.steps(0.0, 0.45), "#4a6122", "#5d7a2a", "#86a63a", flow=(1.5, 1)),
    }


def plank(name, k):
    return s3d.fillet(s3d.box(name, 50, 90, 22), 2)


def trunk(name, k):
    return s3d.cylinder(name, 56, 80)


def boulder(name, k):
    points = []
    for i in range(40):
        z = 1 - 2 * (i + 0.5) / 40
        turn = i * math.pi * (3 - math.sqrt(5))
        r = 36 + 6 * math.sin(3.1 * i + k) * math.cos(1.7 * i + 2 * k)
        flat_r = math.sqrt(1 - z * z)
        points.append((r * flat_r * math.cos(turn), r * flat_r * math.sin(turn) * 0.85, 20 * (1 + z)))
    return s3d.hull(name, points)


def crystal(name, k):
    points = []
    for i in range(6):
        a = math.pi / 3 * i
        points.append((16 * math.cos(a), 16 * math.sin(a), 0))
        points.append((18 * math.cos(a), 18 * math.sin(a), 62))
    points.append((2, 1, 92))
    return s3d.hull(name, points)


def ingot(name, k):
    return s3d.hull(name, [(x * w, y * d, z) for z, w, d in ((0, 40, 24), (26, 32, 17))
                           for x in (-1, 1) for y in (-1, 1)])


def gem(name, k):
    """A brilliant cut: a pointed pavilion, a girdle, a crown and its flat table."""
    points = [(0, 0, 0)]
    for i in range(16):
        a = math.pi / 8 * i
        points.append((32 * math.cos(a), 32 * math.sin(a), 26))
        points.append((32 * math.cos(a), 32 * math.sin(a), 29))
    for i in range(8):
        a = math.pi / 4 * i + math.pi / 8
        points.append((19 * math.cos(a), 19 * math.sin(a), 42))
    return s3d.hull(name, points)


def pool(name, k):
    return s3d.box(name, 110, 100, 4)


def cliff(name, k):
    return s3d.box(name, 70, 50, 80)


#: The pieces that wear a look other than their row's shape.
SHAPES = {"mushroom cap": boulder, "morel": boulder, "jungle leaves": boulder, "moss": boulder, "cactus": trunk, "strata": cliff, "column stone": trunk, "mossy column": trunk,
          "gold": ingot, "marble": plank}


def toon():
    pitch, label_size = 140, 11
    rows = [(woods(), plank), (barks(), trunk), (stones(), boulder), (crystals(), crystal),
            (waters(), pool), (grounds(), pool), (foliage(), boulder), (ruins(), trunk),
            (precious(), gem), (scales(), trunk), (fungi(), trunk), (sweets(), boulder), (jungle(), trunk),
            (library(), boulder)]
    columns = max(len(looks) for looks, _ in rows)
    frames = s3d.grid(columns, len(rows), pitch, -pitch)
    parts = []
    for row, (looks, shape) in enumerate(rows):
        for k, (name, tex) in enumerate(looks.items()):
            frame = frames[row * columns + k]
            tile = s3d.box("tile", pitch - 8, pitch - 8, 2)
            s3d.material(tile, "plastic", color="#667481")
            piece = SHAPES.get(name, shape)(name.replace(" ", "_"), k)
            s3d.material(piece, "plastic", color=COLOURS.get(name), roughness=0.9, texture=tex)
            s3d.unwrap(piece)
            label = s3d.extrude("label", s3d.text(name, label_size), 1)
            s3d.material(label, "plastic", color="#ffffff")
            parts.extend([s3d.at(tile, on=frame), s3d.at(piece, on=frame, z=2),
                          s3d.at(label, on=frame, y=-pitch / 2 + 14, z=2)])
    return s3d.assembly("toon", parts)
