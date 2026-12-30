"""The wheels a car really rolls on, and the joints it really turns (Astra XO Modkit).

Beside its drawn shape a car file holds a physical one: 51 bodies for the Phoenix, one for each part that can move or break off. A wheel is a plain
round body there, type 8, with a radius and half a width. Every car made with Vehicle Forge kept the ones of the Phoenix, .324 m, so the game let a
monster truck and a kart roll on the same small wheel: big tyres stood in the road, small ones floated.

Where a part is lies in two places, which always have to agree: in the skeleton (joint_pose.py knows its tables) and in one matrix for each body.
Around all bodies there is a box, and a tree of boxes in 16 bits for quick searches. Both follow here.

Found on 28 December 2026 in the Phoenix's own file. dev/rig/README.md has the tables.

Two joints without any part of their own say where the roof is: "bodyshell" and "windscreen". Chest and head of everybody in the car are counted from them, not from the seat. They stayed where the
Phoenix has them, so in a tall car the driver lay on the back, with the head half a metre too low (found on 29 December 2026 by moving every other joint, the crash shape and the zero point of
the car in turn). config["gear"]["room"] takes them up with the seat.
"""
import math
import struct

import numpy as np

WHEEL = 8                       # the type of a round body
CORNERS = ("lf", "rf", "lr", "rr")
SQUASH = .324 / .329            # a tyre stands a little flat: the body of the Phoenix's wheel is that much smaller than what is drawn
FRONT = {"lf": "sus_dw_classic_small_lf", "rf": "sus_dw_classic_small_rf"}
REAR = "sus_classic_r"


class Gear:
    """The physical side of one car file. bones: its skeleton as reference_data has it."""

    def __init__(self, fragment, bones):
        from panels import read_groups
        self.f, self.v, self.bones = fragment, fragment.v, bones
        self.index = {b["name"]: b["index"] for b in bones}
        links = read_groups(fragment, bones)
        self.joint = {child: name for name, row in links.items() for child in row["children"]}
        self.count, = struct.unpack_from("<H", self.v, 54)
        self.children = fragment.ptr(40)
        self.whole = fragment.ptr(fragment.ptr(16) + 0x20)
        kind, = struct.unpack_from("<B", self.v, self.whole + 16)
        rows, = struct.unpack_from("<H", self.v, self.whole + 0x98)
        if kind != 6 or rows != self.count or set(self.joint) != set(range(self.count)):
            raise ValueError("Unexpected physical body of the donor")
        bodies = fragment.ptr(self.whole + 0x70)
        self.body = [fragment.ptr(bodies + 8 * i) for i in range(self.count)]
        if any(fragment.ptr(self.children + 80 * i + 48) != at for i, at in enumerate(self.body)):
            raise ValueError("The physical parts of the donor disagree")
        self.places = fragment.ptr(self.whole + 0x78)
        self.tree = fragment.ptr(self.whole + 0xA0)
        self.wheel = {}
        for child, name in self.joint.items():
            if name in {"wheel_" + c for c in CORNERS}:
                if struct.unpack_from("<BBH", self.v, self.body[child] + 16) != (WHEEL, 1, child):
                    raise ValueError("Unexpected shape of a wheel")
                self.wheel[name[6:]] = child
        if set(self.wheel) != set(CORNERS):
            raise ValueError("The donor has no four round wheels")

    # ------------------------------------------------------------ reading

    def _three(self, at):
        return np.array(struct.unpack_from("<3f", self.v, at), "f8")

    def place(self, child):
        """(turn, where) of a body on the car. A row of the matrix is an axis."""
        at = self.places + 64 * child
        return np.array([self._three(at + 16 * k) for k in range(3)]), self._three(at + 48)

    def radius(self, corner):
        return struct.unpack_from("<f", self.v, self.body[self.wheel[corner]] + 20)[0]

    def box(self, child):
        """What a body fills on the car."""
        turn, where = self.place(child)
        high, low = self._three(self.body[child] + 32), self._three(self.body[child] + 48)
        middle, half = (low + high) / 2 @ turn + where, (high - low) / 2 @ np.abs(turn)
        return middle - half, middle + half

    # ------------------------------------------------------------ changing

    def resize(self, corner, radius, half=None):
        """Another size for one wheel. Its weight stays, so its share in the weight of the car does, too."""
        if not (math.isfinite(radius) and .02 < radius < 5):
            raise ValueError("Impossible wheel size")
        child = self.wheel[corner]
        at, v = self.body[child], self.v
        half = struct.unpack_from("<f", v, at + 32)[0] if half is None else half
        struct.pack_into("<f", v, at + 20, radius)
        struct.pack_into("<4f", v, at + 32, half, radius, radius, half)
        struct.pack_into("<3f", v, at + 48, -half, -radius, -radius)
        round_, across = radius * radius / 2, (3 * radius * radius + 4 * half * half) / 12         # how hard it is to turn, for each kilogram
        struct.pack_into("<4f", v, at + 0x60, across, round_, across, math.pi * radius * radius * 2 * half)
        weight, = struct.unpack_from("<f", v, self.children + 80 * child + 44)
        struct.pack_into("<3f", v, self.children + 80 * child + 32, across * weight, round_ * weight, across * weight)

    def shift(self, moved):
        """Move joints, each by its own way: {name of the joint: (x, y, z)}. Nothing hangs along by itself, so name all of them.
        What a joint hangs on is read out of the file: the glass of a door may hang on the door itself by now (joint_pose.tie), and no longer on the joint that rolls it down."""
        moved = {self.index[name]: np.asarray(way, "f8") for name, way in moved.items() if np.abs(way).max() > 1e-7}
        if not moved:
            return
        f, v = self.f, self.v
        sk = f.ptr(f.draw + 24)
        descriptors, inverse, local = (f.ptr(sk + field) for field in (40, 48, 56))
        world = f.ptr(f.ptr(160) + 32) if struct.unpack_from("<Q", v, 160)[0] else None
        zero, parents = np.zeros(3), struct.unpack_from(f"<{len(self.bones)}H", v, f.ptr(sk + 64))

        def add(at, way):
            struct.pack_into("<3f", v, at, *(self._three(at) + way))
        for b in self.bones:
            i, way, above = b["index"], moved.get(b["index"], zero), moved.get(parents[b["index"]], zero)
            if b["parent"] is None and way.any():
                raise ValueError("The chassis itself can't move")
            if (way != above).any():
                turn = np.asarray(self.bones[parents[i]]["bind_matrix"]).reshape(4, 4)[:3, :3]
                step = (way - above) @ np.linalg.inv(turn)
                add(descriptors + 80 * i + 16, step)
                add(local + 64 * i + 48, step)
            if way.any():
                back = np.linalg.inv(np.asarray(b["bind_matrix"]).reshape(4, 4))
                add(inverse + 64 * i + 48, -way @ back[:3, :3])
                if world is not None:
                    add(world + 48 * i + 16, way)
        names = {self.bones[i]["name"]: way for i, way in moved.items()}
        for child, name in self.joint.items():
            if name in names:
                add(self.places + 64 * child + 48, names[name])

    def settle(self):
        """The box around everything, and the tree of boxes, after wheels or joints have changed. What has not changed keeps its own numbers."""
        v, at = self.v, self.whole
        first, last, step, centre = (self._three(self.tree + k) for k in (0, 16, 64, 32))
        nodes = self.f.ptr(self.tree + 0x50)
        used, = struct.unpack_from("<I", v, self.tree + 0x58)
        rows = [struct.unpack_from("<8H", v, nodes + 16 * i) for i in range(used)]
        old = [np.array(struct.unpack_from("<6h", v, nodes + 16 * i), "f8").reshape(2, 3) * step + centre for i in range(used)]
        new = list(old)
        for i in reversed(range(used)):             # a row says which body it is, or how many rows belong to it
            item, single = rows[i][6], rows[i][7]
            if single:
                if single != 1 or item >= self.count:
                    raise ValueError("Unexpected search tree of the donor")
                box = np.array(self.box(item))
            else:
                box = np.array([np.min([new[k][0] for k in range(i + 1, i + item)], 0), np.max([new[k][1] for k in range(i + 1, i + item)], 0)])
            if np.abs(box - old[i]).max() > 1e-3:   # the tree is a hair bigger than the bodies, by one of its steps
                new[i] = box
        if all(a is b for a, b in zip(new, old)):
            return
        low, high = new[0] if new[0] is not old[0] else (first, last)
        middle, size = (low + high) / 2, high - low
        for start, put in ((at + 32, high), (at + 48, low), (at + 64, middle), (self.tree, low), (self.tree + 16, high), (self.tree + 32, middle), (self.tree + 48, 65535 / size), (self.tree + 64, size / 65535)):
            struct.pack_into("<3f", v, start, *put)
        struct.pack_into("<f", v, at + 20, float(np.linalg.norm(size / 2)))
        for i in range(used):
            a = np.clip(np.floor((new[i][0] - middle) * 65535 / size + 1e-3), -32768, 32767).astype(int)
            b = np.clip(np.ceil((new[i][1] - middle) * 65535 / size - 1e-3), -32768, 32767).astype(int)
            struct.pack_into("<6h", v, nodes + 16 * i, *a, *b)
        # The round space around the whole file grows with them, or the car would vanish at the edge of the picture.
        round_ = self._three(0x80)
        far = lambda low, high: float(np.linalg.norm(np.maximum(np.abs(low - round_), np.abs(high - round_))))
        more = far(low, high) - far(first, last)
        if more > 0:
            struct.pack_into("<f", v, 0x8C, struct.unpack_from("<f", v, 0x8C)[0] + more)


def subtree(bones, root):
    """A joint and everything that hangs on it."""
    found, names = {root}, [b["name"] for b in bones]
    for b in bones:                     # parents come first
        if b["parent"] is not None and names[b["parent"]] in found:
            found.add(b["name"])
    return found


def axles(bones, ways):
    """{joint: its way} that takes the four wheels to other places, with everything that belongs to them. ways: {corner: (x, y, z)}.
    What lies between two wheels goes a part of the way of each, so struts and shafts stay between them."""
    at = {b["name"]: np.asarray(b["pivot"], "f8") for b in bones}
    ways = {c: np.asarray(ways.get(c, (0, 0, 0)), "f8") for c in CORNERS}
    out = {}
    for left, right, roots in (("lf", "rf", FRONT.values()), ("lr", "rr", (REAR,))):
        a, b = at["wheel_" + left], at["wheel_" + right]
        for root in roots:
            for name in subtree(bones, root):
                share = min(1., max(0., (at[name][0] - a[0]) / (b[0] - a[0])))
                out[name] = ways[left] * (1 - share) + ways[right] * share
    return out


# ------------------------------------------------------------------ for a build

ROOF = ("bodyshell", "windscreen", "windscreen_r")
LIDS = {"door_left": "door_droop_dside_f", "door_right": "door_droop_pside_f", "hood": "bonnet", "trunk": "boot"}
SWINGS = {"door_left": "door_dside_f", "door_right": "door_pside_f", "hood": "bonnet", "trunk": "boot"}         # the joint of each that turns


def _angles(f):
    """{hash of a joint: where its row lies} in the list of how far joints turn."""
    if not struct.unpack_from("<Q", f.v, f.draw + 0x90)[0]:
        return {}
    table = f.ptr(f.draw + 0x90)
    count, room = struct.unpack_from("<2I", f.v, table + 0x28)
    rows = f.ptr(table + 0x30)
    if not 0 < count <= room < 64 or rows + 48 * count > len(f.v):
        raise ValueError("Unexpected list of the doors' angles")
    return {struct.unpack_from("<I", f.v, rows + 48 * i + 32)[0]: rows + 48 * i for i in range(count)}


def opens(f, role):
    """[axis, angle] of a door or lid as a car file has it, or None."""
    from metadata_control import hash32
    row = _angles(f).get(hash32(SWINGS[role]))
    if row is None:
        return None
    ends = np.array([struct.unpack_from("<3f", f.v, row), struct.unpack_from("<3f", f.v, row + 16)])
    side, axis = np.unravel_index(np.abs(ends).argmax(), ends.shape)
    return [int(axis), float(ends[side, axis])] if ends[side, axis] else None


def swing(fragment, ways):
    """How far doors and lids open, and around which axis: {role: [axis, angle]}, 0 for x (right), 1 for y (ahead), 2 for z (up), the angle in radians with its sign.
    The game has a row of 48 bytes for each: the lowest and the highest turn around x, y and z, a fourth number that stays, and the name of the joint. In the Phoenix the trunk
    goes from -72 degrees to 0 around x, its hood to 60, a door to 72 around z. A tailgate folds down when its row says so, and a rear door swings to its side."""
    if not ways:
        return
    from metadata_control import hash32
    v, at = fragment.v, _angles(fragment)
    for role, (axis, angle) in ways.items():
        if axis not in (0, 1, 2) or not math.isfinite(angle) or not .05 < abs(angle) < 3:
            raise ValueError(f"Impossible angle for {role}")
        row = at.get(hash32(SWINGS[role]))
        if row is None:
            raise ValueError(f"The game's own car has no angle for {role}")
        low, high = [0.] * 3, [0.] * 3
        (low if angle < 0 else high)[axis] = angle
        struct.pack_into("<3f", v, row, *low)
        struct.pack_into("<3f", v, row + 16, *high)


def plan(config, bones):
    """What this car wants to have different: ({joint: its way}, {corner: radius}). config["gear"]: {"hub": {corner: place}, "hinge": {role: place},
    "size": {corner: radius}, "swing": {role: [axis, angle]}, "room": metres up}, everything in the metres and axes of the game (x right, y ahead, z up)."""
    gear, at = config.get("gear") or {}, {b["name"]: np.asarray(b["pivot"], "f8") for b in bones}
    ways = {}
    if up := float(gear.get("room") or 0.):
        if not math.isfinite(up) or abs(up) > 1.5 or not set(ROOF) <= at.keys():
            raise ValueError("The roof is too far away from the game's own car's")
        ways = {name: np.array([0, 0, up]) for name in ROOF}            # what hangs on them stays: a lamp at the side and the number plate
    if gear.get("hub"):
        ways.update(axles(bones, {c: np.asarray(p, "f8") - at["wheel_" + c] for c, p in gear["hub"].items()}))
    for role, place in (gear.get("hinge") or {}).items():
        ways.update(dict.fromkeys(subtree(bones, LIDS[role]), np.asarray(place, "f8") - at[LIDS[role]]))
    return ways, {c: float(r) for c, r in (gear.get("size") or {}).items()}


def moved(reference, config):
    """The donor as this car has it: the same record with its joints and wheels at their new places."""
    bones = reference["drawable"]["skeleton"]
    ways, _ = plan(config, bones)
    if not ways:
        return reference
    zero, out = np.zeros(3), []
    for b in bones:
        way = ways.get(b["name"], zero)
        above = ways.get(bones[b["parent"]]["name"], zero) if b["parent"] is not None else zero
        if way.any() or above.any():
            bind = np.asarray(b["bind_matrix"], "f8").reshape(4, 4).copy()
            bind[3, :3] += way
            turn = np.asarray(bones[b["parent"]]["bind_matrix"], "f8").reshape(4, 4)[:3, :3]
            b = dict(b, pivot=(np.asarray(b["pivot"]) + way).tolist(), bind_matrix=bind.ravel().tolist(),
                     translation=(np.asarray(b["translation"]) + (way - above) @ np.linalg.inv(turn)).tolist())
        out.append(b)
    mounts = [dict(m, centre=(np.asarray(m["centre"]) + ways.get(m["bone"], zero)).tolist()) for m in reference["wheel_mounts"]]
    return dict(reference, wheel_mounts=mounts, drawable=dict(reference["drawable"], skeleton=out))


def write(fragment, reference, config):
    """The same changes in the file. reference: the donor as it was."""
    swing(fragment, (config.get("gear") or {}).get("swing"))
    ways, sizes = plan(config, reference["drawable"]["skeleton"])
    if not ways and not sizes:
        return
    gear = Gear(fragment, reference["drawable"]["skeleton"])
    gear.shift(ways)
    for corner, radius in sizes.items():
        gear.resize(corner, radius)
    gear.settle()
