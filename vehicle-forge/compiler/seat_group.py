"""Map editable seat anchors to verified native sibling joints."""
import struct

import numpy as np

# Astra XO Modkit: where the feet are. Found on 29 December 2026 in the game: the feet of everybody in a car stand on a floor that hangs on the joint "interior", and the game plays the seats, the
# pedals and the gear stick from there (their "mover" joints are set by an animation, moving those does nothing). With the floor of the Phoenix the driver of a tall car lay in the seat, half a metre
# too low with the feet. FLOOR is the foot of the wall in front of the pedals in the Phoenix, measured with the ruler of modkit/garage/people.py: metres ahead of the middle, and over the hubs.
FLOOR = .718, -.132
FAR = 9.                    # metres a seat, the steering wheel and the floor may be away from the ones of the Phoenix. The modkit decides how much of it a vehicle gets (garage/people.py REACH, ASTRIDE, OWN)
WITH_THE_FLOOR = {"seat_base_lf_mover", "seat_base_rf_mover", "gas_mover", "brake_mover", "shifter_arm"}

def anchor_offsets(doc,cfg,reference):
    from complex_drawable import scene_instances
    placement=np.array(scene_instances(doc,cfg,reference,placement_only=True))
    bones=reference["drawable"]["skeleton"]
    # The editor expresses neutral seat positions relative to template
    # seating markers, in oriented glTF coordinates (X, Y up, Z rear).
    out={}
    for side,seat in cfg.get("seat_preview",{}).items():
        name={"left":"seat_dside_f","right":"seat_pside_f"}[side]
        bone,=(b for b in bones if b["name"]==name)
        x,y,z,_=placement@np.r_[seat["position"],1.]
        out[side]=(np.array([x,-z,y])-bone["pivot"]).tolist()
    if not out:raise ValueError("Set a seat anchor before enabling native seat translation")
    return out



def floor_offset(doc,cfg,reference):
    """How far the floor under the feet lies from the donor's, in the game's axes: nothing to the side, metres ahead, metres up. None when the project does not say where it is."""
    from complex_drawable import scene_instances
    if "feet" not in cfg:return None
    at=np.asarray(cfg["feet"],dtype=float)
    if at.shape!=(3,) or not np.isfinite(at).all():raise ValueError("Invalid place of the feet")
    _,y,z,_=np.asarray(scene_instances(doc,cfg,reference,placement_only=True))@np.r_[at,1.]
    return [0.,float(-z-FLOOR[0]),float(y-FLOOR[1])]


def steering_instance(doc,cfg):
    """Resolve one separately modeled steering wheel, excluding road wheels."""
    from complex_drawable import scene_nodes
    import re
    instances,_=scene_nodes(doc,cfg)
    selected=[]
    for i,m,corner in instances:
        if corner:continue
        node=doc["nodes"][i]
        mesh=doc["meshes"][node["mesh"]]
        if re.search(r"steer(?:ing)?[ _-]*wheel",node.get("name","")+" "+mesh.get("name",""),re.I):
            selected.append((i,m))
    return selected[0] if len(selected)==1 else None


def steering_component(doc,data,cfg):
    """Return the unique separately modeled steering surface in oriented source space."""
    from glb_geometry import primitive_streams
    from vehicle_scene import point
    selected=steering_instance(doc,cfg)
    if selected is None:return None
    i,m=selected
    mesh=doc["meshes"][doc["nodes"][i]["mesh"]]
    points=[point(m,(x,z,-y)) for prim in mesh["primitives"] for x,y,z in primitive_streams(doc,data,prim)[0]]
    if points:
        pts=np.asarray(points)
        if np.isfinite(pts).all() and (np.ptp(pts,axis=0)>0).sum()>=2:return pts
    return None


def steering_target(doc, data, cfg):
    """Resolve an explicit source target or a unique separate steering component."""
    if "steering_target" in cfg:
        value=np.asarray(cfg["steering_target"],dtype=float)
        if value.shape!=(3,) or not np.isfinite(value).all():
            raise ValueError("Invalid steering target coordinates")
        return value.tolist()
    pts=steering_component(doc,data,cfg)
    return ((pts.min(0)+pts.max(0))/2).tolist() if pts is not None else None


def steering_position(doc,data,cfg,reference):
    from complex_drawable import scene_instances
    target=steering_target(doc,data,cfg)
    if target is None:return None
    placement=np.asarray(scene_instances(doc,cfg,reference,placement_only=True))
    x,y,z,_=placement@np.r_[target,1.]
    return [float(x),float(-z),float(y)]


def steering_orientation(doc,data,cfg,reference):
    """Fit the wheel plane; leave donor orientation if no unique planar surface is found."""
    from complex_drawable import scene_instances
    matrix=np.asarray(scene_instances(doc,cfg,reference,placement_only=True))
    if "steering_normal" in cfg:
        source=np.asarray(cfg["steering_normal"],dtype=float)
        if source.shape!=(3,) or not np.isfinite(source).all() or np.linalg.norm(source)<1e-8:
            raise ValueError("Invalid steering plane normal")
        fitted=np.linalg.solve(matrix[:3,:3].T,source)
        normal=fitted[[0,2,1]]*[1,-1,1]
        normal/=np.linalg.norm(normal)
    else:
        pts=steering_component(doc,data,cfg)
        if pts is None:return None
        fitted=(np.c_[pts,np.ones(len(pts))]@matrix.T)[:,:3]
        native=fitted[:,[0,2,1]]*[1,-1,1]
        _,scales,axes=np.linalg.svd(native-native.mean(0),full_matrices=False)
        if len(scales)!=3 or scales[1]<=0 or scales[2]>.5*scales[1]:return None
        normal=axes[-1]
    wheel=[b for b in reference["drawable"]["skeleton"] if b["name"]=="steeringwheel"]
    if len(wheel)!=1:return None
    donor=np.asarray(wheel[0]["bind_matrix"]).reshape(4,4)[:3,:3]
    if normal@donor[1]<0:normal=-normal
    # The donor wheel rotates about its local Y axis. Preserve lateral roll.
    x=donor[0]-normal*(donor[0]@normal)
    if np.linalg.norm(x)<1e-6:return None
    x/=np.linalg.norm(x)
    return np.array([x,normal,np.cross(x,normal)]).tolist()


def yaw_matrix(degrees):
    if not np.isfinite(degrees) or abs(degrees)>30:
        raise ValueError("Seat yaw is outside the experimental +/-30 degree range")
    t=np.deg2rad(degrees);c,s=np.cos(t),np.sin(t)
    return np.array([[c,s,0],[-s,c,0],[0,0,1.]])


def translate(section, bones, offsets, base, steering=None, steering_rotation=None, seat_yaws=None, floor=None, tied=False):
    from reference_fragment import FragmentView
    from joint_pose import translate as translate_joints
    names={"left":("seat_dside_f","seat_base_lf"),
           "right":("seat_pside_f","seat_base_rf")}
    positions={}
    rotations={}
    for side,xyz in offsets.items():
        delta=np.asarray(xyz,dtype=float)
        if delta.shape!=(3,) or not np.isfinite(delta).all() or np.linalg.norm(delta)>FAR:          # Astra XO Modkit: .35 and .8 before, too little for a tall car and for the second one on a motorbike
            raise ValueError("Seat offset outside test envelope")
        group=[]
        for name in names[side]:
            matches=[b for b in bones if b["name"]==name]
            if len(matches)!=1:raise ValueError(f"Missing or ambiguous seat joint {name}")
            group.append(matches[0])
        if group[0]["parent"]!=group[1]["parent"]:
            raise ValueError("Seat marker and seat base do not share the verified mover")
        yaw=(seat_yaws or {}).get(side,0)
        turn=yaw_matrix(yaw)
        pivot=np.asarray(group[0]["pivot"])
        for b in group:
            positions[b["name"]]=pivot+delta+(np.asarray(b["pivot"])-pivot)@turn
            if yaw:rotations[b["name"]]=np.asarray(b["bind_matrix"]).reshape(4,4)[:3,:3]@turn
    if steering is not None:
        matches=[b for b in bones if b["name"]=="steeringwheel"]
        target=np.asarray(steering,dtype=float)
        if len(matches)!=1 or target.shape!=(3,) or not np.isfinite(target).all():
            raise ValueError("Missing or invalid steering target")
        if np.linalg.norm(target-np.asarray(matches[0]["pivot"]))>FAR:         # Astra XO Modkit: .35 left the steering wheel of a tall car standing still, and the hands of its driver in the air
            raise ValueError("Steering target outside test envelope")
        positions["steeringwheel"]=target
    fragment=FragmentView(bytearray(section),b"")
    if floor is None:translate_joints(fragment,bones,positions,tied=tied)
    else:
        lift=np.asarray(floor,dtype=float)
        if lift.shape!=(3,) or not np.isfinite(lift).all() or np.linalg.norm(lift)>FAR or any((seat_yaws or {}).values()):
            raise ValueError("Floor offset outside test envelope")
        at={b["name"]:b for b in bones}
        if len(at)!=len(bones) or not {"interior"}<=at.keys():raise ValueError("Missing or ambiguous floor joint")
        cabin=at["interior"]
        positions["interior"]=np.asarray(cabin["pivot"])+lift
        for side,s in (("left","lf"),("right","rf")):         # the backrest stays behind the person
            back="seat_back_"+s
            if side in offsets and back in at:positions[back]=np.asarray(at[back]["pivot"])+np.asarray(offsets[side],dtype=float)
        translate_joints(fragment,bones,positions,tied=tied,allow_child=lambda parent,child:True,
                         stay={b["name"] for b in bones if b["parent"]==cabin["index"]}-WITH_THE_FLOOR)
    from joint_pose import rotate_leaf
    for name,rotation in rotations.items():rotate_leaf(fragment,bones,name,rotation)
    if steering_rotation is not None:
        rotate_leaf(fragment,bones,"steeringwheel",steering_rotation)
    return bytes(fragment.v)


def tie(section, bones, own, donor="phoenix"):
    """Astra XO Modkit: what belongs to a seat that has moved goes along, in a file translate() has finished. own: the path of the donor's file of the same kind.
    Without it the first dent put the driver back on the seat of the Phoenix, under the floor of a tall car (seen in the game on 29 December 2026, see anchors.py)."""
    import anchors
    from reference_fragment import FragmentView, ReferenceFragment
    if donor != "phoenix":
        return section
    fragment = FragmentView(bytearray(section), b"")
    try:
        tied = anchors.follow(fragment, bones, ReferenceFragment(own))
    except (ValueError, KeyError, IndexError, struct.error) as error:             # never a half written file: then it is as it was, and the build says so
        print("Warning: the seats are not tied to the damage cage:", error, flush=True)
        return section
    if tied:
        print("Tied the seats, the floor and the steering wheel to the damage cage", flush=True)
    return bytes(fragment.v)
