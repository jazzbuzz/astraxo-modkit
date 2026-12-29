"""Where every spot of a car lies on its map for dirt, water and damage (Astra XO Modkit, GPL-3.0-only).

The cars of GTA VI are unfolded once more in their second set of picture places (slot 4), like a paper model: hood, roof and trunk in the middle, the two sides folded out beside
them, nose and tail at the ends, the underside below. 6.45 metres are one picture everywhere, and what belongs to the cabin lies on the negative side. The tangent in slot 11 follows
this map, not the first set. Measured on the Phoenix on 29 December 2026: the direction agrees within five degrees on 78 to 99 of 100 triangles of each material.

Without it all of a car sat on one spot of the map: dirt had no pattern, and after a crash the surface tilted to one side as far as the dent reached, to the other side where the
picture of the model is mirrored: a light patch with teeth down the middle of a hood.
"""
import numpy as np

SCALE = .155                    # pictures per metre
EDGE = .35                      # a triangle that a side sees from more than 70 degrees off belongs to another side
LONG = 4.75                     # metres: a longer car gets a smaller scale, so that it fits
MIDDLE, START, END = .378, .2, .92          # the middle line of the top, where its front end lies and its rear end
LEFT, RIGHT, TAIL, NOSE, UNDER, TOP = range(6)


def size(sections):
    """The lowest and the highest corner of the car for the map. Not one flag or tall wing decides, but where nearly all of it is."""
    points = np.concatenate([np.asarray(s[0], float).reshape(-1, 3) for s in sections])
    low, high = np.percentile(points, 1, axis=0), np.percentile(points, 99, axis=0)
    room = np.maximum((high - low) * .04, 1e-3)
    return np.maximum(low - room, points.min(0)), np.minimum(high + room, points.max(0))


def charts(points, ns, ix):
    """Which side of the car each triangle belongs to, by the directions at its corners: they run smoothly over a rounded edge, so the border between two sides is one line.
    Beside a hard edge they may name a side that sees the triangle from its edge only. Then the triangle itself decides."""
    points, tri = np.asarray(points, float).reshape(-1, 3), np.asarray(ix, int).reshape(-1, 3)
    way, flat = np.asarray(ns, float)[tri].sum(1), np.cross(points[tri[:, 1]] - points[tri[:, 0]], points[tri[:, 2]] - points[tri[:, 0]])
    axis, size = np.abs(way).argmax(1), np.linalg.norm(flat, axis=1)
    thin = (np.abs(np.take_along_axis(flat, axis[:, None], 1)[:, 0]) < EDGE * size) & (size > 0)
    way[thin] = flat[thin] * np.where((flat[thin] * way[thin]).sum(1) < 0, -1, 1)[:, None]
    axis[thin] = np.abs(way[thin]).argmax(1)
    return axis * 2 + (np.take_along_axis(way, axis[:, None], 1)[:, 0] > 0)


def spots(points, chart, box):
    """The places of points (right, ahead, up; metres) on the map. box: lowest and highest corner of the car."""
    (left, back, floor), (right, front, roof) = np.asarray(box, float)
    x, y, z = np.asarray(points, float).T
    d = SCALE * min(1., LONG / max(front - back, 1e-6))
    x, half = x - (left + right) / 2, d * (right - left) / 2
    along, down = START + d * (front - y), d * (roof - z)
    u = np.where(chart == NOSE, START - .8 * down, np.where(chart == TAIL, START + d * (front - back) + .3 * down, along))
    v = np.select([chart == LEFT, chart == RIGHT, chart == UNDER], [MIDDLE + half + down, MIDDLE - half - down, .85 - d * x], MIDDLE - d * x)
    return np.clip(np.stack([u, v], 1), 0, 1)


def laid(points, ns, ix, box, inside=False):
    """(for each new corner the old one it copies, the triangles, the places of the corners on the map). A corner on the border between two sides is there twice."""
    tri = np.asarray(ix, int).reshape(-1, 3)
    key, corner = np.unique(tri * 6 + charts(points, ns, tri)[:, None], return_inverse=True)
    origin, chart = key // 6, key % 6
    uv = spots(np.asarray(points, float).reshape(-1, 3)[origin], chart, box)
    return origin, corner.reshape(-1, 3), uv - [1, 0] if inside else uv
