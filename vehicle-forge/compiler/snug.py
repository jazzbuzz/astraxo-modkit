"""The invisible shapes of a car lie on what one sees of it (Astra XO Modkit, GPL-3.0-only).

collision.py stretches the 40 shapes of the Phoenix over another car in the Phoenix's proportions. That fits a car built like a Phoenix. A jeep without doors had two invisible doors 20 cm in front of
its sills, two invisible windows, a roof in the air over its seats, and with added arches, a mask and a bow a wall 39 cm over its hood.

Seen in the game on 29 December 2026, shot by shot, with the place of every shape known:

    a hole is drawn where the shape is that stops the bullet, and shows on the metal when that is near: from 13 cm in front of it to 9 cm behind it holes were there, with 18 cm in front none was
    bullets fly through number 0, a plain box with 12 corners around the whole car. The Phoenix's stands 8 cm in front of its sides and 25 cm behind its rear
    the Phoenix's other shapes lie 0 to 7 cm in front of its sides, and nothing hangs in its windows

So every shape is laid on the metal here. What one sees of the car is measured from five sides, spot by spot (skin). Each spot has a price: nothing where the outermost shape lies on the metal, more the
farther in front of it or behind it, the most for a shape in the air. Then the shapes move, one limit after the other, as long as the price of the whole car falls (settle). They are only stretched and
moved, never turned or bent, so all their lists stay valid. dev/check_hull.py measures the finished file on its own way."""
import numpy as np

CELL = .05                      # metres between the spots of a skin
VIEWS = {"right": (0, 1), "left": (0, -1), "front": (1, 1), "rear": (1, -1), "top": (2, 1)}         # the axis somebody looks along, and from which end
FINE = 48                       # spots across the picture of one shape
OUT = .05                       # metres an added part has to stick out to count
REACH = .35, 1.2, .6            # and at most so far: to the sides, ahead and behind, up. Nobody bumps into a rotor
BIG = {"top": .25}              # square metres an added part has to show to be a wall: a roof tent, .06 from the other sides: an arch, a bull bar, but no bow and no lashes
FRONT, BACK = (.02, .10, 1.7), (.04, .10, 1.)               # the price of a spot: free up to here, 1 so many metres farther, never more than this. Without any shape behind it: the most of BACK
AIR = 1.7                       # the price of a spot with a shape and no car
ROOM, OPEN = .25, 3.            # metres behind a pane that make it a window, and the price of a spot with a shape before or close behind it
STEPS = .40, .20, .10, .05, .02         # metres a limit moves at once
FREE = [(axis, side) for side in ("both", "low", "high") for axis in range(3)]                  # what a shape may do: move, and each of its limits alone
EVEN = [(0, "wide"), *((axis, side) for side in ("both", "low", "high") for axis in (1, 2))]     # the same with left and right alike

DOORS = {41: "door_dside_f", 44: "door_pside_f"}
WINDOWS = {34: "windscreen", 35: "windscreen_r", 43: "window_lf", 46: "window_rf"}
PANELS = {41: (0, -1), 44: (0, 1), 7: (2, 1), 8: (2, 1), 9: (1, 1), 10: (1, -1)}         # shapes of parts that open or fall off, and the way they look
TRIES = ((36, 37, 1, 3, 4, 2), 1.), ((3, 1, 4, 2, 36, 37), .8), ((1, 3, 36, 37, 4, 2), 1.)        # the body itself: wings, rear, front, roof, floor, and how much the view from above counts. Whoever comes first
                                # gets the most. The first order is good for most cars, a car with a side still barer than BARE gets the others, too
BARE = .15                      # the share of sheet metal without a shape near it
SHOWS = .13                     # metres between a shape and the metal: that near a hole still shows
CENTRAL = 1, 2, 3, 4            # these reach from one side of the car to the other
INSIDE = 11, 16, 17, 18, 24, 47                 # trunk, engine, exhaust, tank, radiator, fan: they only give way
SEATS = 19, 20, 21, 22          # base and back, left and right. collision.plan puts them where people sit, and they give way like what is inside
TRINKETS = {5: 1, 6: 1, 38: 1, 39: 1, 40: 1, 42: 0, 45: 0, 48: 1, 49: 1}         # small ones on the outside, they only move: fuel door, plates, lamps, mirrors, tail pipes, and the axis they look along
NOSE = .635                     # so high is the box around the car at its front, of what it is at its rear


# ------------------------------------------------------------------ what one sees

def skin(triangles, room=None):
    """What one sees of a car from five sides: {side: (spots along one axis, spots along the other, how far out it is there, -inf where nothing is)}. triangles: (n, 3 corners, 3), on the car in metres.
    room: (lowest, highest) corner to look at, or all of it."""
    t = np.asarray(triangles, "f8").reshape(-1, 3, 3)
    out = {}
    if not len(t):
        return out
    low, high = room or (t.min((0, 1)), t.max((0, 1)))
    for name, (axis, sign) in VIEWS.items():
        i, j = (k for k in range(3) if k != axis)
        u, v = (np.arange(np.floor(low[k] / CELL), np.ceil(high[k] / CELL)) * CELL + CELL / 2 for k in (i, j))
        out[name] = u, v, _depth(t[:, :, i], t[:, :, j], sign * t[:, :, axis], u, v)
    return out


def _depth(a, b, h, u, v):
    """The outermost of all triangles at each spot (u, v). a, b, h: of their three corners, h how far out."""
    best = np.full(len(u) * len(v), -np.inf)
    i0, i1 = np.searchsorted(u, a.min(1)), np.searchsorted(u, a.max(1), "right")
    j0, j1 = np.searchsorted(v, b.min(1)), np.searchsorted(v, b.max(1), "right")
    det = (b[:, 1] - b[:, 2]) * (a[:, 0] - a[:, 2]) + (a[:, 2] - a[:, 1]) * (b[:, 0] - b[:, 2])
    use = np.flatnonzero((i1 > i0) & (j1 > j0) & (np.abs(det) > 1e-14))
    many = (i1 - i0)[use] * (j1 - j0)[use]
    for part in np.array_split(np.arange(len(use)), int(many.sum() // 2_000_000) + 1):
        m = many[part]
        t, k = np.repeat(use[part], m), np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m)
        wide = (j1 - j0)[t]
        i, j = i0[t] + k // wide, j0[t] + k % wide
        x = ((b[t, 1] - b[t, 2]) * (u[i] - a[t, 2]) + (a[t, 2] - a[t, 1]) * (v[j] - b[t, 2])) / det[t]
        y = ((b[t, 2] - b[t, 0]) * (u[i] - a[t, 2]) + (a[t, 0] - a[t, 2]) * (v[j] - b[t, 2])) / det[t]
        hit = (x >= -1e-9) & (y >= -1e-9) & (x + y <= 1 + 1e-9)
        np.maximum.at(best, (i * len(v) + j)[hit], (x * h[t, 0] + y * h[t, 1] + (1 - x - y) * h[t, 2])[hit])
    return best.reshape(len(u), len(v))


def _onto(body, part):
    """The skin of a part from one side, on the spots of the body's."""
    (u, v, deep), (a, b, own) = body[:3], part[:3]
    i, j = np.round((a - u[0]) / CELL).astype(int), np.round((b - v[0]) / CELL).astype(int)
    fits, out = ((i >= 0) & (i < len(u)), (j >= 0) & (j < len(v))), np.full_like(deep, -np.inf)
    out[np.ix_(i[fits[0]], j[fits[1]])] = own[np.ix_(*fits)]
    return out


def worn(body, added=()):
    """The skin of a car with its added parts, triangles as in skin(). From each side only a part that shows enough counts, and only where it stands out no farther than REACH."""
    body = np.asarray(body, "f8").reshape(-1, 3, 3)
    if not len(body):
        return {}
    added = [t for t in (np.asarray(t, "f8").reshape(-1, 3, 3) for t in added) if len(t)]
    low, high = body.min((0, 1)), body.max((0, 1))
    ends = low - REACH, high + REACH
    corners = np.concatenate([body.reshape(-1, 3), *(np.clip(t.reshape(-1, 3), *ends) for t in added)])
    room = corners.min(0), corners.max(0)
    out = skin(body, room)
    most = {name: np.where(np.isfinite(out[name][2]), out[name][2], high[axis] if sign > 0 else -low[axis]) + REACH[axis] for name, (axis, sign) in VIEWS.items()}
    for part in (skin(t, room) for t in added):
        for name in VIEWS:
            u, v, deep = out[name]
            here = part[name][2]
            more = (here > deep + OUT) & (here < most[name])
            if more.sum() * CELL ** 2 >= BIG.get(name, .06):
                out[name] = u, v, np.where(more, here, deep)
    return out


def count(seen, glass=None, round_=None, cabin=None):
    """The skin with how much each spot counts: {side: (u, v, how far out, how much it counts, how squarely it looks at whoever looks, whether it is seen through a window)}. glass: the skin of the
    glass. With ROOM behind it it is a window, and what stands there keeps bullets from whoever sits in the car. Else it is a lamp and counts as metal. round_: the skin of the wheels, they have shapes
    of their own. cabin: (from, to along the car, its roof): what one sees in there, seats and floor of an open car, counts little."""
    out = {}
    wide = max((s[2][np.isfinite(s[2])].max() for name, s in seen.items() if VIEWS[name][0] == 0 and np.isfinite(s[2]).any()), default=0)
    for name, (u, v, deep) in seen.items():
        pane = _onto((u, v, deep), glass[name]) if glass else np.full_like(deep, -np.inf)
        window = pane > deep + ROOM
        deep = np.where(window, deep, np.maximum(deep, pane))
        there, slope = np.isfinite(deep), np.zeros_like(deep)
        flat = np.where(there, deep, np.nan)
        for axis in (0, 1):                 # at an edge the smooth side decides
            step = np.abs(np.diff(flat, axis=axis)) / CELL
            wide = np.full((1, deep.shape[1]) if axis == 0 else (deep.shape[0], 1), np.nan)
            slope += np.nan_to_num(np.fmin(np.concatenate([wide, step], axis), np.concatenate([step, wide], axis))) ** 2
        weight = np.ones_like(deep)
        if round_ and name in round_:
            weight[_onto((u, v, deep), round_[name]) > np.where(there, deep, -np.inf)] = 0
        if name == "top":                   # the inside of an open car, between its two sides: whoever climbs on it may well stand a little higher
            left, right = np.maximum.accumulate(deep, 0), np.maximum.accumulate(deep[::-1], 0)[::-1]
            weight[there & (np.minimum(left, right) > np.where(there, deep, 0) + .2)] = .35
        if cabin and name in ("top", "right", "left"):
            y = v[None, :] if name == "top" else u[:, None]
            inside = (y > cabin[0]) & (y < cabin[1]) & there & (np.where(there, deep, 0) < (cabin[2] - .1 if name == "top" else .72 * wide))
            weight[inside & ~window] = .2
        out[name] = u, v, deep, weight, np.where(window, 1, 1 / np.sqrt(1 + slope)), window
    return out


# ------------------------------------------------------------------ the shapes

def portrait(triangles):
    """One shape from five sides, stretched to 1 by 1 by 1: {side: FINE by FINE spots, how far out it is there, from 0 to 1, -inf beside it}."""
    t = np.asarray(triangles, "f8").reshape(-1, 3, 3)
    low = t.min((0, 1))
    t = (t - low) / np.maximum(t.max((0, 1)) - low, 1e-6)
    s, out = (np.arange(FINE) + .5) / FINE, {}
    for name, (axis, sign) in VIEWS.items():
        i, j = (k for k in range(3) if k != axis)
        out[name] = _depth(t[:, :, i], t[:, :, j], t[:, :, axis] if sign > 0 else 1 - t[:, :, axis], s, s)
    return out


class Snug:
    """The shapes of one car and the price of how they lie. want: {shape: (lowest, highest)} on the car, portraits: {shape: portrait()}, seen: count()."""

    def __init__(self, want, portraits, seen):
        self.box = {c: np.array(b, float) for c, b in want.items()}
        self.portraits, self.seen = portraits, seen
        self.sides = [name for name in VIEWS if name in seen]
        self.air = {name: ~np.isfinite(seen[name][2]) for name in self.sides}
        self.flat = {name: np.where(self.air[name], 0, seen[name][2]) for name in self.sides}
        self.maps = {c: self.whole(c, b) for c, b in self.box.items()}

    def cast(self, child, box, name):
        """How far out the shape is from one side when it fills this box: (the spots it covers along both axes, their numbers)."""
        axis, sign = VIEWS[name]
        i, j = (k for k in range(3) if k != axis)
        u, v = self.seen[name][:2]
        size = box[1] - box[0]
        a, b = (np.floor((spots - box[0, k]) / size[k] * FINE).astype(int) for spots, k in ((u, i), (v, j)))
        x, y = (slice(np.searchsorted(s, 0), np.searchsorted(s, FINE)) for s in (a, b))
        return (x, y), (box[0, axis] if sign > 0 else -box[1, axis]) + self.portraits[child][name][a[x][:, None], b[y]] * size[axis]

    def whole(self, child, box):
        out = {}
        for name in self.sides:
            out[name] = np.full(self.air[name].shape, -np.inf)
            where, m = self.cast(child, box, name)
            out[name][where] = m
        return out

    def spots(self, name, most, where=...):
        """The price of each spot from one side when the outermost shape is there."""
        weight, square, window = (self.seen[name][k][where] for k in (3, 4, 5))
        e = (most - self.flat[name][where]) * square
        paid = np.where(window, np.clip((e - FRONT[0]) / FRONT[1], 0, 1) * OPEN, np.clip((e - FRONT[0]) / FRONT[1], 0, FRONT[2]) + np.clip((-e - BACK[0]) / BACK[1], 0, BACK[2]))
        return np.where(self.air[name][where], np.where(most > -np.inf, np.where(window, OPEN, AIR), 0), paid) * weight

    def others(self, *children):
        """From every side the outermost of all other shapes, and the price of each spot with them alone."""
        rows = [m for c, m in self.maps.items() if c not in children]
        rest = {name: np.max([m[name] for m in rows], 0) for name in self.sides}
        return rest, {name: self.spots(name, rest[name]) for name in self.sides}

    def gain(self, others, child, box):
        """How much the price of the car changes when this shape joins the others and fills this box: below zero is better."""
        (rest, paid), out = others, 0.
        for name in self.sides:
            where, m = self.cast(child, box, name)
            out += (self.spots(name, np.maximum(rest[name][where], m), where) - paid[name][where]).sum()
        return out

    def price(self):
        return sum(p.sum() for p in self.others()[1].values())

    def worth(self, child):
        """How much the price of the car would rise without this shape."""
        return -self.gain(self.others(child), child, self.box[child])

    def bare(self):
        """{side: the share of its sheet metal without a shape near it}. Edges, pillars and roll bars do not count."""
        rest, out = self.others()[0], {}
        window = np.lib.stride_tricks.sliding_window_view
        for name in self.sides:
            deep, weight, glass = (self.seen[name][k] for k in (2, 3, 5))
            wide = np.full((deep.shape[0] + 4, deep.shape[1] + 4), -np.inf)
            wide[2:-2, 2:-2] = np.where(glass, -np.inf, deep)
            around = window(wide, (5, 5))
            sheet = np.isfinite(around.min((2, 3))) & (weight > .7)
            sheet[sheet] = (around.max((2, 3))[sheet] - around.min((2, 3))[sheet]) < .20
            if name != "top" and sheet.any():       # what lies deep behind, a rear window over the trunk, is another place
                sheet &= deep > np.quantile(deep[sheet], .95) - .40
            if sheet.sum() >= 60:
                out[name] = float((np.abs(rest[name][sheet] - deep[sheet]) > SHOWS).mean())
        return out

    def put(self, child, box):
        self.box[child] = np.array(box, float)
        self.maps[child] = self.whole(child, self.box[child])

    def move(self, child, room, least, ways=None, rounds=3, steps=STEPS):
        """Move the limits of one shape while the price falls. room: (lowest, highest) box for its (lowest, highest) corner. least: how thin it may get. ways: pairs of an axis and "low", "high", "both", or
        "wide": both, away from each other."""
        others, box = self.others(child), self.box[child].copy()
        start, best = box.copy(), self.gain(others, child, box)
        for _ in range(rounds):
            before = best
            for axis, side in ways or FREE:
                found = None
                for d in (d * sign for d in steps for sign in (1, -1)):
                    new = box.copy()
                    new[:, axis] += {"low": (d, 0), "high": (0, d), "both": (d, d), "wide": (-d, d)}[side]
                    if (new < room[0] - 1e-9).any() or (new > room[1] + 1e-9).any() or new[1, axis] - new[0, axis] < least[axis]:
                        continue
                    p = self.gain(others, child, new) + 5 * np.abs(new - start).sum()           # without a gain it stays where it is
                    if p < best - .2:
                        best, found = p, new
                if found is not None:
                    box = found
            if best > before - .5:
                break
        self.put(child, box)
        return best

    def seed(self, child, room, least, tries=36, best=3, hint=None):
        """Would a shape be of more use elsewhere? It goes to each of some spots without a shape on trial, grows from the best of them, and stays where it is worth most. Gives back how much."""
        others, old, rows = self.others(child), self.box[child].copy(), []
        for name in self.sides:
            axis, sign = VIEWS[name]
            u, v, deep, weight, _, window = self.seen[name]
            i, j = (k for k in range(3) if k != axis)
            bare = np.argwhere(~self.air[name] & ~window & (others[0][name] < self.flat[name] - .1) & (weight > .5))
            for a, b in bare[np.linspace(0, len(bare) - 1, min(tries, len(bare))).astype(int)] if len(bare) else ():
                outer, box = deep[a, b], np.zeros((2, 3))
                box[:, i], box[:, j] = u[a] + np.array((-.15, .15)), v[b] + np.array((-.12, .12))
                box[:, axis] = (outer - .15, outer) if sign > 0 else (-outer, .15 - outer)
                if child in CENTRAL:
                    box[:, 0] = np.abs(box[:, 0]).max() * np.array((-1, 1))
                box = np.clip(box, room[0], room[1])
                if (box[1] - box[0] >= least).all():
                    rows.append((self.gain(others, child, box), len(rows), box))
        found = [(self.gain(others, child, old), old)]
        for box in [row[2] for row in sorted(rows, key=lambda row: row[:2])[:best]] + ([hint] if hint is not None else []):
            self.put(child, box)
            found.append((self.move(child, room, least, ways=EVEN if child in CENTRAL else None), self.box[child].copy()))
        price, box = min(found, key=lambda row: row[0])
        self.put(child, box)
        return -price


def lower(shape, box, seen):
    """A box around the whole car is not higher than what one sees where it is highest. An open car has nothing in the air over its seats."""
    s = Snug({0: box}, {0: shape}, {"top": seen["top"]})
    deep, own = seen["top"][2], s.maps[0]["top"]
    under = deep[np.isfinite(deep) & (own > box[1][2] - .1 * (box[1][2] - box[0][2]))]
    if len(under):
        box[1][2] = np.clip(np.quantile(under, .75) + .03, box[0][2] + .3, box[1][2])
    return box


def around(child, box, shape, hood, seen):
    """Number 0, the box around the whole car, and 13, its rough form: beside the car as the Phoenix's are, or as near as wide arches allow."""
    low, high = box
    for name in ("right", "left"):
        u, v, deep = seen[name][:3]
        y, z = low[1] + np.array((.33, .64)) * (high[1] - low[1]), low[2] + np.array((.2, .75)) * (high[2] - low[2])
        side = deep[np.ix_((u >= y[0]) & (u <= y[1]), (v >= z[0]) & (v <= z[1]))]             # between the wheels
        side = side[np.isfinite(side)]
        every = deep[:, (v >= z[0]) & (v <= z[1])]
        every = every[np.isfinite(every)]
        if len(side) < 12:
            continue
        side, wide = np.median(side), np.quantile(every, .9)
        new = max(side, min(wide, side + .08), .75 * wide) + .02
        if name == "right":
            high[0] = min(high[0], new)
        else:
            low[0] = max(low[0], -new)
    low, high = lower(shape, [low, high], seen)
    if child == 0 and hood is not None:             # the big box is lower in front, over the hood
        high[2] = np.clip(low[2] + (hood + .02 - low[2]) / NOSE, low[2] + .3, high[2])
    return low, high


def reach(seen):
    """(lowest, highest) corner of what one sees of a car."""
    low, high = np.full(3, np.inf), np.full(3, -np.inf)
    for name, (axis, sign) in VIEWS.items():
        i, j = (k for k in range(3) if k != axis)
        deep = seen[name][2]
        there = np.isfinite(deep)
        for k, spots, hit in ((i, seen[name][0], there.any(1)), (j, seen[name][1], there.any(0))):
            low[k], high[k] = min(low[k], spots[hit].min() - CELL / 2), max(high[k], spots[hit].max() + CELL / 2)
    return low, high


def settle(want, faces, seen, drawn, panes, hinges, floor, margins, cabin=None):
    """The limits of all shapes of a car, laid on what one sees of it. want: {shape: (lowest, highest)}, as collision.plan stretches them. faces: {shape: its triangles on the donor}. seen: count().
    drawn: the joints that carry a door, a lid or a bumper of this car. panes: the joints that carry glass. hinges: {shape: where its joint is}. floor: nothing goes lower. margins: {shape: the margin
    of its corners}, it stays thicker than that. cabin: how far the rear of the body may reach ahead and the front back, or people in the car sit in a wall and no bullet gets to them."""
    faces, best, least = {c: portrait(t) for c, t in faces.items()}, None, np.inf
    for order, above in TRIES:
        u, v, deep, weight, *rest = seen["top"]
        s = _lay(order, want, faces, {**seen, "top": (u, v, deep, weight * above, *rest)}, drawn, panes, hinges, floor, margins, cabin)
        bare = s.bare()                         # from above less: a wing or a running board may have none
        bare = max((x for side, x in bare.items() if side != "top"), default=0) + .5 * bare.get("top", 0)
        if bare < least:
            best, least = s, bare
        if least <= BARE:
            break
    return best


def _lay(order, want, faces, seen, drawn, panes, hinges, floor, margins, cabin):
    """settle(), with one order of the shells."""
    want = {c: np.array(b, float) for c, b in want.items()}
    big = {c: want.pop(c) for c in (0, 13) if c in want}
    glass = {c: want.pop(c) for c, name in WINDOWS.items() if c in want and name in panes}          # they lie where the car has its glass
    low, high = reach(seen)
    low[2] = max(low[2], floor)
    s = Snug(want, faces, seen)
    least = {c: np.minimum(np.maximum(.06, 3 * margins.get(c, 0)), np.maximum(b[1] - b[0], .004)) for c, b in want.items()}
    whole = np.array((low - (.02, .02, 0), high + .02))
    middle, half = (low + high) / 2, (high - low) / 2
    homes = {c: whole.copy() for c in order}           # the front stays in front and a wing on its side
    rear, front = cabin[:2] if cabin else (want[1][1, 1] + .1, want[3][0, 1] - .1) if {1, 3} <= set(want) else (middle[1], middle[1])
    homes[1][1, 1], homes[3][0, 1] = np.clip((rear, front), *(middle[1] + half[1] * np.array((-.7, .7))))
    homes[2][:, 1] = middle[1] - .65 * half[1], middle[1] + .65 * half[1]
    homes[36][1, 0], homes[37][0, 0] = middle[0] - .3 * half[0], middle[0] + .3 * half[0]          # along the car a wing goes where it is needed: a car with four doors has nothing else for the rear ones
    for c in CENTRAL:
        homes[c][:, 0] = np.abs(whole[:, 0]).max() * np.array((-1, 1))

    def hide(child):
        """Inside the body, where nobody sees it."""
        a, b = s.box[2 if child in (*DOORS, 43, 46) else 3 if child in (34, 38, 39, 40, 42, 45) else 1]
        middle = (a + b) / 2
        if child in DOORS or child in (43, 46):         # a door that is not there still turns when somebody gets in: close to its hinge it does not go far
            middle[0] = np.sign(hinges[child][0]) * max(abs(a[0]), abs(b[0])) * .75
            middle[1] = np.clip(hinges[child][1], a[1] + .1, b[1] + .3)
        middle[2] = a[2] + .3 * (b[2] - a[2])
        half = np.minimum((want[child][1] - want[child][0]) / 2, np.maximum(.05, least[child] / 2))
        s.put(child, (middle - half, middle + half))

    away = [c for c, name in {**DOORS, **WINDOWS}.items() if c in want and name not in (drawn if c in DOORS else panes)]
    for c in away:
        hide(c)
    parts = [c for c in PANELS if c in want and c not in away]
    for c in parts:                                     # they stay with what is drawn: 8 cm over its edges, 30 the way they look
        axis, sign = PANELS[c]
        more = np.full((2, 3), .08)
        more[1 if sign > 0 else 0, axis] = .30
        homes[c] = np.array((np.minimum(np.maximum(want[c][0] - more[0], whole[0]), want[c][0]), np.maximum(np.minimum(want[c][1] + more[1], whole[1]), want[c][1])))
    for sweep in range(2):
        for c in parts:
            axis, sign = PANELS[c]
            s.move(c, homes[c], least[c], ways=[(axis, "high" if sign > 0 else "low"), *((k, side) for k in range(3) if k != axis for side in ("low", "high"))], rounds=2)
        for c in order:
            if c in want:
                if not sweep:
                    box = np.clip(s.box[c], *homes[c])
                    s.put(c, (np.minimum(box[0], box[1] - least[c]), box[1]))
                s.move(c, homes[c], least[c], ways=EVEN if c in CENTRAL else None)

    def twin(child):
        """What is good for one side is mostly good for the other: where the shape of the other side is, mirrored."""
        other = s.box.get({36: 37, 37: 36, 41: 44, 44: 41}.get(child))
        if other is not None:
            other = np.clip(np.array(((-other[1, 0], *other[0, 1:]), (-other[0, 0], *other[1, 1:]))), *homes[child])
            if (other[1] - other[0] >= least[child]).all():
                return other

    for c in DOORS:
        if c in parts and (other := twin(c)) is not None and s.gain(s.others(c), c, other) < -s.worth(c):
            s.put(c, other)
    for c in sorted((c for c in order if c in want), key=s.worth):         # the one with the least work first
        if s.seed(c, homes[c], least[c], hint=twin(c)) < 8:
            hide(c)
            away.append(c)
    for c in order:
        if c in want and c not in away:
            s.move(c, homes[c], least[c], ways=EVEN if c in CENTRAL else None, rounds=2)
    for c in away:                                      # the body has moved since
        hide(c)
    for c in (*INSIDE, *SEATS):
        if c in want:
            s.move(c, s.box[c], least[c], ways=[(k, side) for k in range(3) for side in ("low", "high")], rounds=2)
    for c, axis in TRINKETS.items():                    # they keep their size
        if c in want:
            near = np.array((np.minimum(np.maximum(s.box[c][0] - .6, whole[0]), s.box[c][0]), s.box[c][1] + .6))
            s.move(c, near, least[c], ways=[(k, "both") for k in (axis, *(k for k in range(3) if k != axis))], steps=(.5, .35, *STEPS))
            if s.worth(c) < -.5:                        # it only hangs in the air
                hide(c)
    for c, box in big.items():
        s.box[c] = np.array(around(c, box, faces[c], s.box[7][1][2] if 7 in want else None, seen))
    s.box.update(glass)
    return s
