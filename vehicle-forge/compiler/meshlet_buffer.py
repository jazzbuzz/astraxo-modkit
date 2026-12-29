"""Native meshlet index encoding for triangle-list geometry.

Adapted from OpenRage's MIT-licensed geometry_encode.rs. See OpenRage-LICENSE.txt.
"""
import math
import operator
import struct


def sphere_fields(points):
    center = [(min(axis) + max(axis)) / 2 for axis in zip(*points)]
    for exponent in range(16):
        step = 2 ** (exponent-4)
        fields = [2048 + math.floor(c / step) for c in center]
        if all(0 <= n < 4096 for n in fields):
            break
    else:
        raise ValueError("meshlet center outside the representable range")
    center = [(n-2048)*step for n in fields]
    radius = max(math.dist(point,center) for point in points)
    if radius > 65504:
        raise ValueError("meshlet radius exceeds half-float range")
    encoded = struct.pack("<e",radius)
    bits = int.from_bytes(encoded,"little") + int(struct.unpack("<e",encoded)[0] < radius)
    x,y,z = fields
    return bits, x | y << 12 | exponent << 28, z


def spheres(points, begin, count):
    """sphere_fields() of every group at once (Astra XO Modkit): the points of all groups one after the other, where each begins and how many it has."""
    import numpy as np
    from surface_frame import hypot3
    center = (np.minimum.reduceat(points, begin) + np.maximum.reduceat(points, begin)) / 2
    exponent, fields = np.full(len(begin), -1), np.zeros((len(begin), 3))
    for e in range(16):                         # the smallest step that holds the middle, as before
        step = 2 ** (e-4)
        f = 2048 + np.floor(center / step)
        fits = ((f >= 0) & (f < 4096)).all(1) & (exponent < 0)
        exponent[fits], fields[fits] = e, f[fits]
    if (exponent < 0).any():
        raise ValueError("meshlet center outside the representable range")
    center = (fields - 2048) * 2. ** (exponent - 4)[:, None]
    radius = np.maximum.reduceat(hypot3(*(points - np.repeat(center, count, 0)).T), begin)         # math.dist is math.hypot of the differences
    if (radius > 65504).any():
        raise ValueError("meshlet radius exceeds half-float range")
    half = radius.astype(np.float16)            # rounded to the nearest, as struct does it
    fields = fields.astype(np.int64)
    return half.view(np.uint16).astype(np.int64) + (half.astype(float) < radius), fields[:, 0] | fields[:, 1] << 12 | exponent << 28, fields[:, 2]


def triangle_word(group,a,b,c):
    return group<<21 | c<<14 | b<<7 | a


def patches(positions, indices, most=128):
    """The triangles of a part in another order: neighbours in space stand together, so every group becomes a small patch (Astra XO Modkit).
    The part is halved where it is longest, each half again, down to one group. A model file has its triangles in any order. Taken as they came, a group of ours had
    them all over the car: a ball of 0.85 metres around it where the game's own cars have 0.34, and more than twice as many groups as needed. The game looks for the
    groups a bullet hole or a splash of paint touches and has room for some hundred. Every mark on our cars touched a thousand, so doors stayed clean."""
    import numpy as np
    points, tri = np.asarray(positions, float), np.asarray(indices).reshape(-1, 3)
    if len(tri) <= most:
        return tri.ravel()
    middle = points[tri].mean(1)
    order, cuts = np.arange(len(tri)), np.array([0, len(tri)])
    while True:
        size = np.diff(cuts)
        big = size > most
        if not big.any():
            return tri[order].ravel()
        where = middle[order]
        room = np.maximum.reduceat(where, cuts[:-1]) - np.minimum.reduceat(where, cuts[:-1])
        owner = np.repeat(np.arange(len(size)), size)
        along = np.where(big[owner], where[np.arange(len(order)), room.argmax(1)[owner]], 0)       # what is small enough keeps its order
        order = order[np.lexsort((along, owner))]
        half = cuts[:-1] + most * ((size + most - 1) // most // 2)         # full groups to the left of a cut
        cuts = np.unique(np.concatenate([cuts, half[big]]))


NOTE = 0x80000000                       # Astra XO Modkit: in the last number of the record that holds a list (geometry+64): the list names its joints


def encode_meshlets(positions, indices, *, joint_width=1, joint=None):
    """Emit the OpenRage original-geometry layout with padded 16-byte boundaries. joint: the one that all corners follow (Astra XO Modkit)."""
    # The mesh shader addresses slot 8 from the index header, independently
    # of the vertex declaration. Bits 0..16 count meshlets. Bit 17 supplies
    # the byte-address shift (0 for u8, 1 for u16) for our rigid layout.
    if joint_width not in (1, 2):
        raise ValueError("unsupported meshlet joint width")
    header = 0x80000000 | ((joint_width - 1) << 17)
    if joint is not None:
        # Astra XO Modkit: bit 30 says that one joint for every group stands behind the list of corners, two bytes each, 65535 for a group on several.
        # The record that holds the list says the same with its top bit, see NOTE. All rigid parts of the game's own cars have both. Without them the
        # game counts bullet holes, scratches and paint on a car and draws none.
        if not 0 <= joint < 65535:
            raise ValueError("unsupported meshlet joint")
        header |= 0x40000000
    if not len(indices) or len(indices) % 3:
        raise ValueError("incomplete triangle list")
    import numpy as np
    # Astra XO Modkit: a group at a time with numpy instead of a corner at a time. The groups are the same: as many triangles in a row as fit in 128 of
    # each, and the corners of a group numbered in the order they first come.
    tri = np.asarray(indices)
    if tri.dtype.kind not in "iu":
        [operator.index(i) for i in indices]            # the same error as before for what is no whole number
        tri = tri.astype(np.int64)
    tri = tri.astype(np.int64).reshape(-1, 3)
    if ((tri[:, 0] == tri[:, 1]) | (tri[:, 1] == tri[:, 2]) | (tri[:, 0] == tri[:, 2])).any() or ((tri < 0) | (tri >= min(len(positions), 65536))).any():
        raise ValueError("degenerate or unaddressable triangle")
    points = np.asarray(positions, float)
    # where each corner of the list came before: a corner is new in a group when it came last before the group began
    flat = tri.ravel()
    order = np.argsort(flat, kind="stable")
    before = np.full(len(flat), -1)
    again = flat[order[1:]] == flat[order[:-1]]
    before[order[1:][again]] = order[:-1][again]
    number = np.empty(len(points), np.int64)            # the number of each corner in its group
    groups, start = [], 0
    while start < len(flat):
        new = before[start:start + 384] < start
        count = int(np.searchsorted(np.cumsum(new)[2::3], 128, "right"))       # how many corners after each triangle: it never gets smaller
        used, new = flat[start:start + 3 * count], new[:3 * count]
        remap = used[new]
        number[remap] = np.arange(len(remap))
        groups.append((remap, number[used].reshape(-1, 3)))
        start += 3 * count
    entries = sum(len(r) for r,_ in groups)
    if entries > 65535 or len(groups) > 2048:
        raise ValueError("meshlet layout exceeds index field capacity")
    output = bytearray(struct.pack("<III",header | len(groups),len(indices)//3,entries))
    count, size = np.array([len(r) for r, _ in groups]), np.array([len(t) for _, t in groups])
    faces, ids = np.cumsum(size) - size, np.cumsum(count) - count
    if (faces > 65535).any():
        raise ValueError("meshlet triangle offset exceeds u16")
    remap, triangles = np.concatenate([r for r, _ in groups]), np.concatenate([t for _, t in groups])
    radius, xy, z = spheres(points[remap], ids, count)
    head = np.zeros(len(groups), [("counts", "<u4"), ("ids", "<u2"), ("faces", "<u2"), ("xy", "<u4"), ("z", "<u4")])
    head["counts"], head["ids"], head["faces"], head["xy"], head["z"] = count-1 | (size-1)<<7 | radius<<16, ids, faces, xy, z
    output.extend(head.tobytes())
    a, b, c = triangles.T
    output.extend((np.repeat(np.arange(len(groups)), size)<<21 | c<<14 | b<<7 | a).astype("<u4").tobytes())
    output.extend(remap.astype("<u2").tobytes())
    if joint is not None:
        output.extend(struct.pack("<H", joint) * len(groups))
    output.extend(bytes(-len(output)%16))
    return bytes(output)
