"""How the parts of a car lie in its file (Astra XO Modkit, GPL-3.0-only).

A version of a car consists of groups of parts. The game draws bullet holes, scratches and splashes of paint only on the first parts of each group, 32 as it seems. Its own Phoenix has three groups with
at most 15. Ours had one with all 50 to 180 parts: on a city car the right door was number 36 and stayed clean under fire, on a jeep with many added parts three quarters of all one sees did. Seen in
the game on 29 December 2026: numbers up to 21 took marks, 36 and higher ones never. The same city car in groups of 30, 30 and 25 showed holes and paint on that door, number 7 of the second group.

So a version is cut into groups of at most 30. Before that, parts of one material on one joint become a single part, that is less work for the game, and those one sees most of come first. Glass, lamps
and all that glows keep their order, because the game draws them in layers. Only the panes that break go into the first group: the file knows them by their number, and nobody knows whether the game
counts through all groups. In the Phoenix they are in the first.
"""
import numpy as np

FIRST = 32                              # so many parts of a group take marks: more than 21, fewer than 37, and nothing but a number of 32 bits lies between
GROUP = 30                              # and so many we put into one
CELL, DENSE = .04, 3                    # metres of the spots one looks at, and how many points are tried for each
WAYS = (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (.6, .3, .74), (-.6, .3, .74), (.6, -.3, .74), (-.6, -.3, .74)          # from the sides, ahead, behind, above, and from above the corners
TRIANGLES, CORNERS = 16000, 24000       # the most of a joined part: the cuts for the damage add some, and 16 bits have to count them


def seen(shapes):
    """How much one sees of each (corners, triangles) of a car that stands there whole: the spots where it is the outermost, from all WAYS together."""
    out = np.zeros(len(shapes))
    parts = [np.asarray(points, float).reshape(-1, 3)[np.asarray(faces, np.int64).reshape(-1, 3)] for points, faces in shapes]
    whose = np.repeat(np.arange(len(parts)), [len(p) for p in parts])
    if not len(whose):
        return out
    A = np.concatenate(parts)
    U, V = A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]
    area = np.cumsum(np.linalg.norm(np.cross(U, V), axis=1) / 2)
    if not np.isfinite(area[-1]) or area[-1] <= 0:
        return out
    n = int(area[-1] * DENSE / CELL ** 2) + 1                           # points at equal steps over the whole skin of the car, big triangles get many, small ones share one
    tri = np.minimum(np.searchsorted(area, (np.arange(n) + .5) * area[-1] / n), len(A) - 1)
    u, v = np.arange(n) * .7548776662466927 % 1, np.arange(n) * .5698402909980532 % 1
    flip = u + v > 1
    u, v = np.where(flip, 1 - u, u)[:, None], np.where(flip, 1 - v, v)[:, None]
    P, whose = A[tri, 0] + u * U[tri] + v * V[tri], whose[tri]
    for way in np.array(WAYS, float):
        way /= np.linalg.norm(way)
        side = np.cross(way, (0, 0, 1)) if abs(way[2]) < .9 else np.array((1., 0, 0))
        side /= np.linalg.norm(side)
        cell = np.floor(np.stack([P @ side, P @ np.cross(way, side)], 1) / CELL).astype(np.int64)
        cell -= cell.min(0)
        spot = cell[:, 0] * (cell[:, 1].max() + 1) + cell[:, 1]
        order = np.lexsort((P @ way, spot))
        outer = np.append(spot[order][1:] != spot[order][:-1], True)    # the last of each spot is the one nearest to whoever looks
        out += np.bincount(whose[order[outer]], minlength=len(shapes))
    return out


def plan(items, solid):
    """The parts of the file, each as the numbers of the items (corners, ways, maps, triangles, joint, material) that make it. solid(item): paint or any other plain matter."""
    groups, plain, room, open_ = [], [], [], {}
    for i, item in enumerate(items):
        points, _, maps, faces, joint, material = item
        key, many, corners = (joint, material, tuple(sorted(maps))), len(faces) // 3, len(points)
        firm = bool(solid(item))
        at = open_.get(key) if firm else None
        if at is not None and room[at][0] + many <= TRIANGLES and room[at][1] + corners <= CORNERS:
            groups[at].append(i)
            room[at] = room[at][0] + many, room[at][1] + corners
            continue
        if firm:
            open_[key] = len(groups)
        groups.append([i])
        plain.append(firm)
        room.append((many, corners))
    share = seen([(item[0], item[3]) for item in items])
    share = [sum(share[i] for i in group) if firm else 0 for group, firm in zip(groups, plain)]
    first = [g for g in sorted(range(len(groups)), key=lambda g: -share[g]) if share[g]][:GROUP]
    return [groups[g] for g in first] + [groups[g] for g in range(len(groups)) if g not in set(first)]


def grouped(parts, panes):
    """(the parts in their final order, {window: number of its part}), with all panes in the first group. panes: {window: number} before."""
    glass = sorted(set(panes.values()))
    rest = [i for i in range(len(parts)) if i not in glass]
    head = max(0, GROUP - len(glass))
    order = rest[:head] + glass + rest[head:]
    return [parts[i] for i in order], {window: order.index(i) for window, i in panes.items()}


def arranged(items, order):
    """The items as the parts of a plan."""
    out = []
    for group in order:
        if len(group) == 1:
            out.append(items[group[0]])
            continue
        points, ways, maps, faces = [], [], {k: [] for k in items[group[0]][2]}, []
        for i in group:
            p, n, uv, ix, joint, material = items[i]
            faces.extend(k + len(points) for k in ix)
            points.extend(p)
            ways.extend(n)
            for k, values in uv.items():
                maps[k].extend(values)
        out.append((points, ways, maps, faces, joint, material))
    return out
