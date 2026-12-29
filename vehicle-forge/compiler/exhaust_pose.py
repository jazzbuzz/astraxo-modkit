"""Where the game lets a car breathe out (Astra XO Modkit).

The game's own Phoenix has four joints for its smoke, its flames and its nitrous: `exhaust` to `exhaust_4`, two on each side, 72 cm from the middle and
pointing down and back by 44 degrees. Every car made with Vehicle Forge kept them, so its fire came out beside the car, wherever its pipes were.

A car says in config["exhaust"] where its pipes end: [[x, y, z, the way out as x, y, z], ...], in the metres and axes of its model after it was turned
(x right, y up, z back), like the places of its lamps.
"""
import math

import numpy as np

JOINTS = ("exhaust", "exhaust_2", "exhaust_3", "exhaust_4")         # from left to right
GAME = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)         # x right, y ahead, z up: a row times this


def turn(way):
    """The three axes of a joint that blows along `way`: out of a pipe is backwards for it. A row is an axis."""
    y = -np.asarray(way, float) / np.linalg.norm(way)
    x = np.cross(y, (0, 0, 1)) if abs(y[2]) < .95 else np.array([1., 0, 0])
    x = x - (x @ y) * y
    x /= np.linalg.norm(x)
    return np.array([x, y, np.cross(x, y)])


def targets(placement, rows):
    """{joint: (its place, its axes)} in the game. One pipe gets all four, two get two each, and of more than four the outer ones and two between."""
    if not isinstance(rows, list) or not rows:
        return {}
    a = np.asarray(rows, float)
    if a.ndim != 2 or a.shape[1] != 6 or not np.isfinite(a).all() or (np.linalg.norm(a[:, 3:], axis=1) < 1e-6).any():
        raise ValueError("Invalid exhaust pipes")
    placement = np.asarray(placement, float)
    at = (np.column_stack([a[:, :3], np.ones(len(a))]) @ placement.T)[:, :3] @ GAME
    way = a[:, 3:] @ placement[:3, :3].T @ GAME
    order = np.lexsort((at[:, 1], np.round(at[:, 0], 3)))
    pick = [int(order[math.floor(i * (len(a) - 1) / 3 + .5)]) for i in range(4)]
    return {name: (at[k], turn(way[k])) for name, k in zip(JOINTS, pick)}


def place(fragment, bones, placement, rows):
    """Move and turn the joints in the file. Returns the names of those that were moved."""
    from joint_pose import rotate_leaf, translate
    there = {b["name"] for b in bones}
    found = {name: v for name, v in targets(placement, rows).items() if name in there}
    if not found:
        return []
    translate(fragment, bones, {name: at for name, (at, _) in found.items()})
    for name, (_, axes) in found.items():
        rotate_leaf(fragment, bones, name, axes)
    return sorted(found)
