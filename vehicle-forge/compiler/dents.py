"""Where every corner of a car lies in the cage the game bends when it hits something (Astra XO Modkit, GPL-3.0-only).

GTA VI has a cage of boxes around a car. A crash moves the corners of these boxes, and everything inside goes along. Slot 17 of a vertex says
where it is: the number of its box in the first 16 bits, then three times 16 bits, how far it lies between the two sides of the box in each
direction. With these four the eight corners of the box give back the place of every free vertex of the Phoenix to a hundredth of a millimetre,
that is how the boxes are found here. 0x8000 and more is a joint: such a part keeps its shape.

Vehicle Forge gives a vertex the values of the nearest vertex of the donor. Then all vertices that share one move together, and a dent tears into
steps. With values of their own they follow the cage smoothly, however fine the car is.

The cage itself lies in the file with the physics of the car, as a plain list of points and of boxes with eight points each (found on 28 December 2026). So it is
wrapped around every car (Wrap). A hood that lay 5 to 12 cm above the cage of the Phoenix got a step of 3 cm down its middle after a crash: what is outside of a box
turns with it, and two boxes turn differently.
"""
import itertools
import struct

import numpy as np

RIGID = 0x8000
SIDES = np.array(list(itertools.product((0, 1), repeat=3)))         # which side of the box in each direction, for each of its eight corners
BODY = range(30)                # five slices from the back to the front, each with right, middle and left, each of them low and high
TOLERANCE = 5e-4                # metres. A box that does not give back its vertices this well is not one


def weights(t):
    """How much of each corner of its box a vertex takes."""
    return np.prod(np.where(SIDES[None], t[:, None], 1 - t[:, None]), 2)


def unpack(values):
    """Number of the box, and the place in it from 0 to 1."""
    v = np.asarray(values, "<u8")
    return (v & np.uint64(0xffff)).astype(int), np.stack([(v >> np.uint64(s) & np.uint64(0xffff)).astype(float) / 65535 for s in (16, 32, 48)], 1)


def pack(box, t):
    q = np.round(np.clip(t, 0, 1) * 65535).astype("<u8")
    return np.asarray(box, "<u8") | q[:, 0] << np.uint64(16) | q[:, 1] << np.uint64(32) | q[:, 2] << np.uint64(48)


def boxes(points, values):
    """{number: its eight corners} of all boxes that enough vertices lie in. One on a side may have been outside, so those only count where nothing else is there."""
    number, t = unpack(values)
    out = {}
    for k in np.unique(number[number < RIGID]):
        for inside in (((t > 0) & (t < 1)).all(1), np.ones(len(t), bool)):
            here = (number == k) & inside
            w = weights(t[here])
            if len(w) < 8 or np.linalg.matrix_rank(w, tol=1e-3) < 8:
                continue
            corners = np.linalg.lstsq(w, points[here], rcond=None)[0]
            if np.linalg.norm(w @ corners - points[here], axis=1).max() < TOLERANCE:
                out[int(k)] = corners
                break
    return whole(out)


def whole(found):
    """The donor has hardly a vertex in the middle of its nose, behind the bumper. Boxes side by side share their corners, so the one between two others is known."""
    for middle in (k for k in BODY if k % 6 in (2, 3) and k not in found):
        right, left = found.get(middle - 2), found.get(middle + 2)
        if right is not None and left is not None:
            found[middle] = np.where((SIDES[:, 1] == 0)[:, None], right[_across(1)], left[_across(0)])
    return found


def _across(side):
    """For every corner of a box the one straight beside it on the given side. The second direction of the body boxes runs from right to left."""
    return [int(np.flatnonzero((SIDES == (a, side, c)).all(1))[0]) for a, _, c in SIDES]


def start(corners):
    """What inside() needs of a box before the first guess: its middle and how its edges turn. The same for every call, so a cage keeps it."""
    edges = np.stack([(corners * (SIDES[:, d] * 2 - 1)[:, None]).sum(0) / 4 for d in range(3)], 1)
    try:
        return corners.mean(0), np.linalg.inv(edges).T
    except np.linalg.LinAlgError:                       # a box as flat as paper
        return corners.mean(0), np.linalg.pinv(edges).T


SIGN, TINY = (SIDES * 2 - 1)[:, [0, 1, 2]].T[:, None, :], 1e-12 * np.eye(3)        # SIGN[d]: +1 for the corners on the far side in direction d
FAR_SIDE, NEXT, AFTER = SIDES[None].astype(bool), np.array([1, 2, 0]), np.array([2, 0, 1])


def solved(step, off):
    """The next step of the search for each point. Far outside a box folds over, and there is no such step: that point takes the smallest one that comes closest, all others go on as always."""
    try:
        return np.linalg.solve(step, off)
    except np.linalg.LinAlgError:
        out = np.empty(off.shape)
        for k in range(len(off)):
            try:
                out[k] = np.linalg.solve(step[k], off[k])
            except np.linalg.LinAlgError:
                out[k] = np.linalg.pinv(step[k]) @ off[k]
        return out


def inside(corners, points, rounds=8, ready=None):
    """Where points lie in a box, from 0 to 1 when they are in it. The first guess takes the box for a straight one, and it nearly is.
    It is called some 60,000 times for one car: every array of the same shape as always, so that each number stays the same, but made once where it can be."""
    middle, turn = ready or start(corners)
    t = (points - middle) @ turn + .5
    for _ in range(rounds):
        column = t[:, None]
        w = np.where(FAR_SIDE, column, 1 - column)
        off = points - w.prod(2) @ corners
        if abs(off).max() < 1e-7:
            break
        w = w.transpose(2, 0, 1)                            # (3, n, 8): w[d] is what each corner takes in direction d
        step = ((w[NEXT] * w[AFTER] * SIGN) @ corners).transpose(1, 2, 0)          # the three products of before, one matmul of the same shapes each
        t = t + solved(step + TINY, off[..., None])[..., 0]
        np.maximum(t, -4, out=t)                            # np.clip, without its wrapper
        np.minimum(t, 5, out=t)
    return t


def inside_each(corners, points, rounds=8, ready=None):
    """inside() of each point by itself, the same to the last bit, but in one go: each matmul is stacked as (many, 1, ...), and numpy does the same small
    product for every one of them that it does for one point alone. Every point stops after its own rounds, as it would alone."""
    middle, turn = ready or start(corners)
    points = np.asarray(points, float).reshape(-1, 1, 3)
    t = ((points - middle) @ turn + .5)[:, 0]
    out, live = t.copy(), np.arange(len(t))
    for _ in range(rounds):
        if not len(live):
            break
        here = points[live]
        column = t[:, None]
        w = np.where(FAR_SIDE, column, 1 - column)                  # (m, 8, 3)
        off = here - w.prod(2)[:, None] @ corners                   # (m, 1, 3)
        done = abs(off).max((1, 2)) < 1e-7
        out[live[done]] = t[done]
        live, t, w, off = live[~done], t[~done], w[~done], off[~done]
        if not len(live):
            break
        w = w.transpose(0, 2, 1)                                    # (m, 3, 8)
        step = (np.ascontiguousarray(w[:, NEXT] * w[:, AFTER] * SIGN[:, 0])[:, :, None] @ corners)[:, :, 0].transpose(0, 2, 1)
        t = t + solved(step + TINY, off.transpose(0, 2, 1))[..., 0]
        np.maximum(t, -4, out=t)
        np.minimum(t, 5, out=t)
    out[live] = t
    return out


class Cage:
    """The boxes one part of a car may lie in."""

    def __init__(self, found, numbers=None, added=(), edge=0.):
        self.boxes, self.added, self.edge = {k: c for k, c in found.items() if numbers is None or k in numbers}, added, edge
        if not self.boxes:
            raise ValueError("No box of the damage cage for this part")
        self.ready, self.memo = {}, None

    def _ready(self, k):
        """start() of box k, and its lowest and highest corner."""
        if k not in self.ready:
            corners = self.boxes[k]
            self.ready[k] = start(corners), corners.min(0), corners.max(0)
        return self.ready[k]

    def _inside(self, k, point):
        """inside() of box k for one point. cut() asks the same many times (a corner and its twins lie at one spot), and asks for many in advance, see _ahead()."""
        point = np.asarray(point, float)
        key = k, point.tobytes()
        if self.memo is not None and key in self.memo:
            return self.memo[key]
        t = inside(self.boxes[k], point[None], ready=self._ready(k)[0])
        if self.memo is not None:
            self.memo[key] = t
        return t

    def _ahead(self, wanted):
        """_spot() and _value() of many (box, point, edge or None for the spot) at once, before cut() asks for them one by one: see inside_each()."""
        todo = {}
        for k, point, edge in wanted:
            key = k, point.tobytes()
            if (key, edge) not in self.memo:
                todo.setdefault(k, {}).setdefault(key, [point, set()])[1].add(edge)
        for k, asked in todo.items():
            corners = self.boxes[k]
            t = inside_each(corners, np.array([point for point, _ in asked.values()]), ready=self._ready(k)[0])
            spot = weights(np.clip(t, 0, 1))[:, None] @ corners           # each as (1, 8) @ (8, 3), as for one point
            value = {edge: pack(np.full(len(t), k), np.clip(t, edge, 1 - edge)) for edge in set().union(*(edges for _, edges in asked.values())) - {None}}
            for i, (key, (_, edges)) in enumerate(asked.items()):
                self.memo[key] = t[i:i + 1]
                self.memo[key, None] = spot[i, 0]
                for edge in edges - {None}:
                    self.memo[key, edge] = value[edge][i]

    def values(self, points):
        """What slot 17 says for these points. One outside of all boxes goes with the nearest spot on them. What stands far off the car, like a tall wing, goes along in one
        piece with the spot where it is fixed: added parts are (lowest corner, highest corner, that spot)."""
        points = np.asarray(points, float).reshape(-1, 3)
        best, far = self.nearest(points)
        for low, high, spot in self.added:
            off = (far > FAR) & (points >= low).all(1) & (points <= high).all(1)
            best[off], far[off] = spot, 0
        return best

    def cut(self, pts, ns, uv, ix, most=None):
        """A triangle with corners in two or three boxes bends with two or three boxes, and the light inside it jumps: faint saw teeth along the middle
        of a bent hood. Such triangles are cut along the border of the boxes, so that every triangle lies in one box, the one its middle lies in. A new
        corner sits where the edge crosses the border (found by halving), on the edge itself, so the car does not change: its direction and picture place
        lie between those of the two ends. Both triangles beside an edge use the same new corner. A corner where triangles of two boxes meet is there
        twice, once for each box, and both twins bend to the same spot. At most `most` (a part) more triangles, the biggest first.
        None when nothing is to cut, else (corners, directions, picture places, triangles, slot 17, for each corner the old one it copies)."""
        self.memo = {}
        try:
            return self._cut(pts, ns, uv, ix, most)
        finally:
            self.memo = None

    def _cut(self, pts, ns, uv, ix, most):
        # Astra XO Modkit: the corners that only one box bends are done for all at once, the few where boxes meet one by one, as before. inside() is
        # still asked one point at a time: its numbers depend on how many it gets.
        most = MORE if most is None else most
        p, n, tri = np.asarray(pts, float).reshape(-1, 3), np.asarray(ns, float).reshape(-1, 3), np.asarray(ix, int).reshape(-1, 3)
        values = self.values(p)
        plain = Cage(self.boxes)                                # the true borders, without HOLD
        home, far = plain.nearest(p)
        box = np.where(far <= FAR, (home & np.uint64(0xffff)).astype(int), -1)
        b3 = box[tri]
        many = 1 + (b3[:, 1] != b3[:, 0]) + ((b3[:, 2] != b3[:, 0]) & (b3[:, 2] != b3[:, 1]))          # how many boxes each triangle has
        mixed = np.flatnonzero((b3 >= 0).all(1) & (many > 1))
        if not len(mixed):
            return None
        area = np.linalg.norm(np.cross(p[tri[mixed, 1]] - p[tri[mixed, 0]], p[tri[mixed, 2]] - p[tri[mixed, 0]]), axis=1)
        mixed = mixed[np.argsort(-area, kind="stable")]
        mixed = mixed[np.cumsum(many[mixed]) <= most * len(tri)]           # two boxes give two more triangles, three give three
        if not len(mixed):
            return None
        # the edges whose ends lie in two boxes, each once, in the order they first come
        a, b = tri[mixed].ravel(), np.roll(tri[mixed], -1, 1).ravel()
        two = box[a] != box[b]
        ends = np.stack([np.minimum(a, b), np.maximum(a, b)], 1)[two]
        _, first = np.unique(ends[:, 0] * len(p) + ends[:, 1], return_index=True)
        ends = ends[np.sort(first)]
        s = plain._border(p[ends[:, 0]], p[ends[:, 1]], box[ends[:, 1]])
        a, b = ends.T
        end = (s < 1e-3) | (s > 1 - 1e-3)                    # the border runs through an end: that end is the new corner
        made = np.where(s < .5, a, b)
        made[~end] = len(p) + np.arange((~end).sum())
        edges = dict(zip(map(tuple, ends.tolist()), made.tolist()))
        a, b, at = a[~end], b[~end], s[~end][:, None]
        d = n[a] + at * (n[b] - n[a])
        size = np.array([np.linalg.norm(r) for r in d]).reshape(-1)          # one at a time, as before: the norm of three numbers is not the same in every batch
        more = {k: np.asarray(v, float).reshape(len(p), -1) for k, v in uv.items()}
        p, n, origin = np.concatenate([p, p[a] + at * (p[b] - p[a])]), np.concatenate([n, d / np.maximum(size, 1e-12)[:, None]]), np.concatenate([np.arange(len(p)), np.where(at[:, 0] < .5, a, b)])
        more = {k: np.concatenate([m, m[a] + at * (m[b] - m[a])]) for k, m in more.items()}
        cross = lambda a, b: edges[(min(a, b), max(a, b))]
        count, pieces = np.ones(len(tri), int), {}
        for t in mixed.tolist():
            v = tri[t].tolist()
            if many[t] == 2:
                k = next(i for i in range(3) if box[v[i]] != box[v[(i + 1) % 3]] and box[v[i]] != box[v[(i + 2) % 3]])
                lone, m1, m2 = v[k], v[(k + 1) % 3], v[(k + 2) % 3]
                x1, x2 = cross(lone, m1), cross(lone, m2)
                rows = [(lone, x1, x2), (x1, m1, m2), (x1, m2, x2)]
            else:
                x01, x12, x20 = cross(v[0], v[1]), cross(v[1], v[2]), cross(v[2], v[0])
                rows = [(v[0], x01, x20), (x01, v[1], x12), (x20, x12, v[2]), (x01, x12, x20)]
            pieces[t] = [r for r in rows if len(set(r)) == 3]
            count[t] = len(pieces[t])
        rows, begin = np.repeat(tri, count, 0), np.cumsum(count) - count
        for t, piece in pieces.items():
            if piece:
                rows[begin[t]:begin[t] + len(piece)] = piece
        changed = np.repeat(np.isin(np.arange(len(tri)), mixed), count)
        # the box of each triangle: its corners' box when they agree, the one its middle lies in when it was cut, none when it stays as it was
        own = np.concatenate([box, box[origin[len(box):]]])
        same = (own[rows] == own[rows[:, :1]]).all(1) & (own[rows[:, 0]] >= 0)
        owner = np.where(same & ~changed, own[rows[:, 0]], -1)
        if changed.any():
            mine, away = plain.nearest(p[rows[changed]].mean(1))
            owner[changed] = np.where(away <= FAR, (mine & np.uint64(0xffff)).astype(int), own[rows[changed, 0]])
        held = (values & np.uint64(0xffff)).astype(int)
        # the boxes of each corner: a triangle that was not cut keeps its corners in the box they were in
        corner = rows.ravel()
        boxes_ = np.repeat(owner, 3)
        boxes_[boxes_ < 0] = held[corner[boxes_ < 0]]
        pair, first = np.unique(corner * 65536 + boxes_, return_index=True)
        pair, first = pair[np.argsort(first, kind="stable")], np.sort(first)           # each corner and box once, in the order they first come
        who, which = pair // 65536, pair % 65536
        order, seen = np.unique(who, return_index=True)
        order = order[np.argsort(seen, kind="stable")]                                  # the corners in the order they first come
        # Corners at one spot (a seam of the picture, a hard edge) are one corner for the cage: they all get the same boxes. Only spots with two or more
        # boxes need a look, and only their corners are written down one by one.
        _, spot = np.unique(np.ascontiguousarray(p).view(np.dtype((np.void, p.dtype.itemsize * 3)))[:, 0], return_inverse=True)
        spot = spot.ravel()
        spot_pair = np.unique(spot[who] * 65536 + which)
        busy = np.zeros(len(p), bool)
        busy[spot_pair // 65536] = np.bincount(spot_pair // 65536)[spot_pair // 65536] > 1     # spots with more than one box
        look = busy[spot]
        users = {}
        for i, k in zip(who.tolist(), which.tolist()):
            if look[i]:
                users.setdefault(i, set()).add(k)
        # A corner is only there twice when both boxes bend it at one spot: on their common side, or straight over it. A twin whose box is a few
        # millimetres away bends elsewhere, and a crash tears a hole.
        spots, moved, seam = {}, {}, set()
        for i in order.tolist():
            if look[i]:
                spots.setdefault(int(spot[i]), []).append(i)
        self._ahead([(k, p[same[0]], None) for same in spots.values() for ks in [set().union(*(users[i] for i in same))] if len(ks) > 1 for k in ks])
        for same in spots.values():
            ks, first = set().union(*(users[i] for i in same)), next((int(held[i]) for i in same if i < len(held)), -1)
            if len(ks) > 1:
                at = {k: self._spot(k, p[same[0]]) for k in ks}
                keep = min(ks, key=lambda k: (round(float(np.linalg.norm(at[k] - p[same[0]])), 5), k != first))       # the box it lies in, or lies nearest to
                good = {k for k in ks if np.linalg.norm(at[k] - at[keep]) <= TWIN}
                if good != ks:
                    moved.update({(i, k): keep for i in same for k in ks - good})
                    for i in same:
                        users[i] = {moved.get((i, k), k) for k in users[i]}
                    ks = good
            if len(ks) > 1:
                seam.update(same)
        place, slot, copy, extra = {}, np.concatenate([values, np.zeros(len(p) - len(values), "<u8")]), [], []
        # corners with one box: they keep their value when it is that box, else they get one of their own
        alone = order[~look[order]]
        k = np.full(len(p), -1)
        k[who] = which
        k = k[alone]
        mine = np.zeros(len(alone), bool)
        mine[alone < len(values)] = held[alone[alone < len(values)]] == k[alone < len(values)]
        wanted = [(k, p[i], self.edge) for i, k in zip(alone[~mine].tolist(), k[~mine].tolist())]
        for i in order[look[order]].tolist():
            twin = i in seam
            wanted += [(k, p[i], SEAM if twin else self.edge) for k in users[i] if twin or not (i < len(values) and held[i] == k)]
        self._ahead(wanted)
        for i, k in zip(alone[~mine].tolist(), k[~mine].tolist()):
            slot[i] = self._value(k, p[i], self.edge)
        for i in order[look[order]].tolist():
            ks = sorted(users[i], key=lambda k: k != (held[i] if i < len(held) else -1))       # the box it was in first: it keeps its number
            for j, k in enumerate(ks):
                at = i if not j else len(p) + len(copy)
                if j:
                    copy.append(i)
                place[i, k] = at
                twin = i in seam
                value = values[i] if not twin and i < len(values) and held[i] == k else self._value(k, p[i], SEAM if twin else self.edge)
                if j:
                    extra.append(value)
                else:
                    slot[i] = value
        out = corner.copy()
        for e in np.flatnonzero(look[corner]).tolist():     # corners with one box keep their own number
            i, k = int(corner[e]), int(boxes_[e])
            out[e] = place[i, moved.get((i, k), k)]
        slot = np.concatenate([slot, np.array(extra, "<u8")])
        if copy:
            index = np.array(copy)
            p, n, origin = np.concatenate([p, p[index]]), np.concatenate([n, n[index]]), np.concatenate([origin, origin[index]])
            more = {k: np.concatenate([m, m[index]]) for k, m in more.items()}
        return p, n, more, out, slot.astype("<u8"), origin

    def _spot(self, k, point):
        """The spot of box k a point bends with: itself inside the box, the nearest spot on it outside."""
        if self.memo is not None and ((k, point.tobytes()), None) in self.memo:
            return self.memo[(k, point.tobytes()), None]
        return weights(np.clip(self._inside(k, point), 0, 1))[0] @ self.boxes[k]

    def _value(self, k, point, edge):
        """Slot 17 of a corner in box k, at least `edge` from its sides."""
        if self.memo is not None and ((k, point.tobytes()), edge) in self.memo:
            return self.memo[(k, point.tobytes()), edge]
        return pack([k], np.clip(self._inside(k, point), edge, 1 - edge))[0]

    def _border(self, a, b, k):
        """How far along from a to b each edge comes into box k, the box of b: halving 24 times, to a hair. Searching for where b's box begins, not
        for where a's ends, keeps a corner that sits on the border of a third box from cutting its edge right at itself."""
        low, high = np.zeros(len(a)), np.ones(len(a))
        for _ in range(24):
            mid = (low + high) / 2
            home = (self.nearest(a + mid[:, None] * (b - a))[0] & np.uint64(0xffff)).astype(int) != k
            low, high = np.where(home, mid, low), np.where(home, high, mid)
        return (low + high) / 2

    def nearest(self, points):
        """(value of slot 17, metres to the boxes) for each point."""
        best, far = np.empty(len(points), "<u8"), np.full(len(points), np.inf)
        hold = HOLD if self.edge else 0
        keys = list(self.boxes)
        low, high = np.array([self._ready(k)[1] for k in keys]).reshape(-1, 3), np.array([self._ready(k)[2] for k in keys]).reshape(-1, 3)
        together = len(points) * len(keys) <= 1 << 21               # then the tests of all boxes are made at once, the same numbers as one box after the other
        if together:
            home = ((points[:, None] > low - hold) & (points[:, None] < high + hold)).all(2)
        for all_of_them in (False, True):           # first where a box is at home: hardly any point needs a second one
            if all_of_them:
                rest = np.flatnonzero(far > 1e-6)
                if not len(rest):
                    break
                if together:
                    gap = np.linalg.norm(points[rest][:, None] - np.clip(points[rest][:, None], low, high), axis=2)
                    maybe = np.flatnonzero((gap < far[rest][:, None]).any(0)).tolist()          # far only gets smaller: no other box can come closer
            for j in (np.flatnonzero(home.any(0)).tolist() if together and not all_of_them else maybe if together else range(len(keys))):
                k = keys[j]
                corners, ready = self.boxes[k], self._ready(k)[0]
                if all_of_them and together:
                    near = rest[(far[rest] > 1e-6) & (gap[:, j] < far[rest])]
                elif all_of_them:
                    near = np.flatnonzero(far > 1e-6)
                    near = near[np.linalg.norm(points[near] - np.clip(points[near], low[j], high[j]), axis=1) < far[near]]
                elif together:              # a point right on the border goes with the first of the two boxes, and so do all others on that border
                    near = np.flatnonzero(home[:, j] & (far > 1e-6))
                else:
                    near = np.flatnonzero(((points > low[j] - hold) & (points < high[j] + hold)).all(1) & (far > 1e-6))
                if not len(near):
                    continue
                t = np.clip(inside(corners, points[near], ready=ready), 0, 1)
                off = weights(t) @ corners - points[near]
                away = np.sqrt(np.add.reduce(off * off, axis=1))           # np.linalg.norm(off, axis=1), without its wrapper
                closer = away < far[near] - 1e-7
                best[near[closer]], far[near[closer]] = pack(k, np.clip(t[closer], self.edge, 1 - self.edge)), np.where(away[closer] <= hold, 0, away[closer])
        return best, far


FAR = .05                       # metres off the cage from which an added part stays in one piece
TWIN = 5e-4                     # metres between the spots two boxes bend a corner with, for it to be there twice (a cut lies on the border to a hair)
SEAM = .001                     # how far from the sides of its box a corner on a cut stays, in parts of the box (65 steps of slot 17): its twin in the next box bends to the same spot
MORE = .25                      # how many more triangles cut() may make, in parts of what a piece of a car has
EDGE = .03                      # how far from the sides of its box a corner of ours stays, in parts of the box. The game takes the light on a bent corner from its box, and right on
                                # a side it gets that wrong: every border of two boxes showed as a zigzag on a bent hood. Its own cars have hardly a corner there
HOLD = .012                     # metres around a border that belong to the first of its two boxes. A hood drawn as two halves has a row of corners exactly in the middle, and rounding gave
                                # them to the left and the right box by turns: the light on a dent had teeth like a saw


def stored(data):
    """(where, points, boxes) of the cage in the memory of the file with the physics: a head of eight numbers, the third is how many points, the fourth how many boxes, the
    last two are -1. Then every point as x, y, z and x again, and eight numbers of points for every box. None when there is no such list."""
    head = np.frombuffer(bytes(data[:len(data) // 16 * 16]), "<u4").reshape(-1, 4)
    for row in np.flatnonzero((head[1:, 2] == 0xFFFFFFFF) & (head[1:, 3] == 0xFFFFFFFF) & (head[:-1, 2] > 100) & (head[:-1, 2] < 20000) & (head[:-1, 3] >= len(BODY)) & (head[:-1, 3] < 4000)):
        count, many, at = int(head[row, 2]), int(head[row, 3]), 16 * int(row) + 32
        if at + 16 * (count + many) > len(data):
            continue
        points = np.frombuffer(bytes(data[at:at + 16 * count]), "<f4").reshape(-1, 4)
        boxes_ = np.frombuffer(bytes(data[at + 16 * count:at + 16 * (count + many)]), "<u2").reshape(-1, 8).astype(int)
        if np.isfinite(points).all() and (points[:, 0] == points[:, 3]).all() and np.abs(points).max() < 50 and boxes_.max() < count:
            return at, points[:, :3].astype(float), boxes_
    return None


def pieces(elements):
    """For every box the number of its piece. Boxes of one piece share corners, two pieces have none in common."""
    elements = np.asarray(elements)
    piece = np.arange(len(elements))
    while True:
        lowest = np.full(elements.max(initial=0) + 1, len(elements))
        np.minimum.at(lowest, elements, piece[:, None])
        again = lowest[elements].min(1) if len(elements) else piece
        if (again == piece).all():
            return piece
        piece = again


def twin(data, points):
    """Where the points lie a second time, as plain x, y, z, in the record of the joints (see anchors.py), or None."""
    link, = struct.unpack_from("<Q", data, 0xA0)
    at = link - 0x50000000
    if not 0 <= at <= len(data) - 0x60:
        return None
    link, count = struct.unpack_from("<QH", data, at + 0x40)
    at = link - 0x50000000
    if count != len(points) or not 0 <= at <= len(data) - 12 * count:
        return None
    there = np.frombuffer(bytes(data[at:at + 12 * count]), "<f4").reshape(-1, 3)
    return at if np.allclose(there, points, rtol=0, atol=1e-5) else None


class Wrap:
    """The cage of the donor, wrapped around another car: first each part of it is stretched as its door, hood or body is, then what still looks out pulls the nearest points along."""

    CLOSE, ROUNDS, MOST, AIR = .004, 40, .45, .015      # metres a corner may look out in the end, rounds, metres a point may be pulled, metres between car and cage

    def __init__(self, data, ties=None):
        """ties: what the donor ties to this cage (anchors.Ties)."""
        found = stored(data)
        if not found:
            raise ValueError("No damage cage in the file with the physics")
        self.at, self.stock, self.elements = found
        self.nodes, self.added, self.ties = self.stock.copy(), {}, ties
        self.corners = None if ties is None else ties.corners.copy()

    def boxes(self):
        return {k: self.nodes[e] for k, e in enumerate(self.elements)}

    def fit(self, groups):
        """groups: [(numbers of the boxes, points of the donor there, points of this car there, and, if there are any, points that only have to be inside: the hinge of a lid)].
        What two groups share stays with the first. The body comes last: it holds all the others."""
        done = np.zeros(len(self.nodes), bool)
        for numbers, theirs, ours, *more in sorted(groups, key=lambda group: set(group[0]) <= set(BODY)):
            mine = np.unique(self.elements[list(numbers)])
            mine = mine[~done[mine]]
            if len(ours) < 8 or not len(mine):
                continue
            (a, b), (c, d) = ((p.min(0), p.max(0)) for p in (theirs, ours))
            size = np.clip((d - c) / np.maximum(b - a, .05), .4, 2.5)
            self.nodes[mine] = (self.stock[mine] - (a + b) / 2) * size + (c + d) / 2
            self._pull(list(numbers), mine, ours, np.concatenate([self.nodes[done] if set(numbers) <= set(BODY) else ours[:0], *more]))
            low, high = self.nodes[mine].min(0), self.nodes[mine].max(0)
            self.nodes[mine] += (self.nodes[mine] - (low + high) / 2) * (2 * self.AIR / np.maximum(high - low, .05))
            done[mine] = True
        self._follow(done)
        self.tie()

    def _follow(self, done):
        """The pieces that got no shape of their own. One that lies exactly on another in the donor gets the same corners again: every door and lid is there twice, engine, exhaust and axle are copies of
        the body. The others, like the wings, go along with the body around them. Before that doors and lids had one copy on this car and one on the Phoenix, up to a metre apart."""
        piece = pieces(self.elements)
        own = {k: np.unique(self.elements[piece == k]) for k in np.unique(piece).tolist()}
        body = int(piece[0])
        ready = sorted((k for k, mine in own.items() if done[mine].all()), key=lambda k: k == body)
        if body not in ready:
            return
        inner, go = Cage({k: self.stock[self.elements[k]] for k in np.flatnonzero(piece == body).tolist()}), self.nodes - self.stock
        for k, mine in own.items():
            if k in ready:
                continue
            for like in ready:
                same = np.abs(self.stock[mine][:, None] - self.stock[own[like]][None]).max(2) < 1e-4
                if same.any(1).all():
                    self.nodes[mine] = self.nodes[own[like][same.argmax(1)]]
                    break
            else:
                number, t = unpack(inner.nearest(self.stock[mine])[0])
                self.nodes[mine] = self.stock[mine] + (weights(t)[:, :, None] * go[self.elements[number]]).sum(1)

    def spots(self, values):
        """Where anchors are in the cage as it is now."""
        number, t = unpack(values)
        return (weights(t)[:, :, None] * self.nodes[self.elements[number]]).sum(1)

    def tie(self):
        """Every corner that is not one of the body's hangs in a box of another piece (anchors.py). In a crash the game puts it where its anchor says, so it has to be there before: each corner gets its anchor
        in the piece it hangs in, and goes to that spot. First what hangs in the body, then what hangs in that."""
        if self.corners is None:
            return
        first, piece = len(self.nodes) - len(self.corners), pieces(self.elements)
        of = np.zeros(len(self.nodes), int)
        of[self.elements] = piece[:, None]
        above = piece[(self.corners & np.uint64(0xffff)).astype(int)]
        todo, ready = set(of[first:].tolist()), {int(piece[0])}
        while todo:
            now = [p for p in sorted(todo) if set(above[of[first:] == p].tolist()) <= ready]
            if not now:
                raise ValueError("The pieces of the damage cage hang in each other")
            for p in now:
                mine = np.flatnonzero(of[first:] == p)
                for q in np.unique(above[mine]).tolist():
                    here = mine[above[mine] == q]
                    off = np.linalg.norm(self.spots(self.corners[here]) - self.nodes[first + here], axis=1) > 2e-5
                    if off.any():
                        self.corners[here[off]] = Cage({k: self.nodes[self.elements[k]] for k in np.flatnonzero(piece == q).tolist()}).nearest(self.nodes[first + here[off]])[0]
                    self.nodes[first + here] = self.spots(self.corners[here])
                ready.add(p)
            todo -= set(now)

    def _pull(self, numbers, mine, points, hold):
        """hold: points that have to be inside, whatever else there is."""
        start, free = self.nodes[mine].copy(), np.zeros(len(self.nodes), bool)
        free[mine] = True
        if len(points) > 6000:
            points = points[np.random.default_rng(7).choice(len(points), 6000, replace=False)]
        points = np.concatenate([points, hold]) if len(hold) else points
        for _ in range(self.ROUNDS):
            value, far = Cage({k: self.nodes[self.elements[k]] for k in numbers}).nearest(points)
            out = far > self.CLOSE
            if not out.any():
                break
            number, t = unpack(value[out])
            w, corners = weights(t), self.elements[number]
            off = points[out] - (w[:, :, None] * self.nodes[corners]).sum(1)
            pull = w * np.linalg.norm(off, axis=1)[:, None]                 # who looks out most counts most
            shift, sum_ = np.zeros_like(self.nodes), np.zeros(len(self.nodes))
            np.add.at(shift, corners.ravel(), (pull[:, :, None] * off[:, None]).reshape(-1, 3))
            np.add.at(sum_, corners.ravel(), pull.ravel())
            move = free & (sum_ > 1e-9)
            self.nodes[move] += shift[move] / sum_[move][:, None]
            gone = self.nodes[mine] - start
            size = np.linalg.norm(gone, axis=1, keepdims=True)
            self.nodes[mine] = start + gone * np.minimum(1, self.MOST / np.maximum(size, 1e-9))

    def fix(self, joint, numbers, points):
        """An added part that hangs on `joint`: far off its boxes it goes along in one piece with the spot where it is fixed."""
        value, far = Cage(self.boxes(), numbers).nearest(points)
        if far.max() > FAR:
            self.added.setdefault(joint, []).append((points.min(0) - .03, points.max(0) + .03, value[far.argmin()]))

    def write(self, data):
        """The wrapped cage into the memory of the file with the physics, both times it lies there."""
        found = stored(data)
        if not found or len(found[1]) != len(self.nodes):
            raise ValueError("No damage cage in the file with the physics")
        n, second = self.nodes.astype("<f4"), twin(data, found[1])
        data[found[0]:found[0] + 16 * len(n)] = np.concatenate([n, n[:, :1]], 1).tobytes()
        if second is not None:
            data[second:second + 12 * len(n)] = n.tobytes()
