"""A wheel by itself, for the cars of the game (Astra XO Modkit, GPL-3.0-only).

The engine builds one wheel the way it builds a car: all of it on the first joint, its middle at zero, the axle along x, the face to the left. The file
it gets that way still says that it is a car. cut() makes a tuning part of it, pack() gives it a name of its own.

Seen in the game on 30 December 2026, on its own Phoenix and Dominator:
- A part whose skeleton has the signature of the car's own skeleton takes that one's place, number for number: the car fell to pieces. All files of ours carry the
  signature of the Phoenix, so a part gets another one. Then the game lays the joint of the part under the joint it hangs on, and nothing else moves.
- The game makes one joint for each NAME of a joint, not for each part: with the same one on all four wheels only one of them got a joint of its own, and four
  signatures alone did not help. So every corner is a file of its own, with its own names for the joints and its own signature. Then the scale in the pose of a joint
  makes the wheel as high and as wide as one likes while the game runs (native/gadgets/stretch.h), and no sizes have to be built.
- The first joint stands where the car's wheel is, the others carry the wheel and its size. A car with a dent is drawn in another way, every part seen from
  its first joint. With the size in that first one it fell out of the sum, and after a crash the big wheels were small. The corners say how they bend, too (_follow).
- One joint for the rim, one for the tread, and one for every ring of corners on the side of the tyre in between (rings()). So the rim can grow in the tyre while the
  game runs: every ring goes to its own place, and the side of the tyre is stretched or pressed together without a step.
- A part needs an entry in the game's own list of models, else it is taken and nothing is drawn (models() below).
- An empty place in the list of names is ffffffff. Zero there is a name.
- The game keeps ready-made tables for a whole car, one row for each joint, and finds them by the signatures of all its files. The front of a motorbike has 4 joints and the one of a truck 8, and until 0.99.23 both had
  the same signature: after the bike the game took its table for the truck, read behind the end of it and closed, at joint 315 of 321 (twice on 1 January 2027, where both were in one game). So the signature of a part
  says its corner and how many joints it has (sign()), and parts of older cars get theirs on the way into a start (marked()).
- The game's camera stands as far behind a car as the box around it and all its parts needs, and the box of a part is the one in the game's list of models (models()), not the size in its file. The light under the
  doors had one of 12 x 28 metres there, and the camera stood 37 metres away instead of 6 (told by the owner and measured on 31 December 2026: part on 37.5, off 7.3, on 37.6). A box inside the car changes nothing.
"""
import struct

import numpy as np

CORNERS = "lf", "rf", "lr", "rr"
SLOT = "astraxo_wheels"     # a place of our own on every car
UNDER = "astraxo_under"     # and one more, for the suspension that belongs to them, or to a car of ours (own())
LIGHT = "astraxo_light"     # and one for the pictures of light under the doors of a car of ours (lights())
BARE = "astraxo_no_suspension"  # a feature of our own: what is drawn on the joints of the car's suspension goes, its brakes too (under_joints.py)
HIDES = 0x901b22a8          # one of the game's own features: what is drawn on its four wheel joints goes, the brake disc stays
REACH = 3.5                 # how much bigger the balls around the groups of triangles are than they have to be: a wheel may be stretched that much, and no group may vanish at the edge of the picture
EMPTY = 0xffffffff
INSIDE = -.4, -.8, -.1, 0, .4, .8, .3, 0            # a box within every car, for what belongs to the car itself: its suspension and the light under its doors
BOXES = 2                   # of a finished list of cars: 1 the boxes of its parts, 2 their signatures. A list with parts and another number is made anew once (reference_host.py)
RINGS = 10                  # so many joints for the side of a tyre at most
VERSION = 2                 # of what package.json says about the wheels of a car
MOST = 26                   # joints in one file (native/gadgets/stretch.h has room for so many)
TREAD = .945                # from here on (against the radius of the wheel) everything is tread and stays as thick as it is
AXLES = "front", "rear"     # the suspension: two files, after the four wheels
CELL = 2.                   # metres between two joints of the suspension in the model the engine gets: each has its shapes in a place of its own along the car (garage/wheel_set.py)
FAR = 5.                    # so far away along the axle stands the brake disc in the model the engine gets, so that cut() knows it (garage/wheel_set.py)
OWN = 0x5a5a5a5a            # laid over the three numbers of the signature
STOCK = 0x61ff672c, 0x6e0fb683, 0x4f0d75e9          # the signature of the Phoenix, in every car of ours


def read(raw):
    """A finished file as something that can be changed."""
    from reference_fragment import FragmentView, ReferenceFragment
    v, p = (n & ~15 for n in struct.unpack_from("<II", raw, 8))
    if raw[:8] != b"RSC8\x62\x1f\0\0" or 16 + v + p != len(raw):
        raise ValueError("expected a stored vehicle fragment")
    f = object.__new__(ReferenceFragment)
    FragmentView.__init__(f, bytearray(raw[16:16 + v]), bytearray(raw[16 + v:]))
    f.group = f.ptr(f.draw + 16)
    return f


def _word(f, fmt, at):
    return struct.unpack_from("<" + fmt, f.v, at)


def _models(f):
    for field in range(f.draw + 80, f.draw + 112, 8):
        if _word(f, "Q", field)[0]:
            level = f.ptr(field)
            for k in range(_word(f, "H", level + 8)[0]):
                yield f.ptr(f.ptr(level) + 8 * k)


def _pieces(f):
    """(geometry, place of its corners, place and length of its groups of triangles) of every piece in every version."""
    for model in _models(f):
        table = f.ptr(model + 8)
        for j in range(_word(f, "H", model + 16)[0]):
            g = f.ptr(table + 8 * j)
            corners = _word(f, "Q", f.ptr(g + 8) + 24)[0] - 0x60000000
            index = f.ptr(f.ptr(g + 64))
            yield g, corners, _word(f, "Q", index + 24)[0] - 0x60000000, 4 * _word(f, "I", index + 8)[0]


def _points(f, corners, many):
    """Where the corners of a piece are."""
    from position_buffer import decode_positions
    return decode_positions(bytes(f.p[corners:]), 0, len(f.p) - corners, many)


def _table(f, index):
    """(groups, corners of the piece, its list of corners, where that list ends, bytes for a joint) of a piece."""
    head, faces, entries = struct.unpack_from("<3I", f.p, index)
    groups = head & 0x1ffff
    at = index + 12 + 16 * groups + 4 * faces
    remap = np.frombuffer(bytes(f.p[at:at + 2 * entries]), "<u2")
    return groups, int(remap.max()) + 1, remap, at + 2 * entries, (head >> 17 & 0xfff) + 1


def rings(f, ratio):
    """[(radius of a ring, how far out corners follow it)] for the joints of a wheel: the rim, the rings on the side of the tyre, the tread. ratio: the outer edge of the
    rim against the whole wheel, None when nobody knows where the rim ends: then the wheel is one piece."""
    whole = size(f)[0]
    if not ratio or not .25 <= ratio <= TREAD - .02:
        return [(whole, np.inf)]
    lip, tread, seen, done = ratio * whole + 5e-4, TREAD * whole, [], set()
    for _, corners, index, _ in _pieces(f):
        if index not in done:
            done.add(index)
            p = _points(f, corners, _table(f, index)[1])
            p = p[p[:, 0] < FAR / 2]
            seen.append(np.hypot(p[:, 1], p[:, 2]))
    r = np.concatenate(seen)
    side = np.sort(r[(r > lip) & (r < tread)])
    if not len(side):
        return [(ratio * whole, (lip + tread) / 2), (tread, np.inf)]
    # corners that stand on one ring together, as in every tyre of ours: a gap of half a millimetre begins the next ring
    cuts = np.flatnonzero(np.diff(side) > 5e-4) + 1
    groups = np.split(side, cuts)
    while len(groups) > RINGS:              # a tyre with corners everywhere: the two rings that are closest become one
        middle = [g.mean() for g in groups]
        k = int(np.argmin(np.diff(middle)))
        groups[k:k + 2] = [np.concatenate(groups[k:k + 2])]
    out = [(ratio * whole, (lip + groups[0][0]) / 2)]
    for k, g in enumerate(groups):
        out.append((float(g.mean()), (g[-1] + (groups[k + 1][0] if k + 1 < len(groups) else tread)) / 2))
    first = r[r >= tread]
    return out + [(float(first.min()) if len(first) else tread, np.inf)]


def names(corner, many):
    """The names of the joints of a part. Every corner of a car has its own."""
    return [f"aw_rim{corner}", *(f"aw_{chr(97 + k)}{corner}" for k in range(many - 1))]


def sign(corner, joints):
    """What is laid over the signature of the Phoenix for this part. native/gadgets/stretch.h which() works it out the same way."""
    s = (joints * 0x9e3779b1 ^ (corner + 1) * 0x85ebca77) & EMPTY
    s = (s ^ s >> 15) * 0xc2b2ae3d & EMPTY
    return OWN ^ s ^ s >> 13


def marked(raw):
    """A finished part with the signature every part of its corner had until 0.99.23 gets the right one. Everything else comes back as it is."""
    f = read(raw)
    at = f.ptr(f.draw + 24) + 96
    has, joints = _word(f, "3I", at), _word(f, "H", at + 12)[0]
    corner = has[0] ^ OWN ^ STOCK[0]
    if corner > len(CORNERS) + len(AXLES) or has != tuple(x ^ OWN ^ corner for x in STOCK):
        return raw
    new = struct.pack("<3I", *(x ^ sign(corner, joints) for x in STOCK))
    return raw[:16 + at] + new + raw[16 + at + 12:]


def cut(f, corner=0, where=None, called=names):
    """A few joints, one body, a signature of its own for every corner. What a car needs and a part must not have goes: names, doors, dents, lights, pairs that never touch.
    where: a function that says for the corners of a piece which joint each follows (from 1 on) and how far it has to be moved, and how many joints there are: (joints, move) = where(points), where.many."""
    from metadata_control import hash32
    from native_palette import MASK_STRIDE
    from vehicle_skeleton import joint_tag
    v, put = f.v, lambda fmt, at, *x: struct.pack_into("<" + fmt, f.v, at, *x)
    where = where or Rings([(size(f)[0], np.inf)])
    count = where.many + 1
    skeleton = f.ptr(f.draw + 24)
    many, joints, groups, whole = _word(f, "H", skeleton + 108)[0], f.ptr(skeleton + 40), f.ptr(32), f.ptr(f.ptr(16) + 32)
    if many > 1:
        put("3I", skeleton + 96, *(x ^ sign(corner, count) for x in _word(f, "3I", skeleton + 96)))
    table, room = f.ptr(skeleton + 32), _word(f, "I", skeleton + 24)[0]
    rows = [row for row in (_word(f, "II", table + 8 * k) for k in range(room)) if row[0] != EMPTY and row[1] & 0xffff == 0]
    if many <= count or room < 2 * count + 1 or bytes(v[f.ptr(joints + 48):][:8]) != b"chassis\0" or hash32("chassis") not in (key for key, _ in rows):
        raise ValueError("The first joint of this wheel has another name.")
    # the names go where longer ones stand that nobody needs any more
    texts = [k for k in range(many) if bytes(v[f.ptr(joints + 80 * k + 48):][:64]).find(b"\0") >= 8]
    called = called(corner, count)
    if len(texts) < count or max(map(len, called)) > 8:
        raise ValueError("The name of a joint is too short.")
    places = [_word(f, "Q", joints + 80 * k + 48)[0] for k in texts[:count]]
    for name, at in zip(called, (f.ptr(joints + 80 * k + 48) for k in texts[:count])):
        v[at:at + len(name) + 1] = name.encode() + b"\0"
    kind, rows = _word(f, "I", joints + 64)[0], [(0, 0)]
    for k, name in enumerate(called):
        row = joints + 80 * k
        put("8f", row, 0, 0, 0, 1, 0, 0, 0, 0)
        put("I3f", row + 28, hash32(name), 1, 1, 1)
        put("Q", row + 48, places[k])
        put("I", row + 64, kind)
        # the sister behind it, the one above it, its number, its mark, itself, and where the ones below it end
        put("6H", row + 68, k + 1 if 0 < k < count - 1 else 65535, 65535 if k == 0 else 0, k, k and joint_tag(name), k, k + 1 if k else count)
        rows += [(hash32(name), k), *([(joint_tag(name), k)] if k else [])]
    for field in (48, 56):                      # all of them stand in the middle
        at = f.ptr(skeleton + field)
        for k in range(1, count):
            v[at + 64 * k:at + 64 * k + 64] = v[at:at + 64]
    put(f"{count}H", f.ptr(skeleton + 64), 65535, *[0] * (count - 1))
    for k in range(room):
        put("II", table + 8 * k, EMPTY, 0)
    for key, joint in rows:
        k = key % room
        while _word(f, "I", table + 8 * k)[0] != EMPTY:
            k = (k + 1) % room
        put("II", table + 8 * k, key, joint)
    put("I", skeleton + 28, len(rows))
    put("5H", skeleton + 108, *[count] * 5)
    put("H", skeleton + 118, 0)
    put("I", 256, count)
    # one group with the first body, on the first joint
    put("H", groups + 16, 0)
    put("H", groups + 16 + 4, 65535)
    put("5H", groups + 16 + 8, 0, 0, 1, 1, 1)
    put("2H", 52, 1, 1)
    put("2H", whole + 152, 1, 1)
    put("Q", whole + 160, 0)                    # the tree over the bodies
    put("I", f.ptr(56) + 16, 0)                 # pairs of groups
    for field in (160, 232, 240):
        put("Q", field, 0)
    for model in _models(f):
        v[model + 48] = count
        for section in range(_word(f, "H", model + 16)[0]):          # which joints a piece follows: the game sends only those to the graphics card
            at = f.ptr(model + 40) + MASK_STRIDE * section
            if _word(f, "I", at)[0] != 1:
                raise ValueError("A piece of this wheel follows another joint.")
            put("I", at, (1 << count) - 1)
    done = set()
    for g, corners, index, _ in _pieces(f):
        put("H", g + 44, count)
        if index not in done:
            done.add(index)
            _follow(f, corners, index, where)
    return f


class Rings:
    """Which joint a corner of a wheel follows: by how far it is from the middle (rings()). The brake disc stands far away along the axle, comes back to the middle and has the last joint."""

    def __init__(self, table, disc=False):
        self.limits = np.array([limit for _, limit in table[:-1]])
        self.disc, self.many = disc, len(table) + bool(disc)

    def __call__(self, points):
        joint, move = 1 + np.searchsorted(self.limits, np.hypot(points[:, 1], points[:, 2])), np.zeros_like(points)
        if self.disc:
            far = points[:, 0] > FAR / 2
            joint[far], move[far, 0] = self.many, -FAR
        return joint, move


class Cells:
    """Which joint a corner of the suspension follows: the shapes of every joint stand CELL metres behind those of the one before. cell: more than that, for pieces that reach further than half of it."""

    def __init__(self, many, cell=CELL):
        self.many, self.cell = many, float(cell)
        if not CELL <= self.cell <= 40:
            raise ValueError("Impossible room for a piece.")

    def __call__(self, points):
        k = np.rint(points[:, 1] / self.cell).astype(np.int64)
        if len(k) and (k.min() < 0 or k.max() >= self.many):
            raise ValueError("A piece of the suspension stands in no place of its own.")
        move = np.zeros_like(points)
        move[:, 1] = -self.cell * k
        return 1 + k, move


def _follow(f, corners, index, where):
    """All corners of a piece, and its groups of triangles, follow the joints `where` says. The engine put them on the first one. Near by a corner has one byte for its joint, in the plain version for far away two."""
    from meshlet_buffer import spheres
    from position_buffer import encode_positions
    groups, many, remap, listed, wide = _table(f, index)
    at = corners + (struct.unpack_from("<I", f.p, corners + 32)[0] >> 7 & 0x1fffffc)
    if wide > 2 or any(f.p[at:at + wide * many]) or not f.p[index + 3] >> 6 & 1 or any(f.p[listed:listed + 2 * groups]):
        raise ValueError("This wheel does not stand on its first joint.")
    points = _points(f, corners, many)
    joint, move = where(points)
    f.p[at:at + wide * many] = joint.astype("<u1" if wide == 1 else "<u2").tobytes()
    head = np.frombuffer(bytes(f.p[index + 12:index + 12 + 16 * groups]), [("counts", "<u4"), ("ids", "<u2"), ("faces", "<u2"), ("xy", "<u4"), ("z", "<u4")]).copy()
    count, first = (head["counts"] & 127).astype(np.int64) + 1, head["ids"].astype(np.int64)
    if not np.array_equal(first, np.cumsum(count) - count):
        raise ValueError("unexpected groups of triangles")
    of = joint[remap]
    low, high = np.minimum.reduceat(of, first), np.maximum.reduceat(of, first)
    f.p[listed:listed + 2 * groups] = np.where(low == high, low, 65535).astype("<u2").tobytes()         # 65535: a group whose corners follow several
    if move.any():
        points = points + move
        record, packed = encode_positions(points)
        start = corners + (struct.unpack_from("<I", f.p, corners)[0] >> 8) * 2
        f.p[corners + 96:corners + 96 + len(record)], f.p[start:start + len(packed)] = record, packed
        radius, xy, z = spheres(points[remap], first, count)
        head["counts"], head["xy"], head["z"] = head["counts"] & 0xffff | (radius.astype(np.uint32) << 16), xy, z
        f.p[index + 12:index + 12 + 16 * groups] = head.tobytes()
    # How it bends in a crash. The engine tied the corners to the cage around the body, as for everything on the first joint: with a dent somewhere the wheel was drawn
    # from that cage, without its size. The game's own wheels say that they are stiff and which joint they belong to, and so do these. Behind it stands the place in the
    # body whose dents move the wheel along: the middle of the car, which has none.
    bends = struct.unpack_from("<I", f.p, corners + 4 * 17)[0]
    at = corners + (bends >> 8) * 2
    if bends & 255 != 0x42 or at + 8 * many > len(f.p):
        raise ValueError("This wheel says in another way how it bends.")
    stiff = np.full((many, 4), 0x8000, "<u2")
    stiff[:, 0] |= joint.astype("<u2")
    f.p[at:at + 8 * many] = stiff.tobytes()


def reach(f, far, least=0.):
    """The ball around every group of triangles, `far` times as big, and at least `least` metres."""
    done = set()
    for _, _, index, length in _pieces(f):
        if index in done:
            continue
        done.add(index)
        count = struct.unpack_from("<I", f.p, index)[0] & 0x1ffff
        head = np.frombuffer(bytes(f.p[index + 12:index + 12 + 16 * count]), "<u4").reshape(count, 4).copy()
        if 12 + 16 * count > length:
            raise ValueError("unexpected groups of triangles")
        radius = (head[:, 0] >> 16).astype(np.uint16).view(np.float16).astype(float)
        radius = np.maximum(radius * far, least)
        half = np.minimum(radius, 60000).astype(np.float16)
        head[:, 0] = head[:, 0] & 0xffff | half.view(np.uint16).astype(np.uint32) + (half.astype(float) < radius) << 16
        f.p[index + 12:index + 12 + 16 * count] = head.astype("<u4").tobytes()
    return f


def size(f, disc=False):
    """(radius, width) of the wheel in the file, in metres. disc: a brake disc stands far beside it."""
    low, high = _word(f, "3f", f.draw + 48), _word(f, "3f", f.draw + 64)
    width = high[0] - low[0]
    if disc:
        done, x = set(), []
        for _, corners, index, _ in _pieces(f):
            if index not in done:
                done.add(index)
                p = _points(f, corners, _table(f, index)[1])[:, 0]
                x += [*p[p < FAR / 2][:1], *(lambda q: (q.min(), q.max()) if len(q) else ())(p[p < FAR / 2])]
        width = max(x) - min(x)
    return max(high[1] - low[1], high[2] - low[2]) / 2, width


def pack(f, old, new):
    """The finished file with another name."""
    if new != old:
        f.rename_vehicle(old, new)
    return f.finish()


def pose(f, at):
    """Every joint but the first stands there when nobody moves it: (turn, place, size) for each of them."""
    joints = f.ptr(f.ptr(f.draw + 24) + 40)
    if len(at) != _word(f, "H", f.ptr(f.draw + 24) + 108)[0] - 1:
        raise ValueError("A joint of this part has no place.")
    for k, (turn, place, scale) in enumerate(at, 1):
        if not all(np.isfinite([*turn, *place, *scale])) or abs(np.linalg.norm(turn) - 1) > .01 or np.abs(place).max() > 9 or not 0 < min(scale) <= max(scale) < 9:
            raise ValueError("A joint of this part stands nowhere.")
        struct.pack_into("<4f", f.v, joints + 80 * k, *turn)
        struct.pack_into("<3f", f.v, joints + 80 * k + 16, *place)
        struct.pack_into("<3f", f.v, joints + 80 * k + 32, *scale)
    return f


def part(raw, old, new, corner=0, where=None, least=0., at=None):
    """A finished file of the engine as a part called `new`, for this corner of a car (the suspension: 4 in front, 5 behind). at: see pose()."""
    f = reach(cut(read(raw), corner, where), REACH, least)
    return pack(pose(f, at) if at else f, old, new)


# ---------------------------------------------------------------- with a car, into the game

def make(folder, name, model, native, rim=None, disc=0):
    """The wheel the engine built in `folder` under `name`, once for every corner, into the finished package `native` of the car. rim: its outer edge against the whole wheel, disc: the radius of the brake
    disc that stands far beside it, in metres. Returns what its package.json says about them."""
    import hashlib
    raw = {s: (folder / f"{name}{s}.zft").read_bytes() for s in ("", "_hi", "_mid")}
    near = read(raw["_hi"])
    if disc:
        low, high = _word(near, "3f", near.draw + 48), _word(near, "3f", near.draw + 64)
        if high[0] < FAR / 2:
            raise ValueError("The brake disc of this wheel is missing.")
    table = rings(near, rim)
    radius, width = size(near, bool(disc))
    made = {"version": VERSION, "radius": round(radius * 1000), "width": round(width * 1000), "rings": [round(r * 10000) for r, _ in table], "disc": round(disc * 10000)}
    files, where = {}, Rings(table, bool(disc))
    for corner, stem in enumerate(stems(made, model)):
        for s, data in raw.items():
            out = part(data, name + s, stem + s, corner, where)
            check(out, stem + s)
            (native / f"{stem}{s}.zft").write_bytes(out)
            files[f"{stem}{s}.zft"] = hashlib.sha256(out).hexdigest()
    return files, made


def suspension(folders, name, model, native, many, made, poses=None, cell=CELL):
    """The two axles the engine built in `folders` under `name`, with `many` joints each, into the package. made: what make() returned, it gets a word about them, or {"version": VERSION} for a car that gives no wheels.
    poses: the axles are for the car itself, and that is where every joint stands while the car stands (pose()). Under a car of the game the plugin says it. Returns their files."""
    import hashlib
    files = {}
    made["own" if poses else "under"] = many
    for k, (folder, stem) in enumerate(zip(folders, stems(made, model)[-len(AXLES):], strict=True)):
        for s in ("", "_hi", "_mid"):
            out = part((folder / f"{name}{s}.zft").read_bytes(), name + s, stem + s, len(CORNERS) + k, Cells(many, cell), 4., poses and poses[k])
            check(out, stem + s)
            (native / f"{stem}{s}.zft").write_bytes(out)
            files[f"{stem}{s}.zft"] = hashlib.sha256(out).hexdigest()
    return files


def lights(folder, name, model, native, many, made):
    """The pictures of light under the doors, which the engine built in `folder` under `name`, `many` of them in one file, into the package. They stand in the middle of the car and are nearly nothing until the plugin
    lays them on the ground. made: as in suspension(). Returns their files."""
    import hashlib
    files, away = {}, [((0, 0, 0, 1), (0, 0, 0), (1e-4, 1e-4, 1e-4))] * many
    made["light"] = many
    stem = stems(made, model)[-1]
    for s in ("", "_hi", "_mid"):
        out = part((folder / f"{name}{s}.zft").read_bytes(), name + s, stem + s, len(CORNERS) + len(AXLES), Cells(many), 8., away)
        check(out, stem + s)
        (native / f"{stem}{s}.zft").write_bytes(out)
        files[f"{stem}{s}.zft"] = hashlib.sha256(out).hexdigest()
    return files


def known(parts):
    """Are these wheels of the version this program knows? Others stay out of the game, and the car they came with starts as always."""
    return isinstance(parts, dict) and parts.get("version") == VERSION


def stems(parts, model):
    """The names of the files of a car's wheels, in the order of CORNERS, of the suspension that belongs to them, in the order of AXLES, of the one of the car itself, and of the light under its doors, when they were built. What its package.json says about them is looked at closely."""
    whole = lambda x, low, high: type(x) is int and low <= x <= high
    mine = [f"{model}_u{i:02d}" for i in range(len(AXLES), 2 * len(AXLES))] if known(parts) and whole(parts.get("own"), 1, MOST - 1) else []
    mine += [f"{model}_u{2 * len(AXLES):02d}"] if known(parts) and whole(parts.get("light"), 1, MOST - 1) else []
    if mine and set(parts) <= {"version", "own", "light"}:       # a car of ours with a suspension one can see or light under its doors, and no wheels for others
        return mine
    if not known(parts) or any(not whole(parts.get(k), 50, 3000) for k in ("radius", "width")) or not whole(parts.get("disc"), 0, 9000) \
            or not isinstance(parts.get("rings"), list) or not 1 <= len(parts["rings"]) <= RINGS + 2 or any(not whole(r, 100, 30000) for r in parts["rings"]) or sorted(parts["rings"]) != parts["rings"] or not whole(parts.get("under", 0), 0, MOST - 1):
        raise ValueError("Unknown wheels in this package. Build the car again.")
    return [f"{model}_w{i:02d}" for i in range(len(CORNERS))] + ([f"{model}_u{i:02d}" for i in range(len(AXLES))] if parts.get("under") else []) + mine


def spare(names):
    """What gives way first when the game's list has no room for all of it, as names of files that go together, [] when nothing is left: the light under the doors of one car, the last car first.
    Then the wheels one car brings for the game's own, with their suspension, then the suspension of a car itself. A car always stays whole without them."""
    for kinds in (("_u04",), ("_w00", "_w01", "_w02", "_w03", "_u00", "_u01"), ("_u02", "_u03")):
        some = [name for name in names if name[-4:] in kinds]
        if some:
            last = max(name[:-4] for name in some)
            return [name for name in some if name[:-4] == last]
    return []


def check(raw, stem):
    """Is this a part, and nothing a car would lose its place to?"""
    from fragment_names import drawable_name_field, name_fields
    f = read(raw)
    skeleton = f.ptr(f.draw + 24)
    if (name_fields(bytes(f.v))[0], drawable_name_field(bytes(f.v))[0]) != (stem, stem):
        raise ValueError("A wheel has another name than its file: " + stem)
    many = _word(f, "5H", skeleton + 108)
    if not 2 <= many[0] <= MOST or many != many[:1] * 5 or _word(f, "3I", skeleton + 96) == STOCK or _word(f, "2H", 52) != (1, 1) or any(_word(f, "Q", at)[0] for at in (160, 232, 240)):
        raise ValueError("This wheel is not a part: " + stem)


def rename(raw, names):
    """A finished file whose joints have other names: {old: new}, none of them longer than before. The game finds the seats of a motorbike by the names its own bikes give them, seat_f and seat_r. With the
    names of a car it said a bike of ours has no seat at all, and nobody could get on (seen in the game on 31 December 2026)."""
    from metadata_control import hash32
    from vehicle_skeleton import joint_tag
    f = read(raw)
    skeleton = f.ptr(f.draw + 24)
    many, joints = _word(f, "H", skeleton + 108)[0], f.ptr(skeleton + 40)
    table, (room, used) = f.ptr(skeleton + 32), _word(f, "II", skeleton + 24)
    rows = [row for row in (_word(f, "II", table + 8 * k) for k in range(room)) if row[0] != EMPTY]
    if len(rows) != used or not 0 < many < room:
        raise ValueError("Unexpected list of joint names")
    where = {}
    for k in range(many):
        at = f.ptr(joints + 80 * k + 48)
        where[bytes(f.v[at:at + 64]).split(b"\0")[0].decode("ascii")] = k, at
    for old, new in names.items():
        if old not in where or new in where or len(new) > len(old):
            raise ValueError("This joint can't be renamed: " + old)
        k, at = where[old]
        f.v[at:at + len(old)] = new.encode().ljust(len(old), b"\0")
        struct.pack_into("<I", f.v, joints + 80 * k + 28, hash32(new))
        struct.pack_into("<H", f.v, joints + 80 * k + 74, joint_tag(new))
        for i in range(_word(f, "H", 52)[0]):               # the part of its physical body that hangs on this joint knows it by its name, too
            at = f.ptr(32) + 112 * i
            if _word(f, "H", at + 16)[0] == k:
                struct.pack_into("<I", f.v, at + 8, hash32(new))
        other = {hash32(old): hash32(new), joint_tag(old): joint_tag(new)}
        if sum(key in other and joint == k for key, joint in rows) != 2 or any(key in other.values() for key, _ in rows):
            raise ValueError("The list of joint names does not know this one: " + old)
        rows = [(other.get(key, key) if joint == k else key, joint) for key, joint in rows]
    for k in range(room):
        struct.pack_into("<II", f.v, table + 8 * k, EMPTY, 0)
    for key, joint in rows:
        k = key % room
        while _word(f, "I", table + 8 * k)[0] != EMPTY:
            k = (k + 1) % room
        struct.pack_into("<II", f.v, table + 8 * k, key, joint)
    return bytes(raw[:16]) + bytes(f.v) + bytes(f.p)          # nothing has moved, only these few words


def twins(raw, rows):
    """A finished file in which joints nobody needs stand exactly where others do, under a name of their own: {new name: [a joint nothing hangs on, the one it stands for]}. So a motorbike has the seats of the game's
    own bikes and those of a car at the same places, and the way people sit on it can be chosen when the game starts."""
    raw = rename(raw, {old: new for new, (old, _) in rows.items()})
    f = read(raw)
    skeleton = f.ptr(f.draw + 24)
    many, joints = _word(f, "H", skeleton + 108)[0], f.ptr(skeleton + 40)
    inverse, local, parents = f.ptr(skeleton + 48), f.ptr(skeleton + 56), [_word(f, "H", joints + 80 * k + 70)[0] for k in range(many)]
    held = f.ptr(160) if _word(f, "Q", 160)[0] else None                    # where every joint stands on the finished car, once more, see running_gear.shift
    world = f.ptr(held + 32) if held is not None and _word(f, "Q", held + 32)[0] else None
    name = lambda k: bytes(f.v[(at := f.ptr(joints + 80 * k + 48)):at + 64]).split(b"\0")[0].decode("ascii")
    where = {name(k): k for k in range(many)}
    matrix = lambda at: np.array([[*_word(f, "3f", at + 16 * i), float(i == 3)] for i in range(4)], "f8")

    def stands(k):
        m = np.eye(4)
        while k != 65535:
            m, k = m @ matrix(local + 64 * k), parents[k]
        return m
    for new, (_, other) in rows.items():
        k, o = where[new], where[other]
        if k in parents:
            raise ValueError("Something hangs on this joint: " + new)
        m = stands(o) @ np.linalg.inv(stands(parents[k]))
        for i in range(4):
            struct.pack_into("<3f", f.v, local + 64 * k + 16 * i, *m[i, :3])
            f.v[inverse + 64 * k + 16 * i:inverse + 64 * k + 16 * i + 12] = bytes(f.v[inverse + 64 * o + 16 * i:inverse + 64 * o + 16 * i + 12])
        struct.pack_into("<4f3f", f.v, joints + 80 * k, *_turned(m[:3, :3]), *m[3, :3])
        if world is not None:
            for start, end in ((0, 28), (32, 44)):
                f.v[world + 48 * k + start:world + 48 * k + end] = bytes(f.v[world + 48 * o + start:world + 48 * o + end])
    return bytes(raw[:16]) + bytes(f.v) + bytes(f.p)


def _turned(rows):
    """x, y, z, w of a turn whose rows are the axes, as the joints of a file have it."""
    a = np.asarray(rows, "f8").T
    k = np.array([[a[0, 0] - a[1, 1] - a[2, 2], 0, 0, 0], [a[0, 1] + a[1, 0], a[1, 1] - a[0, 0] - a[2, 2], 0, 0], [a[0, 2] + a[2, 0], a[1, 2] + a[2, 1], a[2, 2] - a[0, 0] - a[1, 1], 0],
                  [a[2, 1] - a[1, 2], a[0, 2] - a[2, 0], a[1, 0] - a[0, 1], a[0, 0] + a[1, 1] + a[2, 2]]]) / 3
    q = np.linalg.eigh(k)[1][:, -1]
    return q if q[3] >= 0 else -q


def item(model):
    """The number of the part with all four wheels of a car, as the game knows it."""
    from metadata_control import hash32
    return hash32(f"{model}_wheels")


def under(model):
    """The number of the part with the suspension that belongs to these wheels."""
    from metadata_control import hash32
    return hash32(f"{model}_under")


def own(model):
    """The number of the part with the suspension of a car of ours itself. It hides nothing: that car brings its own brakes, on joints with the names of the game's."""
    from metadata_control import hash32
    return hash32(f"{model}_hang")


def light(model):
    """The number of the part with the light under the doors of a car of ours."""
    from metadata_control import hash32
    return hash32(f"{model}_light")


def models(names, add, new):
    """The entries of these wheels in the game's own list of models: name, the three versions of the file, the box. Without one the game takes the part, says so, and draws nothing (tried on 30 December 2026).
    1,026 of its 1,159 tuning parts have this plain form: no points, no lamps. names: of the files. The box is that of a big wheel, because it may become one, and for a suspension and the light under the doors one inside the car: the camera goes back for whatever sticks out. add puts something into a pool that is there, new makes one. Returns the places of the entries."""
    from component_catalog import identity
    flags = new(1, bytes((0, 1, 1, 1)))
    groups = add(71, struct.pack("<IIQIIQIIQ", 1, 1, flags, 2, 2, 1 << 20 | flags, 1, 1, 3 << 20 | flags))
    levels = add(11, bytes((1, 2, 1)))
    lods = new(0xa73568b2, b"".join(struct.pack("<QIIQ", 0, 3, 3, add(61, struct.pack("<3Q", identity(stem + "_hi"), identity(stem + "_mid"), identity(stem)))) for stem in names))
    entries = bytearray()
    for i, stem in enumerate(names):
        row = bytearray(176)
        struct.pack_into("<QQQQIIQIIQ", row, 0, 0, identity(stem), 1, 24 * i << 20 | lods, 3, 3, levels, 3, 3, groups)
        struct.pack_into("<4f4f", row, 80, *(INSIDE if stem[-4:-2] == "_u" else (-.5, -.8, -.8, 0, .5, .8, .8, 0)))
        entries += row
    place = new(0x35113883, entries)
    return [176 * i << 20 | place for i in range(len(names))]


def rows(names, stock, add):
    """The rows of these wheels in the game's list of all cars: (pool, row). One part for each car's wheels: four of them, one on each wheel joint, and the car's own wheels go. One more for the suspension: with it the car's own
    goes. names: of the files, in any order: four wheels for each car, and the two axles of their suspension when there is one (_u00 and _u01); and the two axles of a car of ours itself (_u02 and _u03), and the light under its doors (_u04)."""
    from component_catalog import identity
    from metadata_control import hash32
    if struct.pack("<I", HIDES) not in stock:
        raise ValueError("The game's list has changed: its wheels can't be hidden.")
    hide = add(54, struct.pack("<I", HIDES))
    if names:
        from under_joints import NAMES
        if struct.pack("<I", hash32(BARE)) in stock:
            raise ValueError("Duplicate or reserved resource: " + BARE)
        yield 47, struct.pack("<6IQ2I", 0, 0, hash32(BARE), 0, len(NAMES), len(NAMES), add(54, struct.pack(f"<{len(NAMES)}I", *map(hash32, NAMES))), 0, 0)
        bare = add(54, struct.pack("<I", hash32(BARE)))
    cars = {}
    for name in sorted(names):
        cars.setdefault(name[:-4], []).append(name)
    for model, files in cars.items():
        four = [f"{model}_w{i:02d}" for i in range(len(CORNERS))]
        axles, mine = ([f"{model}_u{i:02d}" for i in range(k, k + len(AXLES))] for k in (0, len(AXLES)))
        lamp = [f"{model}_u{2 * len(AXLES):02d}"]
        if files not in [a + m + l + w for a in ([], axles) for m in ([], mine) for l in ([], lamp) for w in ([], four) if a + m + l + w and (w or not a)]:
            raise ValueError("A wheel or an axle is missing: " + model)
        axles, mine, lamp, four = ([] if set(part) - set(files) else part for part in (axles, mine, lamp, four))
        keys = [hash32(f"{stem}_{corner}") for stem, corner in zip(four, CORNERS)]
        hung, ours, shine = ([hash32(f"{stem}_chassis") for stem in part] for part in (axles, mine, lamp))
        for key in (*keys, *hung, *ours, *shine, item(model), under(model), own(model), light(model)):
            if struct.pack("<I", key) in stock:
                raise ValueError("Duplicate or reserved resource: " + model)
        for key, stem, joint in zip((*keys, *hung, *ours, *shine), (*four, *axles, *mine, *lamp), (*("wheel_" + c for c in CORNERS[:len(four)]), *["chassis"] * len(axles + mine + lamp))):
            row = bytearray(48)
            struct.pack_into("<II", row, 8, key, hash32(joint))
            struct.pack_into("<QHBBI", row, 32, identity(stem), 0x168, 0xff, 2, 1)
            yield 44, row
        for part, number, slot in ((ours, own(model), UNDER), (shine, light(model), LIGHT)):
            if part:
                row = bytearray(72)
                struct.pack_into("<II", row, 8, number, hash32(slot))
                struct.pack_into("<IIQ", row, 32, len(part), len(part), add(54, struct.pack(f"<{len(part)}I", *part)))
                yield 119, row
        if not four:
            continue
        row = bytearray(72)
        struct.pack_into("<II", row, 8, item(model), hash32(SLOT))
        struct.pack_into("<IIQ", row, 32, 4, 4, add(54, struct.pack("<4I", *keys)))
        struct.pack_into("<IIQ", row, 48, 1, 1, hide)
        yield 119, row
        row = bytearray(72)
        struct.pack_into("<II", row, 8, under(model), hash32(UNDER))
        if hung:
            struct.pack_into("<IIQ", row, 32, len(hung), len(hung), add(54, struct.pack(f"<{len(hung)}I", *hung)))
        struct.pack_into("<IIQ", row, 48, 1, 1, bare)
        yield 119, row
