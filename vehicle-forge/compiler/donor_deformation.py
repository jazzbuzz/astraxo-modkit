"""Transfer opaque slot 17 records for fitted 1.0.2.1 shells.

The first donor vertex can belong to a door. Its record is unsuitable as a
default for unrelated parts. Keep all eight bytes together and only sample
rigid vertices on the corresponding part of this donor level.
"""
import numpy as np
from panels import JOINTS, PANELS, word
from position_buffer import decode_positions
from reference_fragment import PHYSICAL


def records(v, p, decl, offset, length, count):
    header = word(p, offset + 17*4, "I")
    start = (header >> 8)*2
    if (header & 255 != 0x42 or v[decl+208+33] != 8 or v[decl+260+33] != 16
            or word(v, decl+33*4, "I") != start or not 128 <= start <= length-8*count):
        raise ValueError("Invalid deformation stream")
    return np.frombuffer(p, "<u8", count, offset+start)


def rigid_samples(f, lod):
    level = f.ptr(f.draw+80+8*lod)
    for model in range(word(f.v, level+8)):
        m = f.ptr(f.ptr(level)+8*model)
        for section in range(word(f.v, m+16)):
            geom = f.ptr(f.ptr(m+8)+8*section)
            vb = f.ptr(geom+8)
            decl = f.ptr(vb+64)
            width = f.v[decl+208+20]
            if width not in (1, 2):
                continue
            offset = word(f.v, vb+24, "Q") - PHYSICAL
            length = 4*word(f.v, vb+8, "I")
            count = word(f.v, decl+312, "Q") >> 10
            start = word(f.v, decl+20*4, "I")
            if (not 0 <= offset <= len(f.p)-length or not count
                    or not 128 <= start <= length-width*count):
                raise ValueError("Invalid donor joint stream")
            ids = np.frombuffer(f.p, "<u"+str(width), count, offset+start)
            xyz = decode_positions(f.p, offset, length, count)
            yield ids, xyz, records(f.v, f.p, decl, offset, length, count)


def bindings(f, lod, donor, skeleton, *, panel_roles=None):
    from vehicle_lighting import is_lamp_joint
    bones = {b["name"]: b["index"] for b in skeleton}
    samples = list(rigid_samples(f, lod))
    if not samples:
        raise ValueError(f"No rigid donor geometry at LOD {lod}")
    ids, points, values = (np.concatenate(rows) for rows in zip(*samples))
    result = {}
    roles = JOINTS if panel_roles is None else panel_roles
    for name in ("chassis", *(JOINTS[role] for role in roles)):
        joint = bones[name]
        selected = ids == joint
        # The base Deviant stores its lids on bonnet and boot directly.
        if donor == "deviant" and name in ("bonnet_mesh", "boot_mesh") and not selected.any():
            selected = ids == bones[PANELS[name]]
        if not selected.any():
            raise ValueError(f"No donor deformation samples for {name} at LOD {lod}")
        result[joint] = points[selected], values[selected]
    if panel_roles is not None:
        return result
    # A lamp surface split out of a panel belongs to the lamp. Only use
    # records on that exact joint at this level, never the enclosing panel.
    for name, joint in bones.items():
        if is_lamp_joint(name):
            selected = ids == joint
            if selected.any():
                result[joint] = points[selected], values[selected]
    return result


def part_records(f, skeleton):
    """Records per level for an import without retained donor sections: its body, glass and lamps (Astra XO Modkit).

    A part without records of its own inherits those of the donor's first vertex. That one can belong to a door, and
    after a light impact the body or a headlamp then swings with it (found by T3ddyGrahams, vehicle-forge PR 29).
    Call this before any level is replaced. Glass and lamps without geometry at a level take the records of their own
    joint from the closest level that has some, else the nearest ones of the chassis.
    """
    from vehicle_glass import WINDOW_BONES
    from vehicle_lighting import is_lamp_joint
    bones = {b["name"]: b["index"] for b in skeleton}
    body = bones["chassis"]
    parts = [joint for name, joint in bones.items() if is_lamp_joint(name) or name in WINDOW_BONES.values()]
    found = {}
    for lod in range(4):
        if not word(f.v, f.draw+80+8*lod, "Q"):
            continue
        try:
            rows = list(rigid_samples(f, lod))
        except ValueError:
            continue
        if rows:
            ids, points, values = (np.concatenate(items) for items in zip(*rows))
            found[lod] = {joint: (points[ids == joint], values[ids == joint]) for joint in (body, *parts) if (ids == joint).any()}
    result = {}
    for lod, own in found.items():
        if body in own:
            result[lod] = {body: own[body]}
            for joint in parts:
                near = min((k for k in found if joint in found[k]), key=lambda k: abs(k-lod), default=None)
                result[lod][joint] = own[body] if near is None else found[near][joint]
    return result


def cage_samples(f, donor=None):
    """The free vertices of a donor with their places in the cage. All of its files have the same cage, but only together enough vertices for every box."""
    from reference_fragment import ReferenceFragment
    files = [f]
    if donor:
        from reference_data import reference
        for name in (donor+"_mid.zft", donor+"_hi.zft", donor+".zft"):
            try:
                files.append(ReferenceFragment(reference(name)[0]))
            except (OSError, ValueError, KeyError, LookupError):
                continue
        files = files[1:] or files
    rows = []
    for file in files:
        for lod in range(4):
            if word(file.v, file.draw+80+8*lod, "Q"):
                try:
                    rows += rigid_samples(file, lod)
                except ValueError:
                    continue
    return tuple(np.concatenate(items) for items in zip(*rows)) if rows else None


_cages = {}


LOOSE = ("bumper_f", "bumper_r")          # what the game takes off a car in a hard crash, with a cage of its own (Astra XO Modkit)
TURNS = ("wheel", "hub", "brakedisc", "caliper", "spacer", "camber")         # the joints of the wheels. They have shapes of their own


def cages(f, skeleton, donor=None, wrap=None):
    """{joint: the boxes its vertices may lie in}, for everything on a car that can get a dent: body, glass, lamps, doors and lids. See dents.py (Astra XO Modkit).

    The body has one cage from bumper to bumper, glass and lamps go with it. Doors and lids have their own. Joints without one keep the values of the nearest
    vertex, and a donor that has no cage at all changes nothing. wrap: the cage as it lies around this car, see wrapped().
    """
    from dents import BODY, EDGE, RIGID, Cage, boxes, unpack
    from vehicle_glass import WINDOW_BONES
    from vehicle_lighting import is_lamp_joint
    if donor not in _cages or donor is None:
        samples = cage_samples(f, donor)
        _cages[donor] = samples and (samples[0], unpack(samples[2])[0], boxes(samples[1], samples[2]), samples[1])
    if not _cages[donor]:
        return {}
    ids, numbers, found, _ = _cages[donor]
    if not set(BODY) <= found.keys():
        return {}
    found, added = (wrap.boxes(), wrap.added) if wrap else (found, {})
    edge = EDGE if wrap else 0.
    body, result = Cage(found, BODY, added.get("chassis", ()), edge), {}
    for bone in skeleton:
        name, joint = bone["name"], bone["index"]
        if name == "chassis" or is_lamp_joint(name) or name in WINDOW_BONES.values():
            result[joint] = body
        elif name in JOINTS.values() or name in LOOSE:
            own = set(numbers[(ids == joint) & (numbers < RIGID)].tolist()) & found.keys()
            if own:
                result[joint] = Cage(found, own, added.get(name, ()), edge)
    return result


def wrapped(doc, data, config, reference, donor, items):
    """The damage cage of the donor wrapped around this car, or None when that is not possible (then it stays as it is). items: all pieces of the car as
    complex_drawable.parts gives them. config["added"] are the nodes of parts from the garage: the cage follows the car, not a wing that stands on it."""
    import anchors
    from complex_drawable import scene_instances
    from dents import BODY, RIGID, Wrap
    from reference_data import reference as load
    from reference_fragment import ReferenceFragment
    from vehicle_glass import WINDOW_BONES
    from vehicle_lighting import is_lamp_joint
    from glb_geometry import primitive_streams
    skeleton = reference["drawable"]["skeleton"]
    try:
        stock_file = ReferenceFragment(load(donor+".zft")[0])
        wrap = Wrap(stock_file.v, anchors.Ties(stock_file))
    except (OSError, ValueError, KeyError, LookupError) as error:
        print("Warning: the damage cage stays as it is:", error, flush=True)
        return None
    if not cages(None, skeleton, donor):
        return None
    ids, numbers, _, theirs = _cages[donor]
    names = {b["index"]: b["name"] for b in skeleton}
    group = {i: "chassis" if n == "chassis" or is_lamp_joint(n) or n in WINDOW_BONES.values() else n if n in JOINTS.values() or n in LOOSE else None for i, n in names.items()}
    boxes_of = {"chassis": list(BODY)}
    for i, n in names.items():
        if (n in JOINTS.values() or n in LOOSE) and (own := sorted(set(numbers[(ids == i) & (numbers < RIGID)].tolist()))):
            boxes_of[n] = own
    lid = {item["node"]: JOINTS[role] for role, rows in (config.get("panels") or {}).items() for item in rows if item.get("node")}
    extra, seen = {}, {}
    clear = {i for i, m in enumerate(doc.get("materials", ())) if m.get("alphaMode") == "BLEND" or (m.get("extensions") or {}).get("KHR_materials_transmission", {}).get("transmissionFactor")}
    for node, matrix, corner in scene_instances(doc, config, reference, with_nodes=True):
        if node in set(config.get("added") or ()) and not corner:
            for prim in doc["meshes"][doc["nodes"][node]["mesh"]]["primitives"]:
                m = np.asarray(matrix, float)
                streams = primitive_streams(doc, data, prim)
                p = (np.asarray(streams[0], float).reshape(-1, 3)[:, [0, 2, 1]] * (1, 1, -1)) @ m[:3, :3].T + m[:3, 3]
                extra.setdefault(node, []).append(p[:, [0, 2, 1]] * (1, -1, 1))
                matter = doc["materials"][prim["material"]] if "material" in prim else {}
                if matter.get("alphaMode", "OPAQUE") == "OPAQUE" and prim.get("material") not in clear and not any(matter.get("emissiveFactor", ())):      # no film on a window, no glow
                    seen.setdefault(node, []).append(extra[node][-1][np.asarray(streams[4], int).reshape(-1, 3)])
    extra = {node: np.concatenate(p) for node, p in extra.items()}
    seen = {node: np.concatenate(p) for node, p in seen.items()}
    strange = {str(node) for node in extra}         # by its number (detail.Section), not by its corners: the back of a door has the same ones as its skin, and the skin was left out with it
    items = [(item, getattr(item, "key", "").partition(":")[0] in strange) for item in items]
    ours = {}
    for (points, _, _, _, bone, _), added in items:
        if group.get(bone) in boxes_of and not added:
            ours.setdefault(group[bone], []).append(np.asarray(points, float).reshape(-1, 3))
    ours = {name: np.concatenate(p) for name, p in ours.items()}
    stock = {name: theirs[(numbers < RIGID) & np.isin(ids, [i for i, n in names.items() if n == name])] for name in boxes_of}
    groups = {name: (stock[name], ours[name]) for name in boxes_of if name in ours and len(stock[name])}
    # The boxes of a door are copies of the body's in the donor, and a door hangs in them. So the body goes around the doors, too, and they follow it.
    doors = [name for name in groups if name.startswith("door_")]
    if "chassis" in groups:
        groups["chassis"] = tuple(np.concatenate([groups[name][k] for name in ("chassis", *doors)]) for k in (0, 1))
        for name in doors:
            del groups[name]
    # What the boxes have to hold beside the sheet metal, or it jumps by the gap at the first dent (anchors.py): a lid's hinge, a little in front of the lid, and what carries the wheels. Under a lifted
    # car the axles lie below the body. The boxes reach down to them, as the Phoenix's do.
    around = np.array(list(np.ndindex(2, 2, 2))) * .02 - .01
    hold = {name: [np.asarray(b["pivot"], float) + around for b in skeleton if b["name"] in (anchors.HELD if name == "chassis" else (name,))] for name in ("chassis", "bonnet_mesh", "boot_mesh")}
    wrap.fit([(boxes_of[name], *points, *hold.get(name, ())) for name, points in groups.items()])
    panes = {}                      # windows that hang on their joints: bullets find the glass where it is
    for (points, _, _, _, bone, _), _ in items:
        if names.get(bone) in WINDOW_BONES.values():
            panes.setdefault(names[bone], []).append(np.asarray(points, float).reshape(-1, 3))
    see = {"body": [], "round": [], "glass": []}    # what one sees of the car, as triangles: the shape for walls and bullets lies on it, and leaves the windows open
    for (points, _, _, faces, bone, matter), added in items:
        if not added:
            kind = "round" if str(names.get(bone)).startswith(TURNS) else "glass" if matter in clear else "body"
            see[kind].append(np.asarray(points, float).reshape(-1, 3)[np.asarray(faces, int).reshape(-1, 3)])
    see = {**{kind: np.concatenate(t) if t else np.zeros((0, 3, 3)) for kind, t in see.items()}, "added": list(seen.values())}
    if config.get("seat_preview"):          # and how far the seats are from the donor's (to the side, ahead, up): no shape stands where people sit
        from seat_group import anchor_offsets
        see["seats"] = np.mean(list(anchor_offsets(doc, config, reference).values()), 0)
    wrap.shape = {"theirs": stock, "ours": ours, "added": extra, "see": see, "panes": {name: np.concatenate(p) for name, p in panes.items()}}         # the same measures give the car its shape for walls and bullets, see collision.py
    for node, points in extra.items():
        hang = next((j for prim in doc["meshes"][doc["nodes"][node]["mesh"]]["primitives"] if (j := (prim.get("extras") or {}).get("astraJoint")) in boxes_of), "chassis")
        joint = lid.get(doc["nodes"][node].get("name"), hang)
        wrap.fix(joint, boxes_of.get(joint, boxes_of["chassis"]), points)
    return wrap


def steering_binding(f,lod,donor,skeleton):
    """Use native steering-wheel records, including a matching higher tier if absent."""
    from reference_fragment import ReferenceFragment
    from reference_data import reference
    bone,=(b for b in skeleton if b["name"]=="steeringwheel")
    joint=bone["index"]
    def collect(fragment,level):
        rows=[(points[ids==joint],values[ids==joint]) for ids,points,values in rigid_samples(fragment,level) if (ids==joint).any()]
        if not rows:return None
        points,values=(np.concatenate(items) for items in zip(*rows))
        if not np.all((values&0xffff)==(0x8000|joint)):
            raise ValueError("Invalid native steering deformation owner")
        return points,values
    result=collect(f,lod)
    if result is None:
        # Stock base tiers can omit the cabin wheel. Verified high-tier geometry
        # uses the same named joint, bind matrix and per-vertex owner encoding.
        path,ref=reference(donor+"_hi.zft")
        candidate,=(b for b in ref["drawable"]["skeleton"] if b["name"]=="steeringwheel")
        if candidate["index"]!=joint or not np.allclose(candidate["bind_matrix"],bone["bind_matrix"],atol=3e-6):
            raise ValueError("Incompatible steering joint across donor tiers")
        result=collect(ReferenceFragment(path),0)
    if result is None:raise ValueError("No native deformation samples for the steering wheel")
    return {joint:result}


def wheel_bindings(donor, skeleton, render_joints=None):
    """Use the base wheel skin for the rolling and non-rolling corner joints.

    Astra XO Modkit: a wheel may stand somewhere else on this car, see running_gear.py. It is the same wheel, so its samples go there with it.
    """
    from reference_fragment import ReferenceFragment
    from reference_data import reference
    target = {b["name"]: b for b in skeleton}
    path, ref = reference(donor + ".zft")
    bones = {b["name"]: b for b in ref["drawable"]["skeleton"]}
    rows = list(rigid_samples(ReferenceFragment(path), 0))
    if not rows:
        raise ValueError(f"No native wheel samples for {donor}")
    ids, points, values = (np.concatenate(col) for col in zip(*rows))
    samples = {}
    for corner in ("lf", "rf", "lr", "rr"):
        wheel, caliper = "wheel_"+corner, "caliper_"+corner
        visual = render_joints[corner] if render_joints else wheel
        for name in (wheel,caliper,visual):
            if name not in target or name not in bones:
                raise ValueError(f"Missing native assembly joint {name}")
            bone = bones[name]
            here, there = (np.asarray(b["bind_matrix"], dtype=float).reshape(4, 4) for b in (bone, target[name]))
            if (bone["index"] != target[name]["index"] or bone["parent"] != target[name]["parent"]
                    or not np.allclose(here[:3], there[:3], rtol=0, atol=3e-6)):
                raise ValueError(f"Incompatible {name} across donor tiers")
        way = np.subtract(target[wheel]["pivot"], bones[wheel]["pivot"])
        if bones[visual]["parent"] != bones[wheel]["parent"]:
            raise ValueError(f"Visual wheel outside its suspension at {corner}")
        if bones[wheel]["parent"] != bones[caliper]["parent"]:
            raise ValueError(f"Wheel and caliper need a shared suspension parent at {corner}")
        joint = bones[wheel]["index"]
        fixed = bones[caliper]["index"]
        selected = ids == joint
        records = values[selected]
        if not len(records) or not np.all((records & 0xffff) == (0x8000 | joint)):
            raise ValueError(f"Missing or incompatible native owner for {wheel}")
        xyz = points[selected] + (way if np.abs(way).max() > 3e-6 else 0)
        samples[joint] = xyz, records
        # The remaining 48 bits are spatial deformation samples. Keep them
        # from this corner and replace only the rigid owner in slot 17.
        for owner in (fixed, bones[visual]["index"]):
            if owner != joint:
                samples[owner] = xyz, (records & np.uint64(0xffffffffffff0000)) | np.uint64(0x8000 | owner)
    return samples


def neighbours(points):
    """An order in which points that are close to each other mostly follow each other (Morton curve)."""
    if not len(points):
        return np.empty(0, dtype=int)
    cell = ((points-points.min(axis=0))/max(np.ptp(points, axis=0).max()/1023, 1e-12)).astype(np.int64)
    for shift, mask in ((16, 0x30000ff), (8, 0x300f00f), (4, 0x30c30c3), (2, 0x9249249)):
        cell = (cell | cell << shift) & mask
    return np.argsort(cell[:, 0] | cell[:, 1] << 1 | cell[:, 2] << 2, kind="stable")


def transfer(samples, bone, points):
    if bone not in samples:
        raise ValueError(f"No deformation binding for joint {bone}")
    if hasattr(samples[bone], "values") and not isinstance(samples[bone], dict):        # a cage: every vertex gets a value of its own (Astra XO Modkit)
        return samples[bone].values(points).tobytes()
    source, values = samples[bone]
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    # Neighbours go into the same batch. Then only donor vertices close to a batch can be the nearest of one of its
    # points, and the rest is never compared. The outcome is the same as comparing all of them (Astra XO Modkit).
    order = neighbours(points)
    result = np.empty(len(points), dtype="<u8")
    for i in range(0, len(points), 64):
        rows = order[i:i+64]
        batch = points[rows]
        near = source
        if len(source) > 256:
            low, high = batch.min(axis=0), batch.max(axis=0)
            away = (source[:, 0]-(low[0]+high[0])/2)**2
            for axis in (1, 2):
                away += (source[:, axis]-(low[axis]+high[axis])/2)**2
            # A nearest vertex is at most twice the radius of the batch plus the distance of its center away.
            pick = np.flatnonzero(away <= ((np.sqrt(((high-low)**2).sum())+np.sqrt(away.min()))*(1+1e-9)+1e-9)**2)
            near = source[pick]
        distance = (batch[:, None, 0] - near[:, 0])**2
        for axis in (1, 2):
            distance += (batch[:, None, axis] - near[:, axis])**2
        first = distance.argmin(axis=1)
        result[rows] = values[first if near is source else pick[first]]
    return result.tobytes()
