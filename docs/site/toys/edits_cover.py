import math

import sand3d as s3d


def boulder(name, r=40, seed=1):
    points = []
    for i in range(48):
        z = 1 - 2 * (i + 0.5) / 48
        turn = i * math.pi * (3 - math.sqrt(5))
        k = r * (1 + 0.15 * math.sin(3.1 * i + seed) * math.cos(1.7 * i))
        flat = math.sqrt(1 - z * z)
        points.append((k * flat * math.cos(turn), k * flat * math.sin(turn) * 0.85, r * 0.7 * (1 + z)))
    return s3d.hull(name, points)


def covered():
    snowy = s3d.material(boulder("rock"), "rock", color="#6f6c66")
    snow = s3d.material(s3d.cover("snow", snowy, 6), "snow")
    mossy = s3d.material(boulder("stone", seed=4), "rock", color="#7a776e")
    moss = s3d.material(s3d.cover("moss", mossy, 3, direction="-Y", angle=55, seed=2), "moss")
    return s3d.assembly("covered", s3d.group("snowy", snowy, snow),
                        s3d.at(s3d.group("mossy", mossy, moss), x=110, rz=-25))
