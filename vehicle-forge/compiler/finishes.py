"""The finishes of the game, by their names (Astra XO Modkit).

Nearly everything on a car of the game is drawn with one paint of two layers. What it looks like stands in a list of 256 places that every car carries in its
own data: a number at each corner says which place it belongs to, and the place has the name of a finish, like `chrome`, `black plastic1` or `leather black2`.
Our cars have a list of their own, so they can ask for any finish of the game by name.
A second list says for every place what kind of surface it is: paint under a clear coat, a mirror, brushed metal, rubber ... That is what makes a finish shine the way it does,
and a colour of ours (native_materials.TINT) lies on every one of them. `chrome/paint` is the finish chrome on the surface of the body.

What the years do to a surface stands in more lists: how it scratches, how rough its clear coat gets, what dirt does to it. So a surface is not only its kind. A place of ours
takes over every row of the place where the game's own car has the same surface. With the kind alone, paint stood on a place that wears like steel, and its clear coat was dull.

One thing no list explains: the paint of a body has its clear coat on the places of the Phoenix and on place 255, and on none of our others. There it looks as if it had stood in the sun
for years, with the same numbers in every row. Seen with 20 balls side by side on 28 December 2026. So paint always gets place 255. Mirrors and metal don't mind.

The game itself paints over some places, seen on 28 December 2026 with a car that had chrome on all of them: the body colour, the trim, the seats and the plates
of the car it lends us stand there. The places from 220 on are ours. dev/notes/finishes.md has the whole story.
"""
import struct

PLACES = tuple(range(255, 219, -1))
BLOCK = 0x3D9AEF8B              # the list in <model>_vehicleinfostr.zmt: 256 times the finish and two more names, each as a number
KINDS = 0xF5908771              # the second list: 256 times 36 bytes, the first four are the kind of surface
SURFACES = {                    # {name: (kind, the place where the game's own Phoenix has it)}. All 83 of its kinds were seen with our colour on them in the game on 28 December 2026
    "paint": (0xE0DC4C3A, 0),       # its body: the colour lies under a clear coat
    "lamp": (0x10CAC127, 11),       # the bowls of its lamps: the clearest mirror
    "mirror": (0xF89912AE, 33),
    "steel": (0x30873903, 31),      # metal with a soft shine
    "aluminium": (0x0F474DC0, 23),  # softer
    # Astra XO Modkit, 29 December 2026: every solid part of ours goes onto the game's paint, like on the Phoenix, where marks of bullets and dirt can stick.
    # The kinds are those of the Phoenix's parts of that sort (dev/notes/finishes.md). How each one shines in the game is measured with the chart car c_chart.
    "pearl": (0x5BC39423, 2),       # the other kind of its body paint
    "carbon": (0x1B50CD93, 118),    # carbon fibre
    "matte": (0x13B2D8A6, 92),      # black plastic2, dull
    "satin": (0x43755C56, 40),      # black plastic1, a soft shine
    "plastic": (0xE9B9DA2A, 7),     # black plastic1 outside
    "rubber": (0xB5AEACD7, 30),     # rubber trim
    "leather": (0xB4A12A90, 46),    # leather of the seats
}
CABIN = {"leather"}                 # slot 12 of their corners is the one of the cabin
TWELVE = {"paint": bytes.fromhex("4080fe3f"), "pearl": bytes.fromhex("4080fe3f"), "cabin": bytes.fromhex("0080803f"), "trim": bytes.fromhex("4080803f")}
ROWS = (                        # every list with something for each of the 256 places: which one, its size, where in it, bytes for one place
    (KINDS, 9216, 0, 36), (0x00000013, 1536, 0, 2), (0x00000013, 1536, 512, 2), (0x00000013, 1536, 1024, 2), (0x0000004A, 4096, 0, 16), (0x00000001, 256, 0, 1), (0xB5FEB11F, 1536, 0, 6),
)


def joaat(name):
    value = 0
    for byte in name.lower().encode("ascii"):
        value = ((value + byte) * 1025) & 0xFFFFFFFF
        value ^= value >> 6
    value = (value * 9) & 0xFFFFFFFF
    return ((value ^ (value >> 11)) * 32769) & 0xFFFFFFFF


def corner12(name):
    """Slot 12 of the corners of a finish: the Phoenix has 4080fe3f on its body paint, 4080803f on trim, plastic and rubber outside, 0080803f in the cabin
    (measured by area on phoenix_hi, 29 December 2026). Mirrors and metal keep the one of the body, as seen in the game on our rims."""
    surface = name.partition("/")[2]
    if surface in CABIN:
        return TWELVE["cabin"]
    if surface in ("matte", "satin", "plastic", "rubber", "carbon"):
        return TWELVE["trim"]
    return TWELVE["paint"]


def places(rows):
    """{finish or finish/surface: its place} for a list of materials as automotive.plan makes them. The same materials give the same places, wherever this is asked."""
    names = sorted({row["finish"] for row in rows if row.get("finish")}, key=lambda name: (not name.endswith("/paint"), name))         # paint first, on 255
    if len(names) > len(PLACES):
        raise ValueError(f"A car can have {len(PLACES)} finishes of the game at once, this one asks for {len(names)}")
    return dict(zip(names, PLACES))


def write(payload, rows):
    """The data of a car with its own names in the list. payload is the whole file."""
    wanted = places(rows)
    if not wanted:
        return payload
    from late_vehicle_package import directory, system
    spots = {}
    for kind, size, at in directory(payload[16:]):
        spots.setdefault((kind, size), []).append(16 + system(at))
    if any(len(spots.get(key, ())) != 1 for key in {(BLOCK, 3072), *((kind, size) for kind, size, _, _ in ROWS)}):
        raise ValueError("The list of finishes is missing in the data of the car")
    out = bytearray(payload)
    for name, place in wanted.items():
        name, _, surface = name.partition("/")
        struct.pack_into("<I", out, spots[BLOCK, 3072][0] + 12 * place, joaat(name))
        if not surface:
            continue
        kind, like = SURFACES[surface]
        if struct.unpack_from("<I", payload, spots[KINDS, 9216][0] + 36 * like)[0] != kind:
            raise ValueError("The game's own car has another surface at place " + str(like))
        for table, size, start, wide in ROWS:
            at = spots[table, size][0] + start
            out[at + wide * place:at + wide * (place + 1)] = payload[at + wide * like:at + wide * (like + 1)]
    return bytes(out)
