"""Astra XO Modkit: lamps of our own that belong to the car, in the game's own tables (GTA VI 1.0.2.1).

How the game knows a lamp (read in the table that our tool writes for every car):

    the body part of a car -> its list of features -> ONE light record
    light record = names of lamp sets + names of light animations
    lamp set     = name, slot, lamps          lamp = name, joint, light (model and colour), turn, place beside the joint
    animation    = name, group (what can be switched), curves, and for every lamp it moves: the lamp's NAME and one step (curve, offset) for each light in it

So a lamp is switched through its name. A car of ours gets a body part of its own from startup_family.extend(); attach() gives that part a list of features, a light record, lamp sets and animations of its own.
The game's Phoenix keeps its lamps, and so does every other car. Numbers are the game's: x to the right, y ahead, z up, metres; a lamp shines along its own -z, so without a turn it shines down.

What the eye sees of a lamp is a third thing: light points. Every car has a table of them, found by the name of the JOINT a lamp hangs on, (x, y, z, how far along the lamp, (i + .5) / n). The game draws a
bright dot at each while a lamp of that joint burns and the eye is inside its cone; some kinds of lamps draw none. The glass (389206d1) and the reflector (03b27476) on that joint are lit by them. dots() writes them.
All points of a joint show what its lamp shows. Pieces that light up one after the other need a lamp each. The rules for all of it: lab/lamps/FOR_THE_PROGRAM.md

What a car wants (package.json "ownLamps"):
    lamps       [{"name": "neon_1", "joint": "chassis", "at": [x, y, z], "way": [x, y, z], "light": "red", "set": "neonlight_side", "group": "neons", "curve": 1, "offset": 0}]
                "at" counts from the joint, as the game wants it. "place" instead of it counts from the middle of the car, as the light points do: placed() makes the first of the second when the car is finished,
                because a joint may sit elsewhere on every car (seats, what the damage cage pulls in)
    moves       [{"name": "indicator_lf", "group": "left_indicator", "steps": [[0, 6], [.1, 6]]}]   lamps the donor has already, moved by an animation of ours. A record may have only one animation for a group,
                so the donor's own one has to go ("without"): PHOENIX has their numbers
    exchange    {name of a lamp set or an animation the donor has: name of another one of the game}      without    [names that go]
    time        {group: how fast its curves run}      pictures    {group: which curves, one of PICTURES or the number of a picture (16 digits)}
    dots        {joint: [[x, y, z], ...]}   light points of a joint, in the space of the car. A joint of the donor that has points keeps its first one, which lights the glass of its lamp, and ours come after it.
                A fourth number says which light: (i + .5) / n of the lamp's steps
    wide        the same for the points beside a line that only make it thicker: they are left out first when the start of the game has no room for all (LESS)
A name is text (hashed here) or 8 hexadecimal digits."""
import math
import re
import struct

from late_vehicle_package import address, hash32, u

RECORDS, LAMPS, ANIMATIONS, SETS, MOVED, STEPS, NUMBERS = 42, 63, 106, 113, 123, 17, 54          # blocks of the pinned table
KINDS = {RECORDS: 0xDA592D57, LAMPS: 0xBA860A07, ANIMATIONS: 0x0F93517E, SETS: 0x865400AA, MOVED: 0x69A4BDEA, STEPS: 0x67CBCEEE, NUMBERS: 0x4A}
CURVES = 0x7F9AEBC14FEA3B15                 # the picture with the curves of ordinary lamps. In it: 0 dark, 1 burns, 6 blinks as an indicator. 8 is dark with a short flash every two seconds, no brake lamp
FLASHES = 0x0268C00593B5FC21                # the one of police and ambulance, its curves have colours
PICTURES = {"plain": CURVES, "flashes": FLASHES, "cabin": 0x46F711ACAED56849}     # the last one: used once by the game, for a cabin light
GROUPS = """foglights int_ceilinglights auxlights daytime nighttime highbeam braking reversing alarm overheadlights lock boot right_indicator left_indicator hazard neons parkinglights lightsoff unlock markers
emergency_pursuit emergency_parked emergency_scene emergency dside_r pside_r dside_f pside_f rimlights int_accentlights aircraft_taxi aircraft_landing taxi_adboard taxilight ext_accentlights ext_ceilinglights
emergency_cruise whiplights search headlights int_signs wheellights shiftlight""".split()
SLOTS = """neonlight_side neonlight_front neonlight_back rimlights navigationlights auxlights foglights drls markerlights lights_roof_mod lights_truckbed_mod headlights taillights brakelights rear_cluster_lights
front_indicators rear_indicators side_indicators brakelights_middle reversinglights platelights overheadlights bootlights doorlights dashglow int_ceilinglights exteriorsirenlights astra""".split()
# the donor's own: lightanimation_c_daytime and so on (the one of neons is lightanimation_c_neonlight). Two are nameless: 128A4BDA, 0F50F173, high beam and parking lights by all signs.
# Only the first animation of a group counts, so the donor's own one has to go when a lamp of ours is in that group: attach() sees to it
PHOENIX = {"daytime": 0x83AAB111, "nighttime": 0xE181FE9B, "left_indicator": 0x5923CF00, "right_indicator": 0xE2A609C8, "reversing": 0x1AAC4206, "overheadlights": 0xAE7019B4, "lock": 0x070CE552,
           "hazard": 0x3838F077, "braking": 0xC1BDCF61, "boot": 0x77ED7830, "auxlights_off": 0x95C7FDC7, "lightsoff": 0x0B745B2D, "unlock": 0x9479D7A1, "neons": 0x402618A9, "int_ceilinglights": 0x3579AD9F}
# What those of them move, for the groups in which a lamp of ours may take their place: our animation moves these lamps along, so they go on as before
KEPT = {"nighttime": ("headlight_low_left", "headlight_low_right", "taillight_l", "taillight_r", "platelight", "dashglow"), "braking": ("brakelight_l", "brakelight_r", "brakelight_m"),
        "left_indicator": ("indicator_lf", "indicator_lr", "indicator_lm", "indicator_lm1"), "right_indicator": ("indicator_rf", "indicator_rr", "indicator_rm", "indicator_rm1"),
        "reversing": ("reversinglight_l", "reversinglight_r"), "neons": ("neon_l", "neon_r", "neon_f", "neon_b")}
KEPT["hazard"] = KEPT["left_indicator"] + KEPT["right_indicator"]
BURNS = {"left_indicator": 6, "right_indicator": 6, "hazard": 6}                       # the curve they get, 1 (steady) for the others
SPEEDS = {"left_indicator": 11.25, "right_indicator": 11.25, "hazard": 11.25}          # and the speed when the car says nothing else: one blink takes .76 s. The game's own indicators have 11
# lights that stand in the game's list: (model, colour). The names are the game's own, solved from their numbers
LIGHTS = {"amber": (0xB852AEB4C73A422C, 0x20F1CDED), "red": (0xB852AEB4C73A422C, 0x9872324C),
          "accent_red": (0xC09F9B3844D4CDC9, 0xECD47E90), "accent_green": (0xC09F9B3844D4CDC9, 0xA8EC6B48), "accent_cyan": (0xC09F9B3844D4CDC9, 0x6EC21BCD), "accent_pink": (0xC09F9B3844D4CDC9, 0xFC5DA2D0),
          "accent_orange": (0xC09F9B3844D4CDC9, 0xA7D38566), "accent_blue": (0x697B22CF76029756, 0xA18A9EFA), "accent_white": (0x697B22CF76029756, 0xB01B1A2A),
          "aux_white": (0x33CD4B00FCDF4693, 0x10B4F46D), "aux_red": (0x33CD4B00FCDF4693, 0x61A1227D), "aux_blue": (0x33CD4B00FCDF4693, 0x1AD536D3), "indicator_amber": (0xE55CC9DE5DAC0806, 0x2C3C8EA6)}
MOST = 96                                   # lamps on one car
POINTS = 8192                               # light points on one car. The game's own have up to 179


def number(name):
    """The game's number of a name. 8 hexadecimal digits are a number already."""
    if isinstance(name, int):
        return name
    return int(name, 16) if re.fullmatch(r"[0-9A-Fa-f]{8}", name) else hash32(name.lower())


def turn(way):
    """The turn that makes a lamp shine that way: the shortest one from straight down."""
    x, y, z = way
    long = math.sqrt(x * x + y * y + z * z)
    if not long or not math.isfinite(long):
        raise ValueError("A lamp needs a direction")
    x, y, z = x / long, y / long, z / long
    if z > .999999:                         # straight up: half a turn around the car's length
        return 0., 1., 0., 0.
    q = (y, -x, 0., 1. - z)                 # (0, 0, -1) x way, and 1 + their product
    n = math.sqrt(sum(v * v for v in q))
    return tuple(v / n for v in q)


def light(what):
    if isinstance(what, str):
        if what not in LIGHTS:
            raise ValueError("Unknown light: " + what)
        return LIGHTS[what]
    model, colour = what
    return (int(model, 16) if isinstance(model, str) else model), number(colour)


def curves(one, name):
    steps = [(float(o), int(c)) for o, c in one.get("steps") or [(one.get("offset", 0), one.get("curve", 1))]]
    if not 1 <= len(steps) <= 64 or any(not 0 <= c < 64 or not math.isfinite(o) or abs(o) > 1000 for o, c in steps):
        raise ValueError("Bad curve of the lamp " + str(name))
    return steps


def checked(wish):
    """The same wish with nothing left open, or ValueError."""
    if not isinstance(wish, dict) or set(wish) - {"lamps", "moves", "exchange", "without", "time", "dots", "wide", "pictures"}:
        raise ValueError("Unknown entry in the lamps of this car")
    lamps, seen = [], set()
    for one in wish.get("lamps") or ():
        if set(one) - {"name", "joint", "at", "place", "way", "turn", "light", "set", "group", "curve", "offset", "steps"} or {"at", "place"} <= set(one):
            raise ValueError("Unknown entry in a lamp")
        name = one["name"]
        if not re.fullmatch("[a-z][a-z0-9_]{0,40}", name) or name in seen:
            raise ValueError("Bad or repeated lamp name: " + str(name))
        seen.add(name)
        at = [float(v) for v in one.get("place", one.get("at", (0, 0, 0)))]
        if len(at) != 3 or not all(math.isfinite(v) and abs(v) < 20 for v in at):
            raise ValueError("Bad place of the lamp " + name)
        way = tuple(float(v) for v in one["turn"]) if "turn" in one else turn(one.get("way", (0, 0, -1)))
        if len(way) != 4 or abs(sum(v * v for v in way) - 1) > 1e-3:
            raise ValueError("Bad turn of the lamp " + name)
        slot, group = one.get("set", "neonlight_side"), one.get("group", "neons")
        if group not in GROUPS or slot not in SLOTS:
            raise ValueError(f"The game has no lamp group {group} or no lamp set {slot}")
        steps = curves(one, name)
        lamps.append(dict(name=name, joint=number(one.get("joint", "chassis")), at=at, turn=way, light=light(one["light"]), set=slot, group=group, steps=steps))
    moves = []
    for one in wish.get("moves") or ():
        if set(one) - {"name", "group", "curve", "offset", "steps"} or one["group"] not in GROUPS or one["name"] in seen:
            raise ValueError("Bad entry for a lamp of the donor")
        moves.append(dict(name=one["name"], group=one["group"], steps=curves(one, one["name"])))
    if len(lamps) > MOST:
        raise ValueError(f"More than {MOST} lamps on one car")
    time = {k: float(v) for k, v in (wish.get("time") or {}).items()}
    if set(time) - set(GROUPS) or any(not 0 <= v < 1000 for v in time.values()):
        raise ValueError("Bad speed of a lamp group")
    pictures = {k: PICTURES[v] if v in PICTURES else int(v, 16) for k, v in (wish.get("pictures") or {}).items()}
    if set(pictures) - set(GROUPS) or any(not 0 < v < 1 << 64 for v in pictures.values()):
        raise ValueError("Bad curve picture")
    dots, wide = {}, {}
    for to, given in ((dots, wish.get("dots")), (wide, wish.get("wide"))):
        for joint, places in (given or {}).items():
            rows = [[*(float(v) for v in one[:3]), float(one[3]) if len(one) == 4 else (i + .5) / len(places)] for i, one in enumerate(places)]
            if not rows or any(len(r) != 4 or not all(math.isfinite(v) and abs(v) < 20 for v in r) or not 0 < r[3] < 1 for r in rows):
                raise ValueError("Bad light points on " + str(joint))
            to[number(joint)] = rows
    if set(wide) - set(dots):
        raise ValueError("Points beside a line that is not there")
    if sum(len(v) for to in (dots, wide) for v in to.values()) > POINTS:
        raise ValueError(f"More than {POINTS} light points on one car")
    return dict(dots=dots, wide=wide, lamps=lamps, moves=moves, exchange={number(a): number(b) for a, b in (wish.get("exchange") or {}).items()}, without={number(a) for a in wish.get("without") or ()}, time=time, pictures=pictures)


def joints(section):
    """Where the joints of a finished car sit, from its middle: {name: (x, y, z)}. section: the system part of one of its .zft files. Only joints that are not turned, a lamp on another one would look elsewhere."""
    from reference_fragment import FragmentView
    f = FragmentView(section, b"")
    bones = f.ptr(f.draw + 24)
    count, = struct.unpack_from("<H", f.v, bones + 108)
    names, local, world, out = f.ptr(bones + 40), f.ptr(bones + 56), [], {}
    for j in range(count):
        up, = struct.unpack_from("<H", f.v, names + 80 * j + 70)
        m = struct.unpack_from("<16f", f.v, local + 64 * j)
        turn, place = [m[4 * r:4 * r + 3] for r in range(3)], m[12:15]
        if j:
            above, at = world[up]
            place = tuple(sum(place[k] * above[k][c] for k in range(3)) + at[c] for c in range(3))
            turn = [tuple(sum(row[k] * above[k][c] for k in range(3)) for c in range(3)) for row in turn]
        world.append((turn, place))
        if all(abs(turn[r][c] - (r == c)) < 1e-3 for r in range(3) for c in range(3)):
            first = f.ptr(names + 80 * j + 48)
            out[bytes(f.v[first:first + 128]).split(b"\0")[0].decode("ascii")] = place
    return out


def placed(wish, joints):
    """The wish with every "place" of a lamp turned into "at", its place beside its joint in this very car. joints: what joints() found, or the same by hand."""
    at, lamps = {number(k): v for k, v in joints.items()}, []
    for one in wish.get("lamps") or ():
        one = dict(one)
        if "place" in one:
            joint = one.get("joint", "chassis")
            if number(joint) not in at:
                raise ValueError(f"No lamp can hang on {joint}: this car has no such joint, or it is turned")
            one["at"] = [round(float(a) - float(b), 5) for a, b in zip(one.pop("place"), at[number(joint)])]
        lamps.append(one)
    return {**wish, "lamps": lamps} if lamps else wish


def attach(stock, table, part, wish, *, model, add, addrow, taken=lambda key: False):
    """Gives the body part of one car (its row, not in the table yet) lamps of its own. add(block, bytes) -> reference; addrow(block, bytes) does the same and names the row in the table's root."""
    if any("place" in one for one in wish.get("lamps") or ()):
        raise ValueError("A lamp does not know its place beside its joint yet, see placed()")
    wish = checked(wish)
    for block, kind in KINDS.items():
        if table[block - 1][0] != kind:
            raise ValueError("Unexpected lamp table")

    def own(what):
        key = hash32(f"{model}_{what}")
        if not key or taken(key) or struct.pack("<I", key) in stock:
            raise ValueError("The name of a lamp row is taken: " + what)
        return key

    def numbers(row, field):
        room, count, ref = struct.unpack_from("<IIQ", row, field)
        if not count:
            return []
        kind, at = address(ref, table, 4 * room)
        if kind != 0x4A or count > room:
            raise ValueError("Unexpected list of names")
        return list(struct.unpack_from(f"<{count}I", stock, at))

    def listed(row, field, keys):
        struct.pack_into("<IIQ", row, field, len(keys), len(keys), add(NUMBERS, struct.pack(f"<{len(keys)}I", *keys)) if keys else 0)

    _, size, pointer = table[RECORDS - 1]
    base = pointer & 0x0FFFFFFF
    records = {u("I", stock, at + 8): at for at in range(base, base + size, 80)}
    features = numbers(part, 48)
    mine = [i for i, key in enumerate(features) if key in records]
    if len(mine) != 1:
        raise ValueError("The body part has no light record, or more than one")
    record = bytearray(stock[records[features[mine[0]]]:][:80])
    sets, moves = numbers(record, 16), numbers(record, 48)
    unknown = (set(wish["exchange"]) | wish["without"]) - {*sets, *moves}
    if unknown:
        raise ValueError("The donor has no such lamp set or animation: " + ", ".join(f"{k:08X}" for k in sorted(unknown)))
    sets, moves = ([wish["exchange"].get(k, k) for k in keys if k not in wish["without"]] for keys in (sets, moves))

    for slot in dict.fromkeys(l["set"] for l in wish["lamps"]):
        rows = b"".join(struct.pack("<IIQI12x4f4f", number(l["name"]), l["joint"], l["light"][0], l["light"][1], *l["turn"], *l["at"], 0.) for l in wish["lamps"] if l["set"] == slot)
        key = own("lampset_" + slot)
        addrow(SETS, bytearray(struct.pack("<QIIIIIIQ", 0, key, 0, hash32("lightgroup_" + slot), 0, len(rows) // 64, len(rows) // 64, add(LAMPS, rows))))
        sets.append(key)
    movers = wish["lamps"] + wish["moves"]
    named = {(l["name"], l["group"]) for l in movers}
    for group in dict.fromkeys(l["group"] for l in movers):
        if group in KEPT and PHOENIX.get(group) in moves:
            moves.remove(PHOENIX[group])
            movers += [dict(name=n, group=group, steps=[(0., BURNS.get(group, 1))]) for n in KEPT[group] if (n, group) not in named]
    for group in dict.fromkeys(l["group"] for l in movers):
        moved = b"".join(struct.pack("<IIIIQ", number(l["name"]), 0, len(l["steps"]), len(l["steps"]), add(STEPS, b"".join(struct.pack("<eBx", o, c) for o, c in l["steps"])))
                         for l in movers if l["group"] == group)
        key = own("lightanim_" + group)
        row = bytearray(160)
        struct.pack_into("<IIIIQ", row, 8, key, 0, hash32("lightanim_" + group), 0, wish["pictures"].get(group, CURVES))
        struct.pack_into("<e", row, 40, wish["time"].get(group, SPEEDS.get(group, 1.)))
        struct.pack_into("<IIQ", row, 144, len(moved) // 24, len(moved) // 24, add(MOVED, moved))
        addrow(ANIMATIONS, row)
        moves.append(key)
    if len(set(sets)) != len(sets) or len(set(moves)) != len(moves):
        raise ValueError("The same lamp set or animation twice")
    listed(record, 16, sets)
    listed(record, 48, moves)
    key = own("lights")
    struct.pack_into("<I", record, 8, key)
    addrow(RECORDS, record)
    features[mine[0]] = key
    listed(part, 48, features)
    return key


LESS = (0, 1, 2, 3, 4, 6, 9, 14, 20)        # how the points of a car give way when the start of the game has no room for them: all; without those beside a line; every second, third ... one
FINE, ALONG = 1024, 64                      # places to a millimetre, and so many steps along a line: numbers that come again pack into half the room


def fewer(wish, less):
    """{joint: points} of a wish that was checked. less: one of LESS, or None for all of them exactly as they were given, as a build takes them."""
    if less is None:
        return {j: v + wish["wide"].get(j, []) for j, v in wish["dots"].items()}
    tidy = lambda p: [*(round(v * FINE) / FINE for v in p[:3]), (min(int(p[3] * ALONG), ALONG - 1) + .5) / ALONG]
    return {j: [tidy(p) for p in ([*v, *wish["wide"].get(j, [])] if less == 0 else v[::less])] for j, v in wish["dots"].items()}


def dots(resource, wish, less=None):
    """The car's own table of light points with ours in it. resource: what component_catalog.link_donor_info() and place_lamps() gave, only a copy of it is changed. less: see fewer().
    The names are a hash table: groups of sixteen marks (the low seven bits of the name, 80 = empty) and sixteen rows. A name stands in the group (name >> 7) & (groups - 1) or in the next one with room."""
    wish = fewer(checked(wish), less)
    if not wish:
        return resource
    from late_vehicle_package import directory, system
    data = bytearray(resource[16:])
    table = directory(data)
    rows = [system(p) for kind, n, p in table if kind == 0x35113883 and n == 176]
    if len(rows) != 1:
        raise ValueError("The car has no table of light points of its own")
    row, places, names = rows[0], [], {}
    count, groups, many = u("I", data, row + 112), u("I", data, row + 160), u("I", data, row + 164)
    first = {field: u("Q", data, row + field) for field in (120, 168)}
    _, points = address(first[120], table, 16 * count)
    _, marks = address(first[168], table, 272 * groups)
    old = {}
    for g in range(groups):
        for i in range(16):
            at = marks + 272 * g
            if data[at + i] < 128:
                key, _, start, n = struct.unpack_from("<IIHH", data, at + 16 + 16 * i)
                old[key] = [list(struct.unpack_from("<4f", data, points + 16 * k)) for k in range(start, start + n)]
    if len(old) != many or sum(map(len, old.values())) != count:
        raise ValueError("Unexpected table of light points")
    wish = {key: [old[key][0], *new] if old.get(key) and math.dist(old[key][0][:3], new[0][:3]) > .001 else new for key, new in wish.items()}
    for key, new in sorted({**old, **wish}.items(), key=lambda x: (x[0] not in old, x[0])):
        names[key] = len(places), len(new)
        places += new
    size = 2
    while len(names) >= 14 * size:
        size *= 2
    mark, lines = [bytearray(b"\x80" * 16) for _ in range(size)], [bytearray(256) for _ in range(size)]
    for key, (start, n) in names.items():
        g = key >> 7 & size - 1
        while 128 not in mark[g]:
            g = (g + 1) % size
        i = mark[g].index(128)
        mark[g][i] = key & 127
        struct.pack_into("<IIHH", lines[g], 16 * i, key, 0, start, n)
    fresh = {120: b"".join(struct.pack("<4f", *p) for p in places), 168: b"".join(bytes(m) + bytes(l) for m, l in zip(mark, lines))}
    base = u("Q", data, 56) & 0x0FFFFFFF
    for field, raw in fresh.items():
        block = (first[field] & 0xFFF) - 1
        if first[field] >> 20 or table[block][1] != (16 * count if field == 120 else 272 * groups):
            raise ValueError("The light points share their block with something else")
        data.extend(bytes(-len(data) % 16))
        struct.pack_into("<IIQ", data, base + 16 * block, table[block][0], len(raw), 0x50000000 + len(data))
        data.extend(raw)
    struct.pack_into("<II", data, row + 112, len(places), len(places))
    struct.pack_into("<II", data, row + 160, size, len(names))
    return resource[:16] + bytes(data)
