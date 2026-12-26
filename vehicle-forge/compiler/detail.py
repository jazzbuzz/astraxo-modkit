# Added by Astra XO Modkit. GPL-3.0-only.
"""Shape-preserving detail for the middle and far tiers.

complex_drawable.parts() calls reduce() when a project carries config["detail"]. Without that key,
or without the native library, the original vertex clustering runs unchanged.
"""
import sys
from pathlib import Path

TIER = {.025: "mid", .08: "base"}


def reduce(settings, grid, node, primitive, points, normals, uv, indices):
    """Indices of the simplified part, or None to fall back to clustering."""
    error = settings.get(TIER.get(grid, ""), 0)
    if not error:
        return indices if settings.get("keep") else None
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.append(root)
    try:
        import numpy as np
        from modkit import mesh
        from modkit.garage.detail import reduce_part
    except ImportError:
        return None
    if mesh.library() is None:
        return None
    error *= settings.get("parts", {}).get(f"{node}:{primitive}", 1)
    coordinates = uv.get("TEXCOORD_0")
    return reduce_part(np.asarray(points, "f4"), np.asarray(normals, "f4"),
                       np.asarray(coordinates, "f4") if coordinates else None,
                       np.asarray(indices, "u4"), error, TIER[grid] == "base").tolist()
