# Added by Astra XO Modkit. GPL-3.0-only.
"""Shape-preserving detail for every version of a car but the closest.

complex_drawable.parts() calls reduce() when a project carries config["detail"]. Without that key,
or without the native library, the original vertex clustering runs unchanged.

The file for the middle distance holds two versions, and up to 0.99.3 both were the same. lower() makes the second
one from the first: the same sections in the same order, because the game counts them, each with fewer triangles.
"""
import sys
from pathlib import Path

TIER = {.025: "mid", .08: "base"}
FAR = ("low", "base")           # from there corners may be joined although the light falls on them differently


class Section(tuple):
    """One piece of the car as parts() hands it on, and which part of the model it comes from. whole: a lamp, it keeps its triangles."""
    key, whole = "", False


def section(values, node, primitive, whole=False):
    out = Section(values)
    out.key, out.whole = f"{node}:{primitive}", bool(whole)
    return out


def _allowed(settings, tier, key):
    own = settings.get("own", {}).get(key)
    if own:
        return own.get(tier, 0)
    share = settings.get("parts", {}).get(key, 1)
    error = settings.get(tier, 0) * (max(share, 1) if tier in FAR else share)           # wheels and lamps are finer than the car only as long as somebody is near
    return min(error, settings.get("most", {}).get(tier, error))


def _simplifier():
    """The part reducer of Astra XO Modkit (astra_reduce.py beside this file), when its native library is here."""
    from astra_reduce import library, reduce_part
    return reduce_part if library() is not None else None


def _reduced(points, normals, uv, indices, error, tier):
    import numpy as np
    work = _simplifier()
    if work is None:
        return None
    coordinates = uv.get("TEXCOORD_0")
    return work(np.asarray(points, "f4"), np.asarray(normals, "f4"), np.asarray(coordinates, "f4") if coordinates else None,
                np.asarray(indices, "u4"), error, tier in FAR).tolist()


def reduce(settings, grid, node, primitive, points, normals, uv, indices):
    """Indices of the simplified part, or None to fall back to clustering. A part may lose more than the car or less, `parts` says how many times as
    much, `most` where that ends. Or it has an error of its own, `own` says it in metres: {"mid": .01, "base": .05}. Versions before the gadgets don't know that word."""
    tier = TIER.get(grid, "")
    error = _allowed(settings, tier, f"{node}:{primitive}")
    if not error:
        return indices if settings.get("keep") else None
    return _reduced(points, normals, uv, indices, error, tier)


def lower(items, settings, glass=lambda slot: False):
    """The second version for the middle distance. No section may end up empty, and windows and lamps stay as they are: both are known by their shape."""
    for item in items:
        points, normals, uv, indices, bone, slot = item
        error = 0 if getattr(item, "whole", False) or len(indices) < 60 or glass(slot) else _allowed(settings, "low", getattr(item, "key", ""))
        small = _reduced(points, normals, uv, indices, error, "low") if error else None
        if small is None or len(small) >= .97 * len(indices):
            yield item
            continue
        if len(small) < 3:
            small = _biggest(points, indices)
        used = list(dict.fromkeys(small))
        local = {old: new for new, old in enumerate(used)}
        yield ([points[i] for i in used], [normals[i] for i in used], {k: [v[i] for i in used] for k, v in uv.items()}, [local[i] for i in small], bone, slot)


def _biggest(points, indices):
    """The one triangle that is seen best."""
    import numpy as np
    p, t = np.asarray(points, "f8"), np.asarray(indices).reshape(-1, 3)
    area = np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1)
    return t[int(area.argmax())].tolist()
