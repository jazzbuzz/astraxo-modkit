"""The model of a car that bends in a crash: what is tied to what (Astra XO Modkit, GPL-3.0-only).

dents.py has the cage: 848 points and 217 boxes with eight corners each. It consists of 42 pieces that share no corner: the body, both lids, the doors, bumpers, wings, engine, exhaust, rear axle and seats.
All that opens or turns is there twice, at exactly the same places, and the pieces of doors, engine, exhaust and axle are copies of boxes of the body. Everything else in a car hangs in these boxes by an
ANCHOR, the same eight bytes as slot 17 of a vertex: the number of a box, and three times 16 bits, how far it lies between the sides of the box.

The start of the file with the physics has a record of all that (+0xa0), found on 29 December 2026 in the Phoenix's own file. Each list is a pointer and how many there are:

  +0x20  295 joints, 48 bytes: flags, the joint above, the piece it hangs on, its own piece, its anchor (65535 instead of a box: it only follows the joint above), its place, how it is turned
  +0x30   42 pieces, +0x50 and +0x60 the boxes, which corners and which neighbours: only numbers
  +0x40  848 points of the cage once more, as x, y, z
  +0x70  776 anchors: every corner that is not one of the body's hangs in a box of another piece, hood, trunk and door frames in the body, a door in its frame, the back of a seat in the seat
  +0x90   29 shapes for walls and bullets, 48 bytes: their number (+12), how many corners (+32) and the first of them (+34)
  +0xa0  941 anchors of the corners of these shapes, +0xb0 the same pulled in by the margin
  +0xd0  217 times the room a box fills (lowest and highest x, y, z), +0x100 the room of the whole cage
  +0xf0    6 soft bodies the game really bends: body, hood, bumpers, wings, with the weight and stiffness of each corner. They stay the Phoenix's: only how far a corner went is carried over

In the Phoenix all of it agrees to 0.02 mm. The modkit moved joints and one copy of the points and left the rest as it was. So the game took doors, hood and trunk for torn off: in the first moment of a
crash each jumped back by as much as its hinge had been moved, up to 70 cm (measured in the game on 29 December 2026). Here all of it is made anew when a car is finished.

The same day the driver of a jeep sat under the floor after the first hit, on the seat of the Phoenix, 77 cm too low: seats and floor get their places when the package is made, and that was after all
this. follow() does it again then, check() finds every joint a crash would pull away. A joint its box cannot reach (an exhaust at the other side, an indicator in the grille while the bumper lies below)
jumped to the nearest spot of the box, up to a metre. Such a joint now hangs where the joint above it hangs, in the end in the body, whose boxes hold the whole car. And one that still stands where the
Phoenix has it, because this car has no such part, goes to the spot of its box: a number plate, a fuel cap, a spoiler.

NEVER take the box away from a joint that has one in the Phoenix. For three hours of 29 December 2026 such joints had none, as 112 joints of the Phoenix do (wheels, window panes, the steering wheel). The
game asks for the box of the others without looking: it took box 65535 out of the list, and was gone, six times in an hour and a half, in the middle of a drive or some seconds after a car had appeared.
The first number of a joint, read off the Phoenix: 1 it has an anchor, 2 it is in a piece that opens or turns, 4 a hinge on the body, 1024 its own piece turns, and every joint without an anchor has 512.
A joint hangs on the piece of the joint above it, or on that joint's own one.

A lid is held by a latch on the lid and a lock on the body, 1 cm apart. They belong to the end of the lid, seen from its hinge.
"""
import struct

import numpy as np

from dents import Cage, pieces, unpack, weights

CATCHES = {"bonnet": ("bonnet_latch", "bonnet_lock"), "boot": ("boot_latch", "boot_lock", "boot_breakin")}         # hinge: the latch, the lock, and what lies beside the lock
FREE = ("bumper_f", "bumper_r", "wing_lf", "wing_rf", "fuel_door")          # joints with a piece of their own that nobody else gives a place
CARRIERS = ("sus_dw_classic_small_lf", "sus_dw_classic_small_rf", "sus_classic_r", "spacer_sus_lf", "spacer_sus_rf", "spacer_sus_lr", "spacer_sus_rr",
            "wheel_lr_drive", "wheel_rr_drive", "axle_lookat_lr", "axle_r")          # what the wheels hang on. The first dent must not move it by more than the dent, or the wheels stand beside their places
NEAR = .002                     # metres between a joint and its anchor that do not count
MOST = .02                      # metres a joint may be away from its anchor in a finished car, see check()
NONE = 65535
ANCHOR, INNER, LONE = 1, 2, 512
BOXED = 0x20ffff0000007fe000000ffd020497f93fffff50bfffaedffffffbfd6f57ff75087fffffe          # one bit for each of the 295 joints of the Phoenix: has it a box there?
CABIN = "steer_parent", "steeringcolumn", "steeringwheel", "seat_base_lf_mover", "seat_base_rf_mover", "gas_mover", "brake_mover", "shifter_arm"          # these, the seats and all that hangs on them
                                # get their places when the package is made, see seat_group.py
HELD = (*CARRIERS, "bodyshell", "windscreen")          # what the cage of the body reaches for, besides the sheet metal: the last two say where the roof is, and with it the heads
UNSEEN = "shock_", "damper_", "driveshaft_", "deform_skinbone_"         # the ends of the Phoenix's dampers, shafts and rubber parts: no car of ours draws them
LISTS = {"joints": 0x20, "points": 0x40, "corners": 0x70, "shapes": 0x90, "outer": 0xA0, "inner": 0xB0, "rooms": 0xD0}


def record(fragment):
    """{list: (where it lies, how many)}, or None: only the file with the physics has it. "room" is where the room of the whole cage is."""
    v = fragment.v
    if not struct.unpack_from("<Q", v, 0xA0)[0]:
        return None
    at = fragment.ptr(0xA0)
    out = {name: (fragment.ptr(at + k), struct.unpack_from("<H", v, at + k + 8)[0]) for name, k in LISTS.items()}
    out["room"] = fragment.ptr(at + 0x100), 1
    return out


def parts(fragment):
    """[(can it turn, its copy, how many boxes, the first of them)] of the pieces, eight bytes each. 65535: there is no copy."""
    level = fragment.ptr(16)
    many, = struct.unpack_from("<H", fragment.v, level + 0x108)
    at = fragment.ptr(level + 0x100)
    return [struct.unpack_from("<4H", fragment.v, at + 8 * i) for i in range(many)]


class Ties:
    """What the donor ties to what."""

    def __init__(self, fragment):
        found, v = record(fragment), fragment.v
        if not found:
            raise ValueError("No list of the joints beside the damage cage")
        at, many = found["joints"]
        self.joints = [(struct.unpack_from("<Q", v, at + 48 * i + 8)[0], struct.unpack_from("<H", v, at + 48 * i + 6)[0]) for i in range(many)]          # (anchor, its own piece)
        self.marks = [struct.unpack_from("<3H", v, at + 48 * i)[::2] for i in range(many)]           # (what it is, the piece it hangs on)
        self.corners, self.outer = (np.frombuffer(bytes(v[a:a + 8 * n]), "<u8").copy() for a, n in (found["corners"], found["outer"]))
        self.parts = parts(fragment)


def places(fragment, many):
    """Where the joints of a car file are, from its inverse matrices."""
    at = fragment.ptr(fragment.ptr(fragment.draw + 24) + 48)
    m = np.frombuffer(bytes(fragment.v[at:at + 64 * many]), "<f4").reshape(-1, 4, 4)[:, :, :3].astype(float)
    return -np.einsum("ij,ijk->ik", m[:, 3], np.linalg.inv(m[:, :3]))


class Tie:
    """The joints of one car in the cage around it (dents.Wrap, with .ties of the donor)."""

    def __init__(self, wrap, bones, now, settled=False):
        """settled: every joint stays where it is, only what ties it is made anew."""
        self.wrap, self.names = wrap, [b["name"] for b in bones]
        self.number = {name: i for i, name in enumerate(self.names)}
        self.above = [b["parent"] for b in bones]
        self.before, self.now = np.array([b["pivot"] for b in bones], float), now
        self.piece = pieces(wrap.elements)
        self._cages, self.want = {}, {}
        self._seats()
        wrap.tie()
        self._turning()
        if not settled:
            self._catches()
            for i, (value, own) in enumerate(wrap.ties.joints):
                name = self.names[i]                        # idle: a hinge or an engine that still stands where the Phoenix has it, because this car has no such part or its floor is higher
                idle = own != NONE and name not in CARRIERS and not name.startswith("seat_") and np.abs(now[i] - self.before[i]).max() <= 1e-4
                if (idle or name in FREE) and self._box(i) is not None and self._nearest(i, now[i])[2] > NEAR:
                    self.want[i] = wrap.spots([value])[0]
        self.value, self.place, self.gap, self.hangs = {}, {}, {}, {}
        self.inner = {hangs for (mark, hangs), (_, own) in zip(wrap.ties.marks, wrap.ties.joints) if own == NONE and mark & INNER}
        carries, still = self._carries(), set() if settled else self._still()
        for i, (value, _) in enumerate(wrap.ties.joints):   # parents come first
            if self._box(i) is None:
                continue
            up, ways = self.above[i], self._ways(i)
            pair = i in still and up in self.place and np.abs(self.before[i] - self.before[up]).max() <= 1e-4
            if pair and up in self.want:
                self.want[i] = self.place[up]               # the sheet metal of a lid lies on its hinge, whatever moves the two
            want = self.want.get(i, now[i])
            best = (*self._in(ways[0], want), ways[0])
            if best[2] > NEAR and i not in carries:
                if i in still and not pair:
                    want = self.want[i] = wrap.spots([value])[0]            # this car has no such part: it goes where its box has it, nobody sees that
                    ways = [wrap.ties.marks[i][1]]
                best = min(((*self._in(piece, want), piece) for piece in ways), key=lambda found: (found[2] > NEAR, found[2] if found[2] > NEAR else 0))
                if best[2] > NEAR and not settled and self.names[i].startswith(UNSEEN):
                    want = self.want[i] = best[1]
                    best = (*self._in(best[3], want), best[3])
            self.value[i], here, self.gap[self.names[i]], self.hangs[i] = best
            self.place[i] = want if best[2] <= NEAR else here

    def ways(self):
        """{joint: how far it has to move in the skeleton}, for the few that belong to the cage and not to something one sees."""
        return {self.names[i]: self.place[i] - self.now[i] for i in self.want}

    def cage(self, box):
        """The piece a box belongs to."""
        piece = self.piece[box]
        if piece not in self._cages:
            self._cages[piece] = Cage({k: self.wrap.nodes[self.wrap.elements[k]] for k in np.flatnonzero(self.piece == piece).tolist()})
        return self._cages[piece]

    def _box(self, i):
        box = self.wrap.ties.joints[i][0] & 0xFFFF
        return box if box < len(self.wrap.elements) else None

    def _nearest(self, i, point):
        """(anchor, its place, metres to the point) in the piece joint i hangs on."""
        value = int(self.cage(self._box(i)).nearest(np.asarray(point, float)[None])[0][0])
        here = self.wrap.spots([value])[0]
        return value, here, float(np.linalg.norm(here - point))

    def _in(self, part, point):
        """(anchor, its place, metres to the point) in a piece, by its number in the list of the pieces."""
        value = int(self.cage(self.wrap.ties.parts[part][3]).nearest(np.asarray(point, float)[None])[0][0])
        here = self.wrap.spots([value])[0]
        return value, here, float(np.linalg.norm(here - point))

    def _ways(self, i):
        """The pieces joint i can hang on, the best one first: the one it has in the Phoenix, or where the joint above it hangs now if they hang together there. Then those of all joints above, up to the body."""
        marks, up = self.wrap.ties.marks, self.above[i]
        ways = [self.hangs[up] if up in self.hangs and marks[up][1] == marks[i][1] else marks[i][1]]
        while up is not None:
            if up in self.hangs and self.hangs[up] not in ways:
                ways.append(self.hangs[up])
            up = self.above[up]
        return ways

    def _still(self):
        """The joints nobody gave a place on this car: they stand where the Phoenix has them, or they went along with the joint above them, a lid, a door or a bumper with a piece of its own.
        Never the glass of a lamp that has its place, or what turns with a wheel, and never what moves with people: seats, pedals, steering, and all that hangs on them. A lamp or a visor in the roof is not
        one of those, the roof of a low car is under them."""
        table, cabin, out = self.wrap.ties, set(), {i for i, up in enumerate(self.above) if up is None}
        for i, up in enumerate(self.above):                 # parents come first
            if up is None:
                continue
            if self.names[i] == "interior":
                continue
            if self.names[i] in CABIN or self.names[i].startswith("seat_") or up in cabin:
                cabin.add(i)
                continue
            own = table.joints[up][1]
            inside = own < len(table.parts) and table.marks[i][1] in self._twins(own)
            way, along = self.now[i] - self.before[i], self.now[up] - self.before[up]
            if np.abs(way).max() <= 1e-4 or (up in out or inside) and np.abs(way - along).max() <= 1e-4:
                out.add(i)
        return out

    def _carries(self):
        """The joints that have a piece of their own, and all above them. They need their anchor."""
        out = set()
        for i, (_, own) in enumerate(self.wrap.ties.joints):
            while own != NONE and i is not None and i not in out:
                out.add(i)
                i = self.above[i]
        return out

    def _corners(self, part):
        """The corners of a piece, from its number in the list of the pieces."""
        _, _, many, first = self.wrap.ties.parts[part]
        return np.unique(self.wrap.elements[first:first + many])

    def _twins(self, part):
        """A piece and its copy."""
        return [p for p in (part, self.wrap.ties.parts[part][1]) if p < len(self.wrap.ties.parts)]

    def _seats(self):
        """The pieces of a seat go where the seat has gone, both copies of them. The one that holds the others reaches around all that hangs in it: the floor may have moved another way than the seat."""
        wrap, inside = self.wrap, {}
        for i, (_, own) in enumerate(wrap.ties.joints):
            if self.names[i].startswith("seat_") and own < len(wrap.ties.parts):
                for part in self._twins(own):
                    mine = self._corners(part)
                    wrap.nodes[mine] = wrap.stock[mine] + self.now[i] - self.before[i]
                    inside.setdefault(wrap.ties.marks[i][1], []).append(wrap.nodes[mine])
        for i, (_, hangs) in enumerate(wrap.ties.marks):
            if hangs in inside:
                inside[hangs].append(self.now[i][None])
        for part, points in inside.items():
            if not part:                    # the body
                continue
            low, high = np.concatenate(points).min(0), np.concatenate(points).max(0)
            for part in self._twins(part):
                mine = self._corners(part)
                a, b = wrap.nodes[mine].min(0), wrap.nodes[mine].max(0)
                c, d = np.where(low < a - 1e-4, low - .01, a), np.where(high > b + 1e-4, high + .01, b)
                if (c != a).any() or (d != b).any():
                    wrap.nodes[mine] = (wrap.nodes[mine] - a) * (d - c) / np.maximum(b - a, 1e-6) + c

    def _turning(self):
        """A joint with a piece of its own that hangs in another one, like the rear axle under a car whose floor is higher than the Phoenix's: that piece is pulled around it, and all pieces that are copies.
        Never those of a door: the sheet metal of this car hangs in them."""
        wrap, table = self.wrap, self.wrap.ties
        for i, (_, own) in enumerate(table.joints):
            hangs = table.marks[i][1]
            if own == NONE or not 0 < hangs < len(table.parts) or self.names[i].startswith(("seat_", "door_")) or self._nearest(i, self.now[i])[2] <= NEAR:
                continue
            model = wrap.stock[self._corners(hangs)]
            alike = [p for p in range(1, len(table.parts)) if len(self._corners(p)) == len(model) and np.abs(wrap.stock[self._corners(p)][:, None] - model[None]).max(2).min(1).max() < 1e-4]
            here = np.array([self.now[k] for k in range(len(self.now)) if table.marks[k][1] in alike])
            points = np.concatenate([here + step for step in np.array(list(np.ndindex(2, 2, 2))) * .04 - .02])
            _, _, many, first = table.parts[hangs]
            mine = self._corners(hangs)
            wrap._pull(list(range(first, first + many)), mine, points, points[:0])
            for p in alike:
                other = self._corners(p)
                wrap.nodes[other] = wrap.nodes[mine[np.abs(wrap.stock[other][:, None] - wrap.stock[mine][None]).max(2).argmin(1)]]
            wrap.tie()
            self._cages = {}

    def _catches(self):
        for hinge, (latch, lock, *beside) in CATCHES.items():
            if not {hinge, latch, lock} <= self.number.keys() or None in (self._box(self.number[latch]), self._box(self.number[lock])):
                continue
            a, b = self.number[latch], self.number[lock]
            mine = self.wrap.nodes[np.unique(self.wrap.elements[self.piece == self.piece[self._box(a)]])]
            there = mine.min(0) + mine.max(0) - self.now[self.number[hinge]]        # the hinge, seen in a mirror in the middle of the lid
            for _ in range(20):             # from one to the other, until they are as close as lid and body come
                here = self._nearest(a, there)[1]
                there = self._nearest(b, here)[1]
                if np.linalg.norm(here - there) < 1e-5:
                    break
            self.want[a], self.want[b] = here, there
            for name in beside:
                if name in self.number:
                    self.want[self.number[name]] = self._nearest(self.number[name], there + self.before[self.number[name]] - self.before[b])[1]


def settle(fragment, bones, wrap):
    """Joints that belong to the cage go to their places in it. bones: the skeleton of the donor as it was. wrap: the cage around this car, see donor_deformation.wrapped().
    Every one of the three files goes through here, a joint has to be at the same place in all of them, and before collision.fit(), the shapes lie on the joints. Gives back the Tie for write()."""
    from running_gear import Gear
    # Under a high body the cage is pulled around the axles (_turning), and it would be pulled a little further with every file: then a joint came out at another place in each. So all three begin with the same cage.
    untouched = vars(wrap).setdefault("untouched", (wrap.nodes.copy(), None if wrap.corners is None else wrap.corners.copy()))
    wrap.nodes, wrap.corners = (None if part is None else part.copy() for part in untouched)
    tie = Tie(wrap, bones, places(fragment, len(bones)))
    Gear(fragment, bones).shift(tie.ways())
    return tie


def write(fragment, bones, tie):
    """The whole record of the file with the physics, once nothing else of the car changes any more."""
    from collision import HULL, Hull
    from running_gear import Gear
    wrap, found, v = tie.wrap, record(fragment), fragment.v
    want = {"joints": len(bones), "points": len(wrap.nodes), "corners": len(wrap.corners), "outer": len(wrap.ties.outer), "inner": len(wrap.ties.outer), "rooms": len(wrap.elements)}
    if not found or any(found[name][1] != many for name, many in want.items()):
        raise ValueError("Another record of what bends in a crash")
    wrap.write(v)
    put = lambda name, values: v.__setitem__(slice(found[name][0], found[name][0] + len(values)), values)
    put("corners", wrap.corners.astype("<u8").tobytes())
    room = lambda low, high: np.concatenate([low, low[..., :1], high, high[..., :1]], -1).astype("<f4").tobytes()
    boxes = wrap.nodes[wrap.elements]
    put("rooms", room(boxes.min(1), boxes.max(1)))
    put("room", room(wrap.nodes.min(0), wrap.nodes.max(0)))
    for i, value in tie.value.items():
        (mark, theirs), hangs, at = wrap.ties.marks[i], tie.hangs[i], found["joints"][0] + 48 * i
        if hangs != theirs:
            mark = mark & ~INNER | (INNER if hangs in tie.inner else 0)
        struct.pack_into("<H", v, at, mark)
        struct.pack_into("<H", v, at + 4, hangs)
        struct.pack_into("<Q3f", v, at + 8, value, *tie.place[i])
    gear = Gear(fragment, bones)
    for k in range(found["shapes"][1]):
        row = found["shapes"][0] + 48 * k
        child, (many, first) = struct.unpack_from("<H", v, row + 12)[0], struct.unpack_from("<2H", v, row + 32)
        if v[gear.body[child] + 16] != HULL:
            continue
        shape, (turn, where) = Hull(fragment, gear.body[child]), gear.place(child)
        if many != shape.count or first + many > len(wrap.ties.outer):
            raise ValueError("Another list of the shapes that bend in a crash")
        cage = tie.cage(int(wrap.ties.outer[first] & np.uint64(0xFFFF)))
        for name, corners in (("outer", shape.corners()), ("inner", shape.pulled())):
            at = found[name][0] + 8 * first
            v[at:at + 8 * many] = cage.nearest(corners @ turn + where)[0].astype("<u8").tobytes()


def follow(fragment, bones, stock):
    """For a finished file in which joints were moved afterwards: seats, floor and steering wheel go to their places when the package is made (seat_group.translate). What belongs to them goes along, in each of
    the three files the bodies, that is what stops a bullet, and in the one with the physics all that ties them. bones: the skeleton of the donor as it was. stock: the donor's own file of the same kind."""
    from collision import HULL, Hull, fit
    from dents import Wrap, stored
    from running_gear import Gear
    gear, theirs, v = Gear(fragment, bones), Gear(stock, bones), fragment.v
    now, before, number = places(fragment, len(bones)), np.array([b["pivot"] for b in bones], float), {b["name"]: b["index"] for b in bones}
    want = {}
    for child, name in gear.joint.items():
        (turn, was), way = theirs.place(child), now[number[name]] - before[number[name]]
        if np.abs(gear.place(child)[1] - was - way).max() > 1e-4:
            struct.pack_into("<3f", v, gear.places + 64 * child + 48, *(was + way))
            if name.startswith("seat_") and v[gear.body[child] + 16] == HULL:           # as big as the Phoenix's again: with the rest of the car it was stretched to where the Phoenix has its seat
                corners = Hull(stock, theirs.body[child]).corners() @ turn + was + way
                want[child] = [corners.min(0), corners.max(0)]
    fit(fragment, bones, want)
    Gear(fragment, bones).settle()
    found = record(fragment)
    if not found:
        return None
    wrap, (_, nodes, boxes) = Wrap(stock.v, Ties(stock)), stored(v)
    if nodes.shape != wrap.nodes.shape or (boxes != wrap.elements).any() or found["corners"][1] != len(wrap.corners):
        raise ValueError("Another damage cage")
    wrap.nodes = np.array(nodes, float)
    wrap.corners = np.frombuffer(bytes(v[found["corners"][0]:found["corners"][0] + 8 * len(wrap.corners)]), "<u8").copy()
    tie = Tie(wrap, bones, now, settled=True)
    write(fragment, bones, tie)
    return tie


def check(fragment, bones, most=MOST):
    """{joint: metres} for all that jumps away by more than `most` at the first dent of a finished car, {} when nothing does, and for a file without the physics.
    A joint with an anchor has to be where that leads and where the record says, one without an anchor needs one above it that stays, and a body has to be at its joint. Without a limit is what has no box
    although the Phoenix has one there: the game does not only pull that away, it ends."""
    from dents import stored
    from running_gear import Gear
    found, v = record(fragment), fragment.v
    if not found:
        return {}
    _, nodes, boxes = stored(v)
    now, (rows, many), far, free = places(fragment, len(bones)), found["joints"], {}, set()
    for b in bones[:many]:
        i, at = b["index"], rows + 48 * b["index"]
        mark, value = struct.unpack_from("<H", v, at)[0], np.array(struct.unpack_from("<Q", v, at + 8), "<u8")
        box, there = int(value[0]) & 0xFFFF, [np.array(struct.unpack_from("<3f", v, at + 16))]
        lost = many == 295 and box >= len(boxes) and bool(BOXED >> i & 1)
        if lost:
            free.add(i)
        if lost or (box < len(boxes)) != bool(mark & ANCHOR) or b["parent"] in free and box < len(boxes) or b["parent"] is not None and box >= len(boxes) and not mark & LONE:
            far[b["name"]] = float("inf")
            continue
        if box < len(boxes):
            number, t = unpack(value)
            there.append((weights(t)[:, :, None] * nodes[boxes[number]]).sum(1)[0])
        elif b["parent"] is not None:
            free.add(i)
        off = max(float(np.linalg.norm(p - now[i])) for p in there)
        if off > most:
            far[b["name"]] = off
    gear = Gear(fragment, bones)
    number = {b["name"]: b["index"] for b in bones}
    for child, name in gear.joint.items():
        off = float(np.linalg.norm(gear.place(child)[1] - now[number[name]]))
        if off > most and name != "chassis_dummy":          # that one lies beside its joint in the Phoenix, too
            far[name] = max(off, far.get(name, 0.))
    return far
