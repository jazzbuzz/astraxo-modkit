"""The invisible shape of a car: what walls, bullets, other cars and people hit (Astra XO Modkit, GPL-3.0-only).

Every car of Vehicle Forge kept the one of the Phoenix, so a long nose went through a wall and a tall SUV was as low as a Phoenix for bullets.
Here the plain shapes of the body are stretched to the car that is drawn, and to what sticks out of it.

Found on 28 December 2026 in the Phoenix's own file. All three of its files carry the same. The composite of the car (running_gear.py reads it) has
51 shapes, one for each part. Eight are wheels and brake discs (type 8, running_gear.py), three are boxes (type 3), 40 are shapes of triangles (type 4), most closed and convex, the glass open sheets:

    +0x14 radius of a ball around the shape, from +0x40      +0x20 highest corner and the margin, +0x30 lowest corner. Both are the room the corners can
    +0x50 centre of its volume                                    reach: the middle +0xa0, plus and minus 32767 steps of +0x90
    +0x60 how hard it turns for each kilogram (x, y, z), volume   +0x78 the corners pulled in by the margin, as 16 bits like the corners
    +0x88 triangles of 16 bytes: the angle to each neighbour in   +0xb0 the corners, three times 16 bits: middle + steps * size of a step
          steps of 90/127 degrees, a zero, three corners,         +0xc0 for each of eight ways (x, y, z below zero: bits 1, 2, 4) how many corners can be
          three neighbours (0xffff: none)                               the furthest that way, +0xc8 which ones
    +0xd0 how many corners and triangles                          +0xf8 what bends in a crash, only on shapes that dent (below)
    +0xf0 the matters it is made of, 8 bytes each: 0x3056 body metal, 0x3b33 the metal below and of the engine, 0x715e plastic, 0x5dcc and 0x364f glass, 0x245d and 0x6f41 seats.
          The bytes for each triangle in the pieces below say which one. A shape without pieces is all of the first

The shapes of the parts that dent (18 of them: the body's big pieces, hood, trunk, rear bumper, wings, doors and more) carry at +0xf8 a list:
    +0x00 how many corners it keeps, +0x08 those corners as they are before a crash (the shape's own, sometimes a few more), +0x18 the same pulled in
    by the margin, +0x20 a tree of pieces, +0x28 the shape itself. Each group of the tree is (the group above, the piece above) and two pieces of 0x60
    bytes: lowest and highest corner, a list of its corners, its triangles (like the shape's), one byte for each triangle, then the group below it.
    The limits of a piece are exactly those of its corners and its triangles' corners, pulled in, plus the margin: true for all 170 pieces of the Phoenix.

Every shape that is not a wheel, the suspension or the steering is stretched along x, y and z only (a turned one, like a number plate, only moves).
That keeps every list valid: the triangles, their neighbours, the eight lists of furthest corners and the trees stay true, only numbers that are
lengths change, and they are all made new here. check() proves it for a finished file, the Phoenix's own files pass it.

plan() says how big each shape should be: first in the proportions of the Phoenix, then snug.py lays them on what one sees of this car. dev/check_hull.py measures a finished file.
"""
import struct

import numpy as np

HULL, BOX = 4, 3
PANELS = {"bonnet": "bonnet_mesh", "boot": "boot_mesh", "bumper_f": "bumper_f", "bumper_r": "bumper_r", "door_dside_f": "door_dside_f", "door_pside_f": "door_pside_f"}
KEEP = {"axle_r", "steeringcolumn", "steeringwheel"}             # suspension and steering stay where running_gear.py and the seats put them
SLICE = .05                     # metres. The body is measured in slices of this
LONG = .40                      # metres along the car a width or a height has to last to count: a mirror or a badge does not make the car wider
OUT = .05                       # metres an added part has to stick out of the body to get a shape
SILL = .03                      # metres the shape of a door reaches over the lower edge of its window
BACKS = .18                     # metres the rear shell may reach ahead of where the donor's ends: into the backs of the seats, not to the people on them
THIN = .03                      # metres an added part has to be wide both ways across where it sticks out: antennas, flags and hair do not stop a car
REACH = .2, 1.2, .6             # and at most so far the shape follows it: to the sides, ahead and behind, up. The shape of the body grows over its whole height. With the rotor of a helicopter
                                # it was five metres wide, and the car stood at a wall it did not touch: it got dents from that in the game, 29 December 2026
STEP = 32767
MOVE = {"mirror_l", "mirror_r"}            # the Phoenix's left mirror is turned and can only move: the right one does the same, or the car is wider on one side
AROUND = (0, 1, 2, 3, 4, 9, 10, 13)      # the shapes of the donor that together are its body from bumper to bumper and up to the roof


class Hull:
    """One shape of triangles (type 4), at `at` in the memory of the file."""

    def __init__(self, f, at):
        self.f, self.v, self.at = f, f.v, at
        self.count, self.many = struct.unpack_from("<2I", self.v, at + 0xd0)
        if self.v[at + 16] != HULL or not 0 < self.count < 65536 or not 0 < self.many < 65536:
            raise ValueError("Not a shape of triangles")
        self.size, self.middle = self._three(0x90), self._three(0xa0)
        self.margin, = struct.unpack_from("<f", self.v, at + 0x2c)
        self.corners_at, self.pulled_at, self.triangles_at = f.ptr(at + 0xb0), f.ptr(at + 0x78), f.ptr(at + 0x88)
        self.raw = self._shorts(self.corners_at)
        self.pulled_raw = self._shorts(self.pulled_at)
        self.triangles = np.frombuffer(bytes(self.v[self.triangles_at:self.triangles_at + 16 * self.many]), "<u2").reshape(-1, 8).copy()
        self.bends = bool(struct.unpack_from("<Q", self.v, at + 0xf8)[0])
        if self.bends:
            bend = f.ptr(at + 0xf8)
            self.kept, other = struct.unpack_from("<I", self.v, bend)[0], struct.unpack_from("<I", self.v, bend + 0x10)[0]
            self.kept_at, self.kept_pulled_at, self.root = f.ptr(bend + 8), f.ptr(bend + 0x18), f.ptr(bend + 0x20)
            if other != self.kept or self.kept < self.count or f.ptr(bend + 0x28) != at:
                raise ValueError("Unexpected list of what bends")
            self.pieces = list(self._pieces(self.root, 0))

    def _pieces(self, group, depth):
        """The pieces of a shape that dents: a tree, two pieces in each group, each with its limits, its corners, its triangles and maybe a group below it."""
        if depth > 40:
            raise ValueError("The pieces of a shape go round in circles")
        for piece in (group + 0x10, group + 0x70):
            yield piece
            if struct.unpack_from("<Q", self.v, piece + 0x50)[0]:
                below = self.f.ptr(piece + 0x50)
                if (self.f.ptr(below), self.f.ptr(below + 8)) != (group, piece):
                    raise ValueError("A piece of a shape does not know where it hangs")
                yield from self._pieces(below, depth + 1)

    def matters(self):
        """Where the entries of its list of matters are: as many as its triangles use."""
        used = [0]
        for at in self.pieces if self.bends else ():
            first, many = self.f.ptr(at + 0x40), struct.unpack_from("<I", self.v, at + 0x38)[0]
            used.append(max(self.v[first:first + many], default=0))
        return [self.f.ptr(self.at + 0xf0) + 8 * k for k in range(max(used) + 1)]

    def piece(self, at):
        """(lowest, highest, its corners, its triangles as rows of 16 bytes) of one piece."""
        lists = [(self.f.ptr(at + 0x20 + 16 * k), struct.unpack_from("<I", self.v, at + 0x28 + 16 * k)[0]) for k in range(3)]
        (ids_at, n), (rows_at, m) = lists[:2]
        return (np.array(struct.unpack_from("<3f", self.v, at), "f8"), np.array(struct.unpack_from("<3f", self.v, at + 16), "f8"),
                np.frombuffer(bytes(self.v[ids_at:ids_at + 4 * n]), "<u4"), np.frombuffer(bytes(self.v[rows_at:rows_at + 16 * m]), "<u2").reshape(-1, 8), rows_at)

    def kept_pulled(self):
        return np.frombuffer(bytes(self.v[self.kept_pulled_at:self.kept_pulled_at + 6 * self.kept]), "<i2").reshape(-1, 3).astype("f8") * self.size + self.middle

    def limits(self, piece):
        """What the limits of a piece are: its corners and those of its triangles, pulled in, then the margin around them (true for every piece of the Phoenix)."""
        _, _, ids, rows, _ = self.piece(piece)
        p = self.kept_pulled()[np.unique(np.concatenate([ids, (rows[:, 2:5] & 0x7fff).ravel()]))]
        return p.min(0) - self.margin, p.max(0) + self.margin

    def kept_corners(self):
        """The corners of a shape that dents as they are before any crash: the same as the shape's, and sometimes a few more."""
        return np.frombuffer(bytes(self.v[self.kept_at:self.kept_at + 6 * self.kept]), "<i2").reshape(-1, 3).astype("f8") * self.size + self.middle

    def _three(self, field):
        return np.array(struct.unpack_from("<3f", self.v, self.at + field), "f8")

    def _shorts(self, at):
        return np.frombuffer(bytes(self.v[at:at + 6 * self.count]), "<i2").reshape(-1, 3).astype("f8")

    def corners(self):
        return self.raw * self.size + self.middle

    def pulled(self):
        return self.pulled_raw * self.size + self.middle

    def corner_ids(self):
        return self.triangles[:, 2:5].astype(int) & 0x7fff

    def neighbours(self):
        return self.triangles[:, 5:8].astype(int)

    def ways(self):
        """For each of the eight ways the corners that can be furthest that way. A few small shapes have no such lists."""
        if not struct.unpack_from("<Q", self.v, self.at + 0xc0)[0]:
            return []
        counts, lists = struct.unpack_from("<8I", self.v, self.f.ptr(self.at + 0xc0)), self.f.ptr(self.at + 0xc8)
        return [np.frombuffer(bytes(self.v[self.f.ptr(lists + 8 * k):self.f.ptr(lists + 8 * k) + 4 * n]), "<u4") for k, n in enumerate(counts)]


def normals(points, triangles):
    n = np.cross(points[triangles[:, 1]] - points[triangles[:, 0]], points[triangles[:, 2]] - points[triangles[:, 0]])
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]


def angles(n, neighbours):
    """The angle between each triangle and its three neighbours, in the game's steps of 90/127 degrees."""
    ok = neighbours < len(n)
    cos = np.einsum("nd,nkd->nk", n, n[np.where(ok, neighbours, 0)])
    return np.where(ok, np.round(np.degrees(np.arccos(np.clip(cos, -1, 1))) / 90 * 127), 0)


def _turn(v, at, triangles, old, new):
    """The angles between neighbours of a list of triangles, after its corners went from old to new."""
    ids, neighbours = triangles[:, 2:5].astype(int) & 0x7fff, triangles[:, 5:8].astype(int)
    rows = np.ascontiguousarray(triangles, "<u2").view("u1").reshape(-1, 16).copy()
    change = angles(normals(new, ids), neighbours) - angles(normals(old, ids), neighbours)
    rows[:, :3] = np.clip(rows[:, :3] + change, 0, 255).astype("u1")
    v[at:at + rows.nbytes] = rows.tobytes()


def stretch(hull, scale, shift):
    """Stretch a shape in its own axes: every corner p goes to p * scale + shift, scale above zero. Everything that is a length is made new."""
    scale, shift = np.asarray(scale, "f8"), np.asarray(shift, "f8")
    if (scale <= 0).any() or not np.isfinite(np.concatenate([scale, shift])).all():
        raise ValueError("A shape can only be stretched, not turned over")
    v, at = hull.v, hull.at
    old, pulled, ids = hull.corners(), hull.pulled(), hull.corner_ids()
    new = old * scale + shift
    size, middle = hull.size * scale, hull.middle * scale + shift
    # The corners pulled in by the margin keep their distance from every triangle they touch
    n_old, n_new = normals(old, ids), normals(new, ids)
    away = pulled - old
    inner = new + away * scale
    for i in range(len(old)):
        touching = np.flatnonzero((ids == i).any(1))
        if len(touching):           # what the triangles do not decide (a corner on a flat sheet) stays as it was stretched
            inner[i] += np.linalg.lstsq(n_new[touching], n_old[touching] @ away[i] - n_new[touching] @ (away[i] * scale), rcond=None)[0]
    struct.pack_into("<3f", v, at + 0x90, *size)
    struct.pack_into("<3f", v, at + 0xa0, *middle)
    for where, points in ((hull.corners_at, new), (hull.pulled_at, inner)):
        q = np.clip(np.round((points - middle) / size), -STEP, STEP).astype("<i2")
        v[where:where + q.nbytes] = q.tobytes()
    _turn(v, hull.triangles_at, hull.triangles, old, new)
    if hull.bends:          # its own copy of the corners goes along by itself, the pulled ones are the same as the shape's, the pieces get their limits
        q = np.clip(np.round((inner - middle) / size), -STEP, STEP).astype("<i2")
        v[hull.kept_pulled_at:hull.kept_pulled_at + q.nbytes] = q.tobytes()
        before = hull.kept_corners()
        hull.size, hull.middle = size, middle
        for piece in hull.pieces:
            _, _, _, rows, rows_at = hull.piece(piece)
            low, high = hull.limits(piece)
            struct.pack_into("<3f", v, piece, *low)
            struct.pack_into("<4f", v, piece + 16, *high, high[0])
            _turn(v, rows_at, rows, before, before * scale + shift)
    high, low = middle + STEP * size, middle - STEP * size
    struct.pack_into("<3f", v, at + 0x20, *high)
    struct.pack_into("<3f", v, at + 0x30, *low)
    ball = hull._three(0x40) * scale + shift
    radius, = struct.unpack_from("<f", v, at + 0x14)
    spare = max(0., radius - np.linalg.norm(old - hull._three(0x40), axis=1).max() - hull.margin)
    struct.pack_into("<3f", v, at + 0x40, *ball)
    struct.pack_into("<f", v, at + 0x14, float(np.linalg.norm(new - ball, axis=1).max() + hull.margin + spare))
    struct.pack_into("<3f", v, at + 0x50, *(hull._three(0x50) * scale + shift))
    turning = np.array(struct.unpack_from("<4f", v, at + 0x60), "f8")
    spread = (turning[:3].sum() / 2 - turning[:3]) * scale ** 2            # how far the volume reaches along x, y and z, squared
    struct.pack_into("<4f", v, at + 0x60, *(spread.sum() - spread), turning[3] * np.prod(scale))


# ------------------------------------------------------------------ the car

def outline(points):
    """(lowest, highest) corner of a body, measured in slices across it: what does not last LONG along the car, like a mirror or a badge, does not count."""
    p = np.asarray(points, "f8").reshape(-1, 3)
    low, high = p.min(0), p.max(0)
    windows = np.lib.stride_tricks.sliding_window_view
    for axis, along in ((0, 1), (1, 0), (2, 1)):
        k = np.unique(np.floor(p[:, along] / SLICE).astype(int), return_inverse=True)[1].ravel()       # slices without a point are left out
        top, bottom = np.full(k.max() + 1, -np.inf), np.full(k.max() + 1, np.inf)
        np.maximum.at(top, k, p[:, axis])
        np.minimum.at(bottom, k, p[:, axis])
        last = max(1, min(int(round((LONG if along == 1 else LONG * .75) / SLICE)), len(top) // 3))     # a door is too thin across for that
        high[axis], low[axis] = windows(top, last).min(1).max(), windows(bottom, last).max(1).min()
    return low, high


def wheels_bottom(gear):
    from running_gear import CORNERS
    return min(gear.box(gear.wheel[c])[0][2] for c in CORNERS)


def shapes(gear):
    """{shape: the drawn part it follows} for every shape of triangles of a car file that is not a wheel, the suspension or the steering."""
    return {child: PANELS.get(gear.joint[child], "chassis") for child in range(gear.count)
            if gear.v[gear.body[child] + 16] == HULL and gear.joint[child] not in KEEP}


def donor(fragment, bones):
    """What the donor's shapes are, read before anything of the car file changes: hinges move doors and their windows, the wheels move the road.
    {"over": how high its body shapes stand over the road, "around": the corners of its body shapes, "corners": {shape: its corners on the car}}."""
    from running_gear import Gear
    gear = Gear(fragment, bones)
    placed = lambda child: Hull(fragment, gear.body[child]).corners() @ gear.place(child)[0] + gear.place(child)[1]
    around = np.concatenate([placed(c) for c in AROUND])
    return {"over": around[:, 2].min() - wheels_bottom(gear), "around": around, "corners": {child: placed(child) for child in shapes(gear)}}


def plan(shape, gear, before):
    """{shape: (lowest, highest) it should reach on the car}. shape: {"ours": {part: points of this car}, "added": {node: points}} as
    donor_deformation.wrapped measures them, on the car in metres. gear: the car file as it is now. before: donor() of the same file.

    The donor's own shapes around its body are laid over the whole drawn body of this car (body, bumpers, doors, lids, glass and lamps), along each
    axis on its own, and all shapes inside go along. Hood, trunk, doors and bumpers follow their own drawn part when this car has one. Nothing goes
    lower than the donor's body stands over the road, or than this car's body. Then every shape goes to the metal, with shape["see"], the triangles one sees of the car:
    {"body": without added parts, glass and wheels, "added": [of each added part], "glass": of all glass, "round": of the wheels, "seats": how far they are from the donor's} (snug.py)."""
    ours = shape.get("ours") or {}
    every = np.concatenate([np.asarray(q, "f8").reshape(-1, 3) for q in ours.values()]) if ours else np.zeros((0, 3))
    if len(every) < 100:
        return {}
    body = outline(every)
    whole = (before["around"].min(0), before["around"].max(0)), body
    floor = max(wheels_bottom(gear) + before["over"], body[0][2])
    want, parts, panes = {}, shapes(gear), shape.get("panes") or {}
    for child, p in before["corners"].items():
        part = parts[child]
        if len(panes.get(gear.joint[child], ())) > 2:           # the glass of a window lies exactly where the car has it
            q = np.asarray(panes[gear.joint[child]], "f8")
            want[child] = [q.min(0), np.maximum(q.max(0), q.min(0) + .01)]
            continue
        (a, b), (c, d) = ((p.min(0), p.max(0)), outline(ours[part])) if part != "chassis" and len(ours.get(part, ())) > 50 else whole
        glass = panes.get({"door_dside_f": "window_lf", "door_pside_f": "window_rf"}.get(part), ())
        if len(glass) > 2:                  # the frame of a door goes around its window, but its shape is one solid piece: bullets have to get to the glass above it
            d = np.array([d[0], d[1], np.clip(np.min(np.asarray(glass, "f8")[:, 2]) + SILL, c[2] + .2, d[2])])
        size = np.clip((d - c) / np.maximum(b - a, .05), .4, 2.5)
        low, high = (p.min(0) - a) * size + c, (p.max(0) - a) * size + c
        low[2] = max(low[2], floor)
        want[child] = [low, np.maximum(high, low + .01)]
    see = shape.get("see") or {}
    if len(see.get("body", ())):
        import snug
        start = np.round([[*low, *high, *gear.place(child)[1]] for child, (low, high) in sorted(want.items())], 4)
        if (laid := shape.get("laid")) and np.array_equal(laid[0], start):          # all three files of a car carry the same shapes
            return laid[1]
        hulls = {child: Hull(gear.f, gear.body[child]) for child in want}
        moved, cabin = see.get("seats"), None   # the donor's rear shell ends behind the seats, its front one begins ahead of whoever sits there, and its roof is over them
        if moved is not None and {1, 3, 4} <= set(before["corners"]):
            for child in set(snug.SEATS) & set(want):          # the seats' own shapes go with the seats
                want[child] = [before["corners"][child].min(0) + moved, before["corners"][child].max(0) + moved]
            cabin = before["corners"][1][:, 1].max() + BACKS + moved[1], before["corners"][3][:, 1].min() + moved[1], before["corners"][4][:, 2].min() + moved[2]
        seen = snug.count(snug.worn(see["body"], see.get("added", ())), snug.skin(see.get("glass", ())), snug.skin(see.get("round", ())), cabin)
        if set(seen) == set(snug.VIEWS) and all(np.isfinite(side[2]).any() for side in seen.values()):          # a car one can see from all sides
            made = snug.settle(want, {child: p[hulls[child].corner_ids()] for child, p in before["corners"].items()}, seen, {name for name, q in ours.items() if len(q) > 50},
                               {name for name, q in panes.items() if len(q) > 2}, {child: gear.place(child)[1] for child in want}, floor, {child: hull.margin for child, hull in hulls.items()}, cabin).box
            shape["laid"] = start, made
            return made
    for points in (shape.get("added") or {}).values():
        _cover(want, np.asarray(points, "f8").reshape(-1, 3), body, floor)
    return want


def _cover(want, points, body, floor):
    """An added part that sticks out of the body more than OUT gets the nearest shape stretched over it, unless it is thin."""
    for axis, side in ((1, 1), (1, 0), (0, 1), (0, 0), (2, 1)):
        edge = body[side][axis]
        out = points[points[:, axis] > edge + OUT] if side else points[points[:, axis] < edge - OUT]
        if not len(out):
            continue
        across = [k for k in range(3) if k != axis]
        if (out[:, across].max(0) - out[:, across].min(0) < THIN).any():
            continue
        lo, hi = out.min(0), out.max(0)
        order = {(1, 1): (9, 0), (1, 0): (10, 0), (2, 1): (4, 0)}.get((axis, side), (0,))
        for child in order:
            if child not in want:
                continue
            low, high = want[child]
            if all(lo[k] < high[k] and hi[k] > low[k] for k in across):
                if side:
                    high[axis] = max(high[axis], min(hi[axis], edge + REACH[axis]))
                else:
                    low[axis] = min(low[axis], max(lo[axis], edge - REACH[axis]))
                if axis == 2:
                    near = np.asarray(body, "f8")[:, :2] + np.array([[-1], [1]]) * REACH[:2]
                    low[:2], high[:2] = np.minimum(low[:2], np.maximum(lo[:2], near[0])), np.maximum(high[:2], np.minimum(hi[:2], near[1]))
                low[2] = max(low[2], floor)
                break


def fit(fragment, bones, want, laid=False):
    """Stretch the shapes to `want` (plan()), then the box around all of them and their tree. laid: they lie on what one sees of the car (snug.py), so they are of its metal."""
    from running_gear import Gear
    if not want:
        return
    gear = Gear(fragment, bones)
    for child, (low, high) in want.items():
        hull = Hull(fragment, gear.body[child])
        turn, where = gear.place(child)
        p = hull.corners() @ turn + where
        a, b = p.min(0), p.max(0)
        if not np.allclose(turn, np.eye(3), atol=1e-4) or gear.joint[child] in MOVE:     # a turned shape (a number plate) only moves: its middle goes where it should
            move = ((low + high) / 2 - (a + b) / 2) @ np.linalg.inv(turn)
            if np.abs(move).max() > 1e-6:
                stretch(hull, np.ones(3), move)
            continue
        scale = (high - low) / np.maximum(b - a, 1e-4)
        if np.abs(scale - 1).max() < 1e-6 and np.abs(low - a).max() < 1e-6:
            continue
        stretch(hull, scale, low - a * scale + where * scale - where)
    if laid:
        metal(gear)
    gear.settle()


def metal(gear, children=(1, 2, 3, 4)):
    """The shells of the body become body metal all over, like the hood. On the donor they are of underbody metal, seats and carpet in many places. On another car these places lie on its sheet metal, and a
    shot left a smudge there and no hole (seen in the game on 29 December 2026, on the donor's own nose, too)."""
    hood = next(child for child in range(gear.count) if gear.joint[child] == "bonnet")
    what = bytes(gear.v[(at := Hull(gear.f, gear.body[hood]).matters()[0]):at + 8])
    for child in children:
        for at in Hull(gear.f, gear.body[child]).matters():
            gear.v[at:at + 8] = what


# ------------------------------------------------------------------ checking

def check(fragment, bones):
    """What is wrong with the shapes of a car file: [] when every number agrees with every other. The game's own Phoenix passes."""
    from running_gear import Gear
    gear, out = Gear(fragment, bones), []
    v = fragment.v
    for child, at in enumerate(gear.body):
        kind, _, part = struct.unpack_from("<BBH", v, at + 16)
        if part != child:
            out.append(f"{child}: belongs to part {part}")
        high, low = np.array(struct.unpack_from("<3f", v, at + 0x20)), np.array(struct.unpack_from("<3f", v, at + 0x30))
        if not (high >= low).all():
            out.append(f"{child}: its box is upside down")
        if kind != HULL:
            continue
        try:
            hull = Hull(fragment, at)
        except ValueError as error:
            out.append(f"{child}: {error}")
            continue
        p, inner, ids, nb = hull.corners(), hull.pulled(), hull.corner_ids(), hull.neighbours()
        name = f"{child} {gear.joint[child]}"
        if not np.allclose(hull.middle + STEP * hull.size, high, rtol=1e-5, atol=1e-6) or not np.allclose(hull.middle - STEP * hull.size, low, rtol=1e-5, atol=1e-6):
            out.append(f"{name}: its box is not the room of its corners")
        if (hull.size <= 0).any() or hull.margin < 0:
            out.append(f"{name}: no size")
        for what, points in (("corners", p), ("pulled corners", inner)):
            if (points < low - hull.size).any() or (points > high + hull.size).any():
                out.append(f"{name}: {what} outside of its box")
        ball, radius = hull._three(0x40), struct.unpack_from("<f", v, at + 0x14)[0]
        if np.linalg.norm(p - ball, axis=1).max() > radius + 1e-4:
            out.append(f"{name}: a corner outside of its ball")
        centre, turning = hull._three(0x50), np.array(struct.unpack_from("<4f", v, at + 0x60))
        if (centre < low - 1e-4).any() or (centre > high + 1e-4).any() or (turning <= 0).any():
            out.append(f"{name}: no volume or its centre outside")
        if ids.max() >= hull.count or ((nb >= hull.many) & (nb != 0xffff)).any():
            out.append(f"{name}: a triangle points beyond the lists")
            continue
        for t, row in enumerate(nb):
            for k in row[row != 0xffff]:
                if t not in nb[k]:
                    out.append(f"{name}: triangles {t} and {k} disagree about being neighbours")
                    break
        if hull.bends:
            kept, size = hull.kept_corners(), hull.size
            pulled_kept = np.frombuffer(bytes(v[hull.kept_pulled_at:hull.kept_pulled_at + 6 * hull.count]), "<i2").reshape(-1, 3)
            if (np.round((kept[:hull.count] - hull.middle) / size) != hull.raw).any() or (pulled_kept != hull.pulled_raw).any():
                out.append(f"{name}: its own copy of the corners differs from the shape")
            for piece in hull.pieces:
                low_, high_, ids_, rows, _ = hull.piece(piece)
                if (low_ > high_).any() or struct.unpack_from("<f", v, piece + 28)[0] != struct.unpack_from("<f", v, piece + 16)[0]:
                    out.append(f"{name}: piece {piece:#x} has wrong limits")
                elif ids_.max() >= hull.kept or (rows[:, 2:5] & 0x7fff).max() >= hull.kept or ((rows[:, 5:8] >= len(rows)) & (rows[:, 5:8] != 0xffff)).any():
                    out.append(f"{name}: piece {piece:#x} points beyond the corners")
                elif max(np.abs(np.subtract(hull.limits(piece), (low_, high_))).max(1) - size.max()) > 1e-5:
                    out.append(f"{name}: the limits of piece {piece:#x} are not those of its corners")
        ways = hull.ways()
        if any((w >= hull.count).any() for w in ways):
            out.append(f"{name}: a list of furthest corners points beyond the corners")
        edges = {(int(a), int(b)): t for t, row in enumerate(ids) for a, b in zip(row, np.roll(row, -1))}
        if len(edges) != 3 * len(ids):
            out.append(f"{name}: two triangles run the same way along one edge")
        for t, row in enumerate(ids):
            for k in range(3):
                if nb[t, k] != 0xffff and edges.get((int(row[(k + 1) % 3]), int(row[k]))) != nb[t, k]:
                    out.append(f"{name}: triangle {t} does not touch its neighbour {nb[t, k]}")
                    break
    tree = gear.tree
    step, middle = gear._three(tree + 64), gear._three(tree + 32)
    nodes = fragment.ptr(tree + 0x50)
    used, = struct.unpack_from("<I", v, tree + 0x58)
    whole = gear._three(gear.whole + 48), gear._three(gear.whole + 32)
    for i in range(used):
        row = struct.unpack_from("<8H", v, nodes + 16 * i)
        box = np.array(struct.unpack_from("<6h", v, nodes + 16 * i), "f8").reshape(2, 3) * step + middle
        if row[7]:
            lo, hi = gear.box(row[6])
            if (lo < box[0] - step - 1e-3).any() or (hi > box[1] + step + 1e-3).any():         # running_gear.settle() leaves a row that is off by less than a millimetre
                out.append(f"tree row {i}: part {row[6]} sticks out of it")
            if (lo < whole[0] - 1e-3).any() or (hi > whole[1] + 1e-3).any():
                out.append(f"part {row[6]} sticks out of the box around all")
    return out


def surface(fragment, bones, children=None):
    """Points on the shapes of the body on the car, for measuring: the corners of every shape of triangles, placed."""
    from running_gear import Gear
    gear = Gear(fragment, bones)
    out = []
    for child in children if children is not None else range(gear.count):
        if fragment.v[gear.body[child] + 16] == HULL:
            turn, where = gear.place(child)
            out.append(Hull(fragment, gear.body[child]).corners() @ turn + where)
    return np.concatenate(out) if out else np.zeros((0, 3))
