"""Which joint carries an imported wheel, and which of the donor's own wheel parts it replaces.

Taken from Vehicle Forge at b1e9ac99 (27 December 2026). The rest of that file, a planner that tells the pieces of a
wheel apart by their shape, is left out: Astra XO Modkit knows its pieces and names them in `wheel_components`.
"""
CORNERS = frozenset(("lf","rf","lr","rr"))
FAMILIES = frozenset(("rims","tyres","brakediscs","calipers"))


def validate_components(parts):
    if (not isinstance(parts,list) or not all(isinstance(part,str) for part in parts)
            or not set(parts) <= FAMILIES or not set(parts).intersection(("rims","tyres"))
            or len(parts)!=len(set(parts))):
        raise ValueError("Invalid imported wheel components")
    return frozenset(parts)


def rolling_joints(names):
    """The native wheel socket on the right runs counter to the visible tread.

    The spacer and hub roll with the disc. Use the same-side spacer when
    present, or its coaxial hub. Never change a mechanical joint's pose.
    """
    names = list(names)
    result = {}
    for c in sorted(CORNERS):
        joint = "wheel_"+c
        if c.startswith("r"):
            joint = "spacer_wheel_"+c if "spacer_wheel_"+c in names else "hub_"+c
        if names.count(joint) != 1:
            raise ValueError(f"Missing or ambiguous wheel rendering joint {joint}")
        result[c] = joint
    return result
