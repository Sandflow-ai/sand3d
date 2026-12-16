---
title: Textures and UVs
order: 7
lead: Detail finer than the faces: grain, pores, fibres, veins, brushed metal. A texture bakes patterns into relief, roughness and colour maps over one tile; unwrap lays the part out so the tile covers the same length everywhere. The geometry stays as it is.
---

## The chain {#chain}

::: example mat_textures
note: Six spheres, six textures. The spheres are smooth: the relief is in the normal maps, and turning the model shows it catch the light.
:::

Build and place the geometry first, and finish every edit. Then give the part a material with a texture, and call `unwrap` last, once, on the whole object: an edit after it leaves the UVs of what it touches behind. Only the GLB carries the maps; OBJ, USDA, IFC and URDF get the texture's mean colour and a warning.

```python
grain = s3d.pattern("perlin", 9, octaves=2)                    # skin grain, 9 mm apart
pores = s3d.pattern("bubbles", 6, density=0.3)                 # small round pits
skin = s3d.texture(36, px=1024, height=0.3 * grain - 0.4 * pores,
                   roughness=(0.5 + 0.5 * grain, 0.35, 0.7))   # duller where the grain is high
purse = s3d.scale(s3d.sphere("purse", 80), (1.4, 1, 0.6))
s3d.material(purse, "leather", texture=skin)
s3d.unwrap(purse)
```

See [texture](reference/materials#texture), [pattern](reference/materials#pattern) and [unwrap](reference/materials#unwrap).

## Choose how to unwrap {#unwrap}

`by="shape"`, the default, suits made things: planes stay as they are, walls and cones unroll, fillets stay on the wall they round. `by="build"` reads what a `wire`, `sweep`, `loft`, `revolve` or `cylinder` made, even after `displace`, `bend` or `twist`: one strip with V along the path and U around it, and flat caps. It is quick on dense meshes, and lengthwise detail (fibres, grain, veins) runs along V.

::: example mat_unwrap_build
note: A bumpy gourd unwrapped with `by="build"`: the dots stay in straight rows from end to end.
:::

One call puts its parts in one atlas at one scale, so a 40 mm tile covers 40 mm of every part.

## Size the tile {#tile}

A tile should hold whole features and be a quarter to half the object, so its repetition does not show. A texel is `tile / px` wide, and a feature under four texels blurs. What the eye can see sets the smallest feature worth drawing: about 1/150 of the object at a normal viewing distance. Finer relief turns into moiré on a screen.

`height` is in program units. Keep it shallow: a dimple about a quarter of its radius deep, grain a fraction of a unit. Steep relief reads as a crater with a hard rim.

## Make it read as one material {#coherence}

Use the same pattern in `height`, `roughness` and `color`, so what is hollow is also darker or duller. A colour ramp, `color=(pattern, "#low", …, "#high")`, replaces the material's colour; `roughness=(pattern, low, high)` replaces its roughness. A colour function still colours each face, and the texture's relief and roughness lie over it.

Patterns add, multiply and mix like numbers. `perlin`, `ridged`, `turbulence`, `cells`, `creases` and `stripes` run from -1 to 1, `strands` and `bubbles` from 0 to 1; in a ramp, values below 0 count as 0. `.levels(low, high)` picks a range out, and `.warp(other, amount)` bends one pattern by another, so cells and veins lose their straight lines.

| Look | Pattern |
|---|---|
| Skin, leather grain | `perlin(9, octaves=2)`, 0.2 to 0.4 units of height |
| Pebbled leather, cracked paint | `cells(1.6, octaves=2).warp(perlin(3), 0.5)` |
| Brushed metal | `perlin((40, 0.25), octaves=2)`, roughness 0.25 to 0.45 |
| Marble veins | `ridged(30, octaves=3).warp(perlin(20, octaves=2), 1.2).levels(0.55, 0.95)` in a colour ramp |
| Paper, kraft, felt | `strands((3, 0.15), density=3)` and a slow `perlin` |
| Wood fibres, stalks | `perlin((2.5, 70), octaves=2)`, long along V |
| Corrugation, ribs | `stripes(pitch)` |

## Verbs used {#verbs}

::: chips pattern texture material unwrap
:::

Next: [Glass and ice](guides/glass) for colour that depends on the depth light travels through a solid.
