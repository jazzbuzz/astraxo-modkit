"""Breakable windows on compiled Phoenix (1.0.2.1) rigid drawables."""
import struct
from collections import Counter

import numpy as np

from reference_fragment import VIRTUAL, append


# Phoenix fragment child IDs mapped to skeleton names.
WINDOW_BONES = {34: "windscreen", 35: "windscreen_r", 43: "window_lf", 46: "window_rf"}
GLASS_SHADER = 0xfa9cc069
GLASS_FIELD = 0xf0
HEADER = 0x70


def _directory_size(count):
    # HWGV stores an even number of directory slots and a trailing word.
    # See OpenRage gta6/headerless/fragment_records, VehicleGlass::encode.
    return 16 + 8 * (count + count % 2)


def read_windows(v):
    """Copy full CWGV records including their shatter maps and alignment."""
    link, = struct.unpack_from("<Q", v, GLASS_FIELD)
    if not link:
        return {}
    start = link - VIRTUAL
    if not 0 <= start <= len(v) - 12:
        raise ValueError("Invalid glass table link")
    magic, stride, count, size = struct.unpack_from("<4sHHI", v, start)
    cursor = _directory_size(count)
    if magic != b"HWGV" or stride != HEADER or not cursor <= size <= len(v) - start:
        raise ValueError("Invalid glass table header")
    records = {}
    for i in range(count):
        child, offset = struct.unpack_from("<II", v, start + 12 + 8*i)
        if offset != cursor or offset + HEADER > size or child in records:
            raise ValueError("Invalid glass directory")
        at = start + offset
        tag, key = struct.unpack_from("<4sH", v, at + 0x40)
        length, = struct.unpack_from("<H", v, at + 0x4c)
        cursor += (HEADER + length + 15) & ~15
        if tag != b"CWGV" or key != child or cursor > size:
            raise ValueError("Invalid glass window record")
        records[child] = bytes(v[at:start + cursor])
    if cursor != size:
        raise ValueError("Inconsistent glass table length")
    return records


SHATTERS = 0x60         # its lowest bit: 1 on the side windows of the game's car, which burst into pieces, 0 on the windscreen, which gets cracks and stays


def bulletproof(records):
    """Panes that get cracks like the windscreen, but never fall out (Astra XO Modkit)."""
    out = {}
    for child, record in records.items():
        flags, = struct.unpack_from("<I", record, SHATTERS)
        out[child] = record[:SHATTERS] + struct.pack("<I", flags & ~1) + record[SHATTERS + 4:]
    return out


# ---------------------------------------------------------------- a window of any car (Astra XO Modkit)
#
# The record of a pane, read off the Phoenix on 29 December 2026: +0x00 a matrix that takes a point of the car to the pane (points are rows: cells to the side, cells down, metres off the pane),
# +0x40 its mark, +0x44 the child it belongs to, +0x46 the section it is drawn by, +0x48 how many cells wide and high its map is, +0x4c how long the map is, +0x58 and +0x5c the distances
# that 0 and 255 stand for, +0x60 flags (the lowest bit: glass goes on above the map, like in a side window), then the map: how far each cell is inside the edge of the glass. Pieces close to
# the edge stay in the frame. One place for each row, then for each row one or two runs (first cell, last cell, values). Before and behind them is no glass, between two of them all is glass,
# and a row with one run ends with 255. Vehicle Forge only knew panes that lie where the Phoenix has its own, so the windows of taller cars, of all doors that open and of most rear ends never broke.

CELLS = 40.             # for a metre, like in the game's own
NEAR, DEEP = -.0655, .08         # metres from the edge of the glass that 0 and 255 stand for
FINE = 4                # an edge is found on a grid that much finer
SIDEWAYS = {"windscreen": (1, 0, 0), "windscreen_r": (-1, 0, 0), "window_lf": (0, -1, 0), "window_rf": (0, -1, 0)}          # which way the cells of a row run


def _covers(uv, triangles, width, height):
    """The cells of a grid that triangles of a plane cover."""
    out = np.zeros((height, width), bool)
    for a, b, c in uv[triangles]:
        low, high = np.minimum(np.minimum(a, b), c), np.maximum(np.maximum(a, b), c)
        x0, y0 = max(int(np.floor(low[0])), 0), max(int(np.floor(low[1])), 0)
        x1, y1 = min(int(np.ceil(high[0])), width - 1), min(int(np.ceil(high[1])), height - 1)
        d = (b[0]-a[0])*(c[1]-a[1]) - (c[0]-a[0])*(b[1]-a[1])
        if x1 < x0 or y1 < y0 or abs(d) < 1e-9:
            continue
        x, y = np.meshgrid(np.arange(x0, x1+1)+.5, np.arange(y0, y1+1)+.5)
        s = ((x-a[0])*(c[1]-a[1]) - (c[0]-a[0])*(y-a[1])) / d
        t = ((b[0]-a[0])*(y-a[1]) - (x-a[0])*(b[1]-a[1])) / d
        out[y0:y1+1, x0:x1+1] |= (s >= -1e-6) & (t >= -1e-6) & (s+t <= 1+1e-6)
    return out


def _closed(mask, steps):
    """Seams and hair cracks up to twice as wide are glass, too."""
    grown = np.pad(mask, steps)
    for way in (1, -1):
        for _ in range(steps):
            m = grown.copy() if way > 0 else ~grown
            n = m.copy()
            n[1:] |= m[:-1]
            n[:-1] |= m[1:]
            n[:, 1:] |= m[:, :-1]
            n[:, :-1] |= m[:, 1:]
            grown = n if way > 0 else ~n
    return grown[steps:-steps, steps:-steps] | mask


def _runs(row):
    """One row of a map, packed like the game's own."""
    some = np.flatnonzero(row)
    if not len(some):
        return bytes((0, 0, 0, 255))
    a, b = int(some[0]), int(some[-1])
    full = np.r_[False, row[a:b+1] == 255, False].astype(int)
    starts, ends = np.flatnonzero(np.diff(full) == 1) + a, np.flatnonzero(np.diff(full) == -1) + a - 1
    if len(starts):
        k = int((ends - starts).argmax())
        p, q = int(starts[k]), int(ends[k])
        first, last = (a, p-1) if p > a else (a, a), (q+1, b) if q < b else (b, b)
        if last[0] > first[1]:
            return b"".join(bytes((s, e)) + row[s:e+1].tobytes() for s, e in (first, last))
    return bytes((a, b)) + row[a:b+1].tobytes() + b"\xff"


def pane_map(record):
    """The map of a record as a table of 0 to 255, for tests and for looking at it."""
    width, height, length = struct.unpack_from("<3H", record, 0x48)
    data = record[HEADER:HEADER+length]
    at = [*struct.unpack_from(f"<{height}H", data), length - 2*height]
    out = np.zeros((height, width), "u1")
    for y in range(height):
        row, i, before = data[2*height+at[y]:2*height+at[y+1]], 0, None
        while i < len(row) and not (row[i] == 255 and i == len(row)-1):
            s, e = row[i], row[i+1]
            if e < s or e >= width or i+3+e-s > len(row):
                raise ValueError("Invalid glass map")
            if before is not None:
                out[y, before+1:s] = 255
            out[y, s:e+1] = np.frombuffer(row[i+2:i+3+e-s], "u1")
            before, i = e, i+3+e-s
    return out


def pane_record(donor, points, indices, name):
    """The record of the donor's window `name`, made new for glass that lies somewhere else. None when these triangles are no pane."""
    p, t = np.asarray(points, float), np.asarray(indices, int).reshape(-1, 3)
    n = np.cross(p[t[:, 1]]-p[t[:, 0]], p[t[:, 2]]-p[t[:, 0]])
    area = np.linalg.norm(n, axis=1)
    if len(t) < 1 or area.sum() < .04:         # twice the square metres
        return None
    side = name.startswith("window_")
    out = np.array({"windscreen": (0, .6, .8), "windscreen_r": (0, -.4, .9), "window_lf": (-1, 0, .3), "window_rf": (1, 0, .3)}[name])
    n *= np.where(n @ out < 0, -1, 1)[:, None]          # both sides of the glass count
    n = n.sum(0) / np.linalg.norm(n.sum(0))
    u = np.array(SIDEWAYS[name], float)
    u -= n * (u @ n)
    if np.linalg.norm(u) < .3:
        return None
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    v *= -1 if v[2] > 0 else 1              # down
    flat = np.stack([p @ u, p @ v], 1) * CELLS
    used = np.unique(t)
    low, high = flat[used].min(0), flat[used].max(0)
    size = np.ceil(high - low).astype(int) + 4          # two more cells around it
    if size.min() < 6 or size.max() > 250:
        return None
    start = (low + high - size) / 2
    mask = _covers((flat - start) * FINE, t, *(size * FINE))
    mask = _closed(mask, FINE // 2 + 1)
    if side:                                # what hangs in the door holds. Above it all falls out
        rows = np.arange(mask.shape[0])[:, None]
        lowest = np.where(mask.any(0), np.where(mask, rows, -1).max(0), -1)
        there = np.flatnonzero(lowest >= 0)
        lowest = lowest[there[np.abs(np.arange(mask.shape[1])[:, None] - there).argmin(1)]]
        mask = rows <= lowest
        edge = np.stack([np.arange(mask.shape[1]) + .5, lowest + 1.], 1)
    else:
        wide = np.pad(mask, 1)
        inner = wide[2:, 1:-1] & wide[:-2, 1:-1] & wide[1:-1, 2:] & wide[1:-1, :-2]
        y, x = np.nonzero(mask & ~inner)
        edge = np.stack([x + .5, y + .5], 1)
    x, y = np.meshgrid(np.arange(size[0]) + .5, np.arange(size[1]) + .5)
    cells = np.stack([x, y], -1).reshape(-1, 2) * FINE
    far = np.concatenate([np.sqrt(((cells[i:i+256, None] - edge) ** 2).sum(2)).min(1) for i in range(0, len(cells), 256)]) / (FINE * CELLS)
    inside = mask[cells[:, 1].astype(int), cells[:, 0].astype(int)]
    value = np.clip(np.round((np.where(inside, far, -far) - NEAR) / (DEEP - NEAR) * 255), 0, 255).astype("u1").reshape(size[1], size[0])
    some = np.flatnonzero(value.any(1))
    first, last = int(some[0]), int(some[-1])
    if side:
        first = max(first, int(np.flatnonzero((value < 255).any(1))[0]) - 1)
    value, start = value[first:last+1], start + (0, first)
    rows = [_runs(row) for row in value]
    data = struct.pack(f"<{len(rows)}H", *np.cumsum([0] + [len(r) for r in rows[:-1]])) + b"".join(rows)
    middle = (p[t].mean(1) * area[:, None]).sum(0) / area.sum()
    z = -np.cross(u, v)
    record = bytearray(donor[:HEADER])
    matrix = np.frombuffer(donor, "<f4", 16).reshape(4, 4).copy()
    matrix[:3, :3] = np.stack([u * CELLS, v * CELLS, z], 1)
    matrix[3, :3] = -start[0], -start[1], -middle @ z
    record[:64] = matrix.tobytes()
    struct.pack_into("<3H", record, 0x48, value.shape[1], value.shape[0], len(data))
    struct.pack_into("<2f", record, 0x58, NEAR, DEEP)
    record += data
    return bytes(record + bytes(-len(record) % 16))


def geometry_slot(record):
    return struct.unpack_from("<H", record, 0x46)[0]


def write_windows(v, records, slots):
    """Retain only resolved children. The replacement takes the original allocation, or a new one when it is larger."""
    if not slots:
        # No matching pane. The native damage lookup accepts an absent table.
        struct.pack_into("<Q", v, GLASS_FIELD, 0)
        return
    start = struct.unpack_from("<Q", v, GLASS_FIELD)[0] - VIRTUAL
    old_header = _directory_size(len(records))
    block = bytearray(_directory_size(len(slots)))
    block[-4:] = v[start + old_header - 4:start + old_header]
    for i, child in enumerate(sorted(slots)):
        offset = len(block)
        struct.pack_into("<II", block, 12 + 8*i, child, offset)
        block.extend(records[child])
        struct.pack_into("<H", block, offset + 0x46, slots[child])
    struct.pack_into("<4sHHI", block, 0, b"HWGV", HEADER, len(slots), len(block))
    if len(block) > struct.unpack_from("<I", v, start + 8)[0]:         # Astra XO Modkit: the map of a big window
        struct.pack_into("<Q", v, GLASS_FIELD, VIRTUAL + append(v, block))
        return
    v[start:start + len(block)] = block


def is_glass(v, group, material):
    table, count = struct.unpack_from("<QH", v, group + 16)
    table -= VIRTUAL
    if not 0 <= material < count or not 0 <= table <= len(v) - 8*count:
        raise ValueError("Invalid glass material index")
    shader = struct.unpack_from("<Q", v, table + 8*material)[0] - VIRTUAL
    if not 0 <= shader <= len(v) - 4:
        raise ValueError("Invalid glass shader link")
    return struct.unpack_from("<I", v, shader)[0] == GLASS_SHADER


def _components(points, indices):
    """Group triangles at shared positions, including duplicated UV seam vertices."""
    parent = list(range(len(points)))
    def root(i):
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i, p in enumerate(points):
        parent[i] = seen.setdefault(tuple(p), i)
    for i in range(0, len(indices), 3):
        a, b, c = map(root, indices[i:i+3])
        parent[b] = parent[c] = a
    groups = {}
    for i in indices:
        groups.setdefault(root(i), []).append(i)
    return groups.values()


def _matches(points, record, side):
    # Row-vector fit into the donor shatter map. X and Y are in map cells,
    # Z is distance to the pane in vehicle space. Phoenix side maps are cropped.
    width, height = struct.unpack_from("<HH", record, 0x48)
    if not width or not height:
        return False
    matrix = np.frombuffer(record, "<f4", 16).reshape(4, 4)
    uvz = (points @ matrix[:3, :3] + matrix[3, :3]) / (width, height, 1)
    (x0, y0, z0), (x1, y1, z1) = uvz.min(0), uvz.max(0)
    # Heuristic tolerances exclude small trim, offset lights and multi-pane shells.
    return (-.2 <= z0 <= z1 <= .2 and -.3 <= x0 <= x1 <= 1.3
            and x1-x0 >= .3 and abs((x0+x1)/2 - .5) <= .25
            and (-1.8 if side else -.4) <= y0 <= y1 <= 1.45 and y1-y0 >= .25
            and abs((y0+y1)/2 - .5) <= (.95 if side else .35))


def _subset(item, indices, joint):
    points, normals, uv, _, _, material = item
    local = {old:i for i,old in enumerate(dict.fromkeys(indices))}
    return ([points[i] for i in local], [normals[i] for i in local],
            {key: [values[i] for i in local] for key, values in uv.items()},
            [local[i] for i in indices], joint, material)


def bind_windows(items, fragment, base, bones, records, encode):
    """Return encoded sections in source order and each unique pane's final slot.

    Astra XO Modkit: glass that hangs on the joint of a window already is that window (panes.py of the modkit), wherever it lies. Its record is made new in `records`."""
    items = list(items)
    joints = {bones[name]: child for child, name in WINDOW_BONES.items() if child in records and name in bones}
    ready = {}
    for i, item in enumerate(items):
        child = joints.get(item[4])
        if child is None or child in ready.values() or not is_glass(fragment.v, fragment.group, base + item[5]):
            continue
        record = pane_record(records[child], item[0], item[3], WINDOW_BONES[child])
        if record is not None:
            records[child] = record
            ready[i] = child
    panes = {child: record for child, record in records.items()
             if WINDOW_BONES.get(child) in bones and child not in ready.values()}
    # Encode ordinary geometry immediately. Hold only glass until competing matches across
    # materials or 16-bit batches are known. A CWGV can target just one section.
    sections = []
    pending = {}
    hits = Counter()
    for item in items:
        pts, _, _, ix, joint, material = item
        if (not panes or joint != bones["chassis"]
                or not is_glass(fragment.v, fragment.group, base + material)):
            sections.append(encode(item))
            continue
        points = np.asarray(pts)
        groups = {}
        for faces in _components(pts, ix):
            component = points[faces]
            matches = [child for child, record in panes.items()
                       if _matches(component, record, WINDOW_BONES[child].startswith("window_"))]
            child = matches[0] if len(matches) == 1 else None
            groups.setdefault(child, []).extend(faces)
        hits.update(groups.keys())
        pending[len(sections)] = item, groups
        sections.append(None)

    output = []
    slots = {}
    for i, section in enumerate(sections):
        if i in ready:
            slots[ready[i]] = len(output)
        if i not in pending:
            output.append(section)
            continue
        item, groups = pending.pop(i)
        remainder = []
        for child, faces in groups.items():
            if child is None or hits[child] != 1:
                remainder.extend(faces)
                continue
            slots[child] = len(output)
            output.append(encode(_subset(item, faces, bones[WINDOW_BONES[child]])))
        if remainder:
            if len(remainder) != len(item[3]):
                item = _subset(item, remainder, item[4])
            output.append(encode(item))
    return output, slots
