# The part reducer of Astra XO Modkit, for the far versions of a car. GPL-3.0-only, as part of Vehicle Forge.
# Copyright (C) 2026 JazzBuzz. The same code runs in Astra XO Modkit, whose author also licenses it there under his own terms.
# The native library it drives, astra_mesh.dll, is built from native/astra_mesh.cpp beside it (meshoptimizer, MIT).
"""reduce_part(): indices of a simplified part. library(): astra_mesh.dll, or None (detail.py then falls back to clustering)."""
import ctypes
import functools
import os
from pathlib import Path

import numpy as np

ENGINE = Path(__file__).resolve().parents[1]
PRUNE, PERMISSIVE = 8, 32       # meshoptimizer: small loose bits may go, corners may be joined although their normals differ
CROWD = 40_000_000      # pairs of corners at the same place in one part, about five seconds of work for the simplifier
PAIRS = 2_000_000       # corners compared at a time, for the memory
CRUMB = 2.5                     # from far away a loose piece smaller than this many times the error leaves altogether: the blocks of a tread, bolts, badges


@functools.lru_cache(maxsize=1)
def library():
    """The loaded library, or None. Every caller has a slower path for that case."""
    path = next((p for p in (ENGINE / "bin" / "astra_mesh.dll", ENGINE.parent / "bin" / "astra_mesh.dll") if p.is_file()), ENGINE / "bin" / "astra_mesh.dll")
    if os.name != "nt" or not path.is_file():
        return None
    try:
        dll = ctypes.CDLL(str(path))
        if dll.am_version() != 1:
            return None
    except OSError:
        return None
    p, n, f = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_float
    dll.am_simplify.restype = dll.am_simplify_sloppy.restype = n
    dll.am_simplify.argtypes = [p, p, n, p, n, p, n, p, p, n, f, ctypes.c_uint, ctypes.POINTER(f)]
    dll.am_simplify_sloppy.argtypes = [p, p, n, p, n, n, f, ctypes.POINTER(f)]
    dll.am_decode.argtypes = [ctypes.c_int, ctypes.c_int, p, n, n, ctypes.c_char_p, n]
    dll.am_convert_scene.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, n]
    return dll


def simplify(indices, positions, target, *, normals=None, uvs=None, max_error=1.0, lock=None, options=0):
    """Remove triangles until about `target` indices remain. The result indexes the same vertices.

    Returns (indices, relative error). Without the native library the input comes back unchanged.
    """
    dll = library()
    indices = np.ascontiguousarray(indices, "u4").ravel()
    target = max(3, int(target) // 3 * 3)
    if dll is None or indices.size <= target:
        return indices, 0.0
    points = np.ascontiguousarray(positions, "f4")
    columns, weights = [], []
    if normals is not None:
        columns.append(np.asarray(normals, "f4"))
        weights += [.5] * 3
    if uvs is not None:
        columns.append(np.asarray(uvs, "f4"))
        weights += [.35] * 2
    attributes = np.ascontiguousarray(np.hstack(columns), "f4") if columns else None
    weight = np.asarray(weights, "f4")
    locked = np.ascontiguousarray(lock, "u1") if lock is not None else None
    out = np.empty(indices.size, "u4")
    error = ctypes.c_float()
    count = dll.am_simplify(out.ctypes.data, indices.ctypes.data, indices.size, points.ctypes.data, len(points),
                            attributes.ctypes.data if attributes is not None else None, len(weights),
                            weight.ctypes.data if weights else None,
                            locked.ctypes.data if locked is not None else None, target, max_error, options,
                            ctypes.byref(error))
    return out[:count].copy(), float(error.value)


def corners(positions, uvs):
    """What the simplifier has to know about a part: 2 at every corner where its picture starts anew, because joining across that would
    smear the picture. Whether the part has hard edges everywhere, like a model from a CAD program. And which corners are at the same place.
    No marks at all if thousands of pieces meet at one point, like in a finely cut disc: joining them would take minutes."""
    at = np.ascontiguousarray(positions + 0.0, "<f4").view("V12").ravel()
    _, first, place = np.unique(at, return_index=True, return_inverse=True)
    place = place.reshape(-1)
    lock = np.zeros(len(first), "u1")
    if uvs is not None:
        lock[place[(np.abs(uvs - uvs[first[place]]) > 1e-4).any(1)]] = 2
    return lock[place] if (np.bincount(place) ** 2).sum() < CROWD else None, len(at) > 2 * len(first), place


def reduce_part(positions, normals, uvs, indices, error, far=False, known=None, count=False):
    """Indices of a simplified part. `error` is a distance in the units of `positions`, and loose bits smaller than that go.
    From `far` away, and where every edge is hard, corners may be joined although the light falls on them differently.
    With `count` only the number of indices matters, otherwise the normals have to be turned like the positions, see facing()."""
    if len(indices) < 60 or error <= 0:
        return indices
    extent = float(np.ptp(positions, axis=0).max())
    if extent <= 0:
        return indices
    lock, hard, place = (known or corners(positions, uvs))[:3]
    if far:
        # plan() tries some ten errors on the same part: which piece each triangle belongs to, and how big that is, it works out only once
        if known is not None and len(known) > 3:
            if known[3] is None:
                known[3] = _pieces(positions, indices, place)
            indices = indices if (known[3] >= CRUMB * error).all() else indices.reshape(-1, 3)[known[3] >= CRUMB * error].ravel()
        else:
            indices = _without_crumbs(positions, indices, place, CRUMB * error)
        if len(indices) < 60:
            return indices
    join = (far or hard) and lock is not None
    out, _ = simplify(indices, positions, 3, normals=normals, uvs=uvs, max_error=min(1.0, error / extent), lock=lock if join else None,
                           options=PRUNE | (PERMISSIVE if join else 0))
    return _aim(positions, normals, uvs, out, place) if join and normals is not None and len(out) and not count else out


def _without_crumbs(positions, indices, place, size):
    """Loose pieces smaller than `size` leave."""
    big = _pieces(positions, indices, place) >= size
    return indices if big.all() else indices.reshape(-1, 3)[big].ravel()


def _pieces(positions, indices, place):
    """For every triangle how big the loose piece is that it belongs to: the longest side of the piece's box."""
    t = place[indices.reshape(-1, 3)]
    mark = np.arange(int(place.max()) + 1)
    while True:                                 # every corner takes the smallest number of its piece
        low, new = mark[t].min(1), mark.copy()
        np.minimum.at(new, t.ravel(), np.repeat(low, 3))
        new = new[new]
        if (new == mark).all():
            break
        mark = new
    _, whose = np.unique(mark[t[:, 0]], return_inverse=True)
    whose, p = whose.reshape(-1), positions[indices].reshape(-1, 3, 3)
    low, high = (np.full((int(whose.max()) + 1, 3), v, "f4") for v in (np.inf, -np.inf))
    np.minimum.at(low, whose, p.min(1))
    np.maximum.at(high, whose, p.max(1))
    return (high - low).max(1)[whose]


def _aim(positions, normals, uvs, index, place):
    """A corner that was joined across an edge may have kept the light of the other side, which flashes. Of all corners at its place, with the
    same spot of the picture, every triangle takes the one that faces the way it does itself."""
    t = index.reshape(-1, 3)
    way = np.cross(positions[t[:, 1]] - positions[t[:, 0]], positions[t[:, 2]] - positions[t[:, 0]])
    way *= np.sign((way * normals[t].sum(1)).sum(1))[:, None]           # some models are wound the other way round
    way = np.repeat(way / np.maximum(np.linalg.norm(way, axis=1), 1e-20)[:, None], 3, 0)
    now, out = np.einsum("nc,nc->n", normals[index], way), index.copy()
    order, wrong = np.argsort(place, kind="stable"), np.flatnonzero(now < .98)
    first = np.searchsorted(place[order], np.arange(place.max() + 2))
    pairs = np.cumsum(first[place[index[wrong]] + 1] - first[place[index[wrong]]])
    for at in np.split(wrong, np.searchsorted(pairs, np.arange(PAIRS, pairs[-1] if len(pairs) else 0, PAIRS))):
        if not len(at):
            continue
        here = place[index[at]]
        many = first[here + 1] - first[here]
        mine = np.repeat(np.arange(len(at)), many)
        other = order[np.arange(len(mine)) + np.repeat(first[here] - np.cumsum(many) + many, many)]
        fit = np.nan_to_num(np.einsum("nc,nc->n", normals[other], way[at[mine]]), nan=-2)
        if uvs is not None:
            fit[(np.abs(uvs[other] - uvs[index[at[mine]]]) > 1e-4).any(1)] = -2
        best = np.lexsort((fit, mine))[np.cumsum(many) - 1]
        better = fit[best] > now[at] + .02
        out[at[better]] = other[best][better]
    return out
