"""Compile a transformed scene with rigid wheel and optional panel bindings."""
import math
import struct
from glb_geometry import primitive_streams
from meshlet_buffer import NOTE, encode_meshlets, patches
from position_buffer import encode_positions
from reference_fragment import append, VIRTUAL, PHYSICAL
from vehicle_scene import IDENTITY, affine, compose, point, cross
from vertex_attributes import frame_bits,normal_word, tangent_word, encode_uv
from vehicle_lighting import partition
from vehicle_glass import bind_windows, read_windows, write_windows


def scene_nodes(doc, config):
    nodes=doc["nodes"]
    wheelmap={}
    for corner,spec in config["wheels"].items():
        wheelmap.setdefault(spec["node"],[]).append((corner,spec["point"]))
    native=config.get("wheel_source")=="native"
    wheel_meshes=set(config.get("wheel_meshes",[])) if native else set()
    anchors={}
    instances=[]
    active=set()
    def visit(i,parent,corner=None):
        if i in active:
            raise ValueError("Cycle in scene graph")
        active.add(i)
        n=nodes[i]
        matrix=compose(parent,affine(n))
        if n.get("name") in wheelmap:
            roots=wheelmap[n["name"]]
            if len(roots)>1 and not native:
                raise ValueError("Merged wheel meshes require native wheels")
            for key,center in roots:
                anchors[key]=point(matrix,center)
                if key not in config.get("anchor_only",[]):corner=key
        if "mesh" in n and n.get("name") not in wheel_meshes and i not in config.get("ground_planes",[]):
            instances.append((i,matrix,corner))
        for child in n.get("children",[]):visit(child,matrix,corner)
        active.remove(i)
    orientation=affine({"rotation":config["orientation"]})
    for i in doc["scenes"][doc.get("scene",0)]["nodes"]:visit(i,orientation)
    return instances,anchors


def scene_instances(doc, config, reference, *, placement_only=False, with_nodes=False, with_node=False):
    instances,anchors=scene_nodes(doc,config)
    mounts={m["bone"][6:]:m["centre"] for m in reference["wheel_mounts"]}
    target={k:(x,z,-y) for k,(x,y,z) in mounts.items() if k in anchors}
    def delta(mapping,axis,left,right):
        return sum(mapping[k][axis] for k in left)-sum(mapping[k][axis] for k in right)
    track=delta(anchors,0,("lf","lr"),("rf","rr"))
    wheelbase=delta(anchors,2,("lf","rf"),("lr","rr"))
    if not track or not wheelbase:
        raise ValueError("The wheel anchors need a nonzero track and wheelbase")
    sx=delta(target,0,("lf","lr"),("rf","rr"))/track
    sz=delta(target,2,("lf","rf"),("lr","rr"))/wheelbase
    if min(sx,sz)<=0 or not math.isfinite(sx+sz):
        raise ValueError("Check front and left wheel positions. Axles are reversed.")
    scale=(sz,sz,sz) if config.get("uniform_fit") else (sx,abs(sx),sz)
    translation=[sum(target[k][i]-anchors[k][i]*scale[i] for k in anchors)/4 for i in range(3)]
    placement=affine({"translation":translation,"scale":scale})
    if placement_only:return placement
    def place(matrix, corner):
        if corner and config.get("wheel_source", "imported")=="imported":
            # Keep each rotating assembly concentric with its own native hub.
            # A wheelbase correction must not turn a circular rim into an ellipse.
            radial=(scale[1],)*3
            offset=[target[corner][j]-anchors[corner][j]*radial[j] for j in range(3)]
            return compose(affine({"translation":offset,"scale":radial}),matrix)
        return compose(placement,matrix)
    return [(i if with_nodes else doc["nodes"][i]["mesh"],place(m,corner),corner)
            + ((i,) if with_node else ())
            for i,m,corner in instances]


def compatible_samplers(material, row):
    """Keep the color UV contract; never sample a conflicting map at wrong coordinates."""
    pbr=material.get("pbrMetallicRoughness",{})
    def uv(ref):
        t=ref.get("extensions",{}).get("KHR_texture_transform",{})
        return (t.get("texCoord",ref.get("texCoord",0)),tuple(t.get("offset",(0,0))),
                tuple(t.get("scale",(1,1))),t.get("rotation",0))
    base=pbr.get("baseColorTexture")
    metal=pbr.get("metallicRoughnessTexture")
    light=material.get("emissiveTexture")
    result=dict(material)
    notes=[]
    if base and metal and uv(base)!=uv(metal):
        result["pbrMetallicRoughness"]=dict(pbr)
        del result["pbrMetallicRoughness"]["metallicRoughnessTexture"]
        notes.append("Independent metallic/roughness UVs: using source scalar factors")
    if light and row["shader"]!="5a693bbe":
        result.pop("emissiveTexture")
    primary=base or metal or result.get("emissiveTexture")
    normal=material.get("normalTexture")
    if normal and primary and uv(normal)!=uv(primary):
        # The verified native shader writer has no normal sampler binding.
        result.pop("normalTexture")
        notes.append("Unbound normal sampler excluded from primary UV selection")
    return result,notes


def material_uv(material, streams):
    """Bake a common glTF texture transform into the shader's primary channel."""
    pbr = material.get("pbrMetallicRoughness", {})
    transforms = set()
    for ref in (pbr.get("baseColorTexture"), pbr.get("metallicRoughnessTexture"),
                material.get("emissiveTexture"), material.get("normalTexture")):
        if not ref:
            continue
        ext = ref.get("extensions", {})
        if set(ext) - {"KHR_texture_transform"}:
            raise ValueError("Unsupported texture coordinate extension")
        t = ext.get("KHR_texture_transform", {})
        transforms.add((t.get("texCoord", ref.get("texCoord", 0)),
                        tuple(t.get("offset", (0, 0))), tuple(t.get("scale", (1, 1))),
                        t.get("rotation", 0)))
    if not transforms:
        return streams
    if len(transforms) != 1:
        raise ValueError("Separate sampler transforms require independent shader UV inputs")
    channel, (x, y), (sx, sy), angle = transforms.pop()
    key = f"TEXCOORD_{channel}"
    if key not in streams:
        raise ValueError(f"{material.get('name')}: missing {key}")
    c, s = math.cos(angle), math.sin(angle)
    return dict(streams, TEXCOORD_0=[(x+c*sx*u-s*sy*v, y+s*sx*u+c*sy*v)
                                     for u, v in streams[key]])


def placed(m,cof,det,positions,normals):
    """The corners and their directions in the car: point(m, (x, z, -y)) and the directions by the cofactors, for all at once (Astra XO Modkit). Python's
    sum() is copied term by term (surface_frame.fsum), so not one bit changes."""
    import numpy as np
    from surface_frame import fsum, hypot3, table
    x,y,z=table(positions,3).T
    a,b,c=(fsum(row[0]*x,row[1]*z,row[2]*-y,row[3]*1) for row in m[:3])        # the last is a whole number when the matrix has one there, and then so it is in point()
    pts=list(zip(a.tolist(),(-c).tolist(),b.tolist()))
    n=table(normals,3)
    if len(n)!=len(normals):
        raise ValueError("expected three components for each direction")
    a,b,c=(fsum(*(cof[j][k]*n[:,j] for j in range(3)))/det for k in range(3))
    length=hypot3(a,b,c)
    if (length==0).any():
        raise ZeroDivisionError("float division by zero")
    return pts,list(zip((a/length).tolist(),(-c/length).tolist(),(b/length).tolist()))


def clustered(pts,ix,grid):
    """The triangles that are left when corners in one cell of the grid become one, the first of them: as before, for all corners at once (Astra XO Modkit)."""
    import numpy as np
    if not len(ix):
        return []
    from surface_frame import table
    cell=table(pts,3)/grid
    if not (np.abs(cell)<2.**62).all():             # NaN, or a cell beyond what int64 holds: the old way, with its error and Python's big numbers
        representatives={}
        remap=[representatives.setdefault(tuple(round(a) for a in p),i) for i,p in enumerate(cell.tolist())]
        return [v for j in range(0,len(ix),3) for face in [tuple(remap[k] for k in ix[j:j+3])] if len(set(face))==3 for v in face]
    cell=np.rint(cell).astype(np.int64)          # round() is half to even, so is rint
    order=np.lexsort(cell.T[::-1])                  # stable: in each cell its first corner comes first
    cell=cell[order]
    new=np.r_[True,(cell[1:]!=cell[:-1]).any(1)]
    first=np.empty(len(order),np.int64)
    first[order]=order[new][np.cumsum(new)-1]
    faces=first[np.asarray(ix,np.int64)].reshape(-1,3)
    return faces[(faces[:,0]!=faces[:,1])&(faces[:,1]!=faces[:,2])&(faces[:,0]!=faces[:,2])].ravel().tolist()


def parts(doc,data,config,reference,grid,lamps=None,led_slots=None,*,panel_sections=None):
    from panels import assignments, JOINTS
    bones={b["name"]:b["index"] for b in reference["drawable"]["skeleton"]}
    wheel_source = config.get("wheel_source", "imported")
    if wheel_source not in ("native", "imported"):
        raise ValueError(f"unknown wheel_source {wheel_source!r}")
    from wheel_assembly import CORNERS, rolling_joints
    # Every donor has hubs. A bare skeleton keeps its wheels on their sockets.
    rolling=rolling_joints(bones) if {"hub_rf","hub_rr"}<=bones.keys() else {c:"wheel_"+c for c in CORNERS}
    instances=scene_instances(doc,config,reference,with_nodes=True)
    selected=assignments(doc,config,instances)
    from seat_group import steering_instance
    steering=steering_instance(doc,config) if config.get("apply_seat_anchors") else None
    steering_node=steering[0] if steering is not None and "steeringwheel" in bones else None
    collapsed={}
    surviving=set()
    section=0
    for node,m,corner in instances:
        if corner and wheel_source == "native":
            continue
        columns=list(zip(*(r[:3] for r in m[:3])))
        cof=[cross(columns[(i+1)%3],columns[(i+2)%3]) for i in range(3)]
        det=sum(x*y for x,y in zip(columns[0],cof[0]))
        if abs(det)<=1e-12*min(1,math.prod(math.hypot(*c) for c in columns)):raise ValueError("singular scene transform")     # Astra XO Modkit: tiny units are not flat
        mesh=doc["meshes"][doc["nodes"][node]["mesh"]]
        indices=mesh.get("_source_primitives",range(len(mesh["primitives"])))
        for index,prim in zip(indices,mesh["primitives"],strict=True):
            role=selected.get((node,index))
            positions,normals,_,uv,ix=primitive_streams(doc,data,prim)
            if "material" in prim:
                uv=material_uv(doc["materials"][prim["material"]],uv)
            pts,ns=placed(m,cof,det,positions,normals)
            if det<0:ix[1::3],ix[2::3]=ix[2::3],ix[1::3]
            lamp = None if corner or not lamps else lamps.get((node,index))
            leds = None if corner or not led_slots else led_slots.get((node,index))
            source_ix=ix
            reduced=None
            if grid and config.get("detail") and not lamp and not leds and node!=steering_node:
                from detail import reduce       # Astra XO Modkit: keeps the shape, see compiler/detail.py
                reduced=reduce(config["detail"],grid,node,index,pts,ns,uv,ix)
            if reduced is not None:
                ix=reduced
            elif grid and not lamp and not leds and node!=steering_node:
                ix=clustered(pts,ix,grid)
            switched=(prim.get("extras") or {}).get("astraLamp")        # Astra XO Modkit: the glass of a lamp the game switches, see glow.switched()
            bowl=(prim.get("extras") or {}).get("astraBowl")            # and what shines behind it. It hangs on the lamp itself
            binding = rolling[corner] if corner else "steeringwheel" if node==steering_node and not role else "chassis"
            if switched and not corner and switched+"_glass" in bones:
                role,binding,ix=None,switched+"_glass",source_ix
            if bowl and not corner and bowl in bones:
                role,binding,ix,switched=None,bowl,source_ix,bowl
            if switched and "TEXCOORD_3" in uv:                         # how much each corner of this glass glows by itself, see encode_section()
                uv={"cover" if k=="TEXCOORD_3" else k:v for k,v in uv.items()}
            hang=(prim.get("extras") or {}).get("astraJoint")           # a bumper hangs on a joint that comes off in a hard crash, see loose.py of the modkit
            if hang and not corner and not role and binding=="chassis" and hang in bones:
                binding=hang
            if role:
                binding=JOINTS[role]
                if binding not in bones:
                    raise ValueError(f"{role} needs joint {binding}")
                simplified_away=not ix
                if simplified_away:
                    # Keep small trim such as a handle attached to its panel.
                    # A whole panel lost to simplification is still a fit error.
                    collapsed[role]=index
                    if reduced is not None:     # Astra XO Modkit: smaller than the allowed error, and counted as gone
                        continue
                    ix=source_ix
            if corner:
                component = config["wheels"][corner].get("material_bones", {}).get(str(prim["material"]))
                if component is not None:
                    binding = component + "_" + corner
            groups = partition(ix,lamp,binding)
            for joint, slot, faces in ((joint, slot, faces) for joint, triangles in groups.items()
                                       for slot, faces in partition(triangles,leds,prim["material"]).items()):
                for at in range(0,len(faces),65535):
                    batch=faces[at:at+65535];used=list(dict.fromkeys(batch))
                    local={old:new for new,old in enumerate(used)}
                    if role and joint == binding:
                        if not simplified_away:
                            surviving.add(role)
                        if panel_sections is not None:
                            panel_sections.setdefault(role,[]).append(section)
                    section+=1
                    from detail import section as piece         # Astra XO Modkit: knows which part of the model it is, for detail.lower()
                    yield piece(([pts[i] for i in used],[ns[i] for i in used],
                                 {k:[v[i] for i in used] for k,v in uv.items()},
                                 [local[k] for k in batch],bones[joint],slot),node,index,lamp or leds or switched)
    for role,index in collapsed.items():
        if role not in surviving:
            raise ValueError(f"{role} primitive {index} disappeared at LOD grid {grid}")


LOOK=4      # goes up when cars have to be built again to look right in the game. It is written into every package, and the modkit offers it for older ones. 2 and 3: bullet holes and paint stay on a car. 4: the high beam has a lamp of its own, beams at night, rims of GTA 5 cars are no rubber

# Every corner carries two times four bytes beside its place and direction, slots 1 and 12. They mean something else for each kind of material. Until
# 28 December 2026 every corner of a car had the ones of the donor's first corner, 7f00003c and cf80fea0, and the second makes the game light every triangle
# flat, however smooth the directions are: hoods and fenders like cut paper. With the most common value of the game's own Phoenix they are smooth, seen in
# the real game with only these bytes changed. The others are what the Phoenix has on its glass, its lights and its plain parts (Astra XO Modkit).
SMOOTH_LIGHT=bytes.fromhex("0080803f")
CORNERS={
    0x412da645:{1:bytes.fromhex("ffffffff"),12:SMOOTH_LIGHT},                    # plain: paint, metal, leather, rubber
    0xfa9cc069:{1:bytes.fromhex("7fffffff"),12:bytes.fromhex("ffff0000")},       # glass. The first byte is the number of the window, here none
    0x5a693bbe:{1:bytes.fromhex("ffffffff"),12:bytes.fromhex("ffffffff")},       # what glows
}


# The glass over a lamp hangs on the joint of its lamp, and its corners say what kind it is. The game lights it by the two. Slot 1 has the kind in its third
# byte: 4 in front, 5 at the back, 6 and 7 the turn signals in front and behind. Slot 12 starts with a mark, and its last byte is how much the glass itself covers and glows: next to
# nothing on a headlight, where one looks into the bowl, two fifths on a red taillight. These are the values of the game's own Phoenix, the middle one of each lamp. Only the turn
# signals in front are clear there: ours keep the colour somebody gave them.
LAMP_GLASS=0x389206d1
LAMPS=((r"headlight(_hi)?_",4,0x02,0x06),(r"(tail|brake)light_",5,0x0e,0x60),(r"reversinglight_",5,0x02,0x56),(r"indicator_[lr]f_",6,0x0a,0x50),(r"indicator_[lr]m_",6,0x0a,0x18),
       (r"indicator_[lr]r_",7,0x0a,0x60),(r"indicator_[lr]m1_",7,0x0a,0x18),(r"bootlight_",255,0x02,0x6e))


# Slot 13 says how a corner shines with its lamp: ff ff, how strong, and which light of the lamp (1 or 2). Only lamps have it, the pattern corner of a car does not,
# so our lamps stayed dark in the game until 28 December 2026. {slot: (its number in the description, width, kind in the stream, kind in the description)}
ADDED={13:(26,4,0x26,28)}


# The bowl behind the glass of a lamp shines by itself with its lamp, the closer to it the more. In front the light of the lamp does it, so the bowls there do not.
PAINTED_BY_GAME,BOWL=0x4aa38282,0x03b27476
SOLID=PAINTED_BY_GAME,0x412da645,0x476ac73a          # paint, all other plain matter, and both of them far away
BOWLS=((r"headlight_hi_","ffff0002"),(r"headlight_","ffff0001"),(r"(tail|brake)light_","ffffff01"),(r"boot","ffffff01"),(r"interiorlight","ffff0002"),(r"indicator_[lr][fm]$","ffff0002"))
PAINTED=bytes.fromhex("4080fe3f")           # slot 12 on the body of the game's own car


def corner_values(v,group,material,joint="",place=None):
    """What the corners of a piece carry in slots 1, 12 and 13, by the shader of its material and, for a lamp, by its joint. place: of its finish in the list of the car."""
    table,count=struct.unpack_from("<QH",v,group+16)
    if not 0<=material<count:raise ValueError("invalid material index")
    shader,=struct.unpack_from("<I",v,struct.unpack_from("<Q",v,table-VIRTUAL+8*material)[0]-VIRTUAL)
    if shader==LAMP_GLASS:
        import re
        kind,mark,cover=next(((k,m,c) for pattern,k,m,c in LAMPS if re.match(pattern,joint)),(255,0x02,0xff))
        return {1:bytes((0x3f,0xff,kind,0xff)),12:bytes((mark,0,0,cover)),13:bytes.fromhex("3b008000" if kind in (5,7) else "4c008000")}
    if place is not None and shader in (PAINTED_BY_GAME,BOWL):
        if shader==PAINTED_BY_GAME:
            return {1:bytes((0,0,0,place)),12:PAINTED}
        import re
        return {1:bytes((0,0,0,place)),12:SMOOTH_LIGHT,13:bytes.fromhex(next((x for pattern,x in BOWLS if re.match(pattern,joint)),"ffffff02"))}
    return CORNERS.get(shader,{12:SMOOTH_LIGHT})


def _too_far(values):
    """Whether a picture place lies beyond what 16 bits hold with 8192 steps to the picture."""
    import numpy as np
    from surface_frame import table
    a=table(values,2) if len(values) else np.zeros((0,2))
    if not np.isfinite(a).all():
        return any(not -32768<=round(x*8192)<=32767 for pair in values for x in pair)        # the old way, with its error
    a=np.rint(a*8192)
    return not ((a>=-32768)&(a<=32767)).all()


class DrawableWriter:
    joint_names={}
    finish={}                   # {number of a material: the place of its finish}, see finishes.py (Astra XO Modkit)
    finish12={}                 # {number of a material: slot 12 of its corners}: body paint, trim outside and the cabin differ on the Phoenix, see finishes.corner12 (Astra XO Modkit)
    wrap=None                   # a dictionary all versions of a car share: the damage cage wrapped around it, see dents.py (Astra XO Modkit)
    size=None                   # lowest and highest corner of the car: how it lies on the map for dirt, water and damage, see wear.py (Astra XO Modkit)

    def __init__(self,f,slot_base):
        self.f=f;self.slot_base=slot_base
        self.deformation=None
        self.joint_deformation={}
        self.wheel_samples={}
        self.digests=set()
        self.level=f.ptr(f.draw+80)
        self.model=f.ptr(f.ptr(self.level))
        self.geom=f.ptr(f.ptr(self.model+8))
        self.vb=f.ptr(self.geom+8);self.holder=f.ptr(self.geom+64);self.ib=f.ptr(self.holder)
        self.decl=f.ptr(self.vb+64)
        self.start=struct.unpack_from("<Q",f.v,self.vb+24)[0]-PHYSICAL
        self.header=bytes(f.p[self.start:self.start+128])
        words=struct.unpack_from("<20I",self.header)
        self.channels={}
        for ch in range(52):
            width=f.v[self.decl+208+ch]
            if not width:continue
            offset=struct.unpack_from("<I",f.v,self.decl+4*ch)[0]
            slot,=[i for i,w in enumerate(words) if (w>>8)*2==offset]
            self.channels[slot]=(ch,width,words[slot]&255,bytes(f.p[self.start+offset:self.start+offset+width]))
        if self.channels[8][1] not in (1,2):raise ValueError("expected rigid bone stream")

    def buffer(self,template,data):
        f=self.f
        desc=f.clone(template,80)
        f.link(desc+40,f.clone(f.ptr(template+40),32))
        struct.pack_into("<I",f.v,desc+8,len(data)//4)
        struct.pack_into("<Q",f.v,desc+24,PHYSICAL+append(f.p,data,16))
        return desc

    def geometry(self,pts,ns,uv,ix,bone,corners=None,layers=False):
        cut=None
        if getattr(self,"creases",False) and hasattr(self.joint_deformation.get(bone),"cut"):     # Astra XO Modkit: no triangle bends with two boxes, see dents.py
            cut=self.joint_deformation[bone].cut(pts,ns,uv,ix)
            if cut is not None:
                try:                                    # a big piece may have no room for more triangles in its index list: then it stays as it is
                    encode_meshlets(cut[0],patches(cut[0],cut[3]))
                except ValueError:
                    cut=None
            if cut is not None:
                before=len(pts)
                pts,ns,uv,ix,cut,origin=cut
                corners={slot:(b"".join(value[4*i:4*i+4] for i in origin) if len(value)==4*before else value) for slot,value in (corners or {12:SMOOTH_LIGHT}).items()}
        f=self.f;count=len(pts)
        import numpy as np
        from surface_frame import extremes, frames, table
        from vertex_attributes import nearer, shading_words
        points,ns=table(pts,3),table(ns,3)            # Astra XO Modkit: all corners at once from here on, the same numbers, the same words
        uv={k:table(v,2) for k,v in uv.items()}
        if "TEXCOORD_0" in uv and self.channels.get(3,(0,0,0))[2]==0x28 and _too_far(uv["TEXCOORD_0"]):
            # The game's own cars have the short format on all their paint, half as many bytes. The picture stays the same.
            moved=nearer(uv["TEXCOORD_0"],ix)
            if moved is not None:
                origin,ix,near=moved
                corners={slot:(b"".join(value[4*i:4*i+4] for i in origin.tolist()) if len(value)==4*count else value) for slot,value in (corners or {12:SMOOTH_LIGHT}).items()}
                points,ns,uv=points[origin],ns[origin],{**{k:v[origin] for k,v in uv.items()},"TEXCOORD_0":near}
                count,cut=len(origin),None if cut is None else np.asarray(cut)[origin]
        normal,tangent=shading_words(ns,*frames(points,ns,uv.get("TEXCOORD_0"),ix))
        if self.size is not None and 4 in self.channels:        # its own place on the map for every spot, and the tangent goes along that map
            from wear import laid
            origin,ix,places=laid(points,ns,ix,self.size)
            corners={slot:(b"".join(value[4*i:4*i+4] for i in origin.tolist()) if len(value)==4*count else value) for slot,value in (corners or {12:SMOOTH_LIGHT}).items()}
            points,ns,normal,uv=points[origin],ns[origin],normal[origin],{**{k:v[origin] for k,v in uv.items()},"TEXCOORD_1":places}
            count,ix,cut=len(origin),ix.ravel(),None if cut is None else np.asarray(cut)[origin]
            _,tangent=shading_words(ns,*frames(points,ns,places,ix))
        normal,tangent=normal.tobytes(),tangent.tobytes()
        vertices=bytearray(self.header);quant,packed=encode_positions(points);vertices[96:128]=quant
        joint_width=max(self.channels[8][1],2 if bone>255 else 1)
        payload={0:packed,2:normal,11:tangent,8:bone.to_bytes(joint_width,"little")*count}
        channels=dict(self.channels)
        added=[slot for slot in corners or () if slot not in channels and slot in ADDED]          # Astra XO Modkit: what lamps have beyond the pattern
        for slot in added:
            channels[slot]=(*ADDED[slot][:3],bytes(4))
        for slot,value in (corners or {12:SMOOTH_LIGHT}).items():
            if channels.get(slot,())[1:3]==(4,0x26):
                payload[slot]=value if len(value)==4*count else value*count             # one for all corners, or each its own
        if cut is not None:
            payload[17]=cut.tobytes()
        elif bone in self.joint_deformation:
            from donor_deformation import transfer
            payload[17]=transfer(self.joint_deformation,bone,points)
        elif self.deformation is not None:
            from donor_deformation import transfer
            payload[17]=transfer(self.deformation,bone,points)
        promoted_uv=set()
        for k,slot in enumerate((3,4,14,15)):
            if slot in self.channels:
                values=uv.get(f"TEXCOORD_{k}",np.zeros((count,2)))
                fmt=self.channels[slot][2]
                if fmt==0x28 and _too_far(values):
                    fmt=0x42
                    promoted_uv.add(slot)
                payload[slot]=encode_uv(values,fmt)
            elif f"TEXCOORD_{k}" in uv:raise ValueError("reference cannot represent source UV channel")
        decl=f.clone(self.decl,320)
        for slot in added:
            ch,width,_,kind=ADDED[slot]
            f.v[decl+208+ch],f.v[decl+260+ch]=width,kind
        for slot,(ch,width,fmt,default) in channels.items():
            if slot in promoted_uv:
                width,fmt=8,0x42
                f.v[decl+208+ch]=8
                f.v[decl+260+ch]=16
            if slot==8 and joint_width!=width:
                width=joint_width
                f.v[decl+208+ch]=2
                f.v[decl+260+ch]=57
            raw=payload.get(slot)
            if raw is None:raw=default*count
            if len(raw)!=width*count:raise ValueError("stream width disagreement")
            start=append(vertices,raw,4)
            struct.pack_into("<I",vertices,slot*4,(start//2)<<8|fmt)
            struct.pack_into("<I",f.v,decl+4*ch,start)
        append(vertices,b"",4)
        key=struct.unpack_from("<Q",f.v,decl+312)[0]
        struct.pack_into("<Q",f.v,decl+312,(count<<10)|((key&1023)+4*(joint_width-self.channels[8][1]+4*len(promoted_uv)+4*len(added))))
        vb=self.buffer(self.vb,vertices);f.link(vb+64,decl)
        if not layers:                          # what one looks through keeps its order, it is drawn in layers
            ix=patches(points,ix)
        indices=encode_meshlets(points,ix,joint_width=joint_width,joint=bone);ib=self.buffer(self.ib,indices)
        holder=f.clone(self.holder,16);f.link(holder,ib)
        groups,faces,entries=struct.unpack_from("<III",indices)
        struct.pack_into("<HHI",f.v,holder+8,groups&65535,faces,NOTE|entries<<8|f.v[holder+12])
        geom=f.clone(self.geom,80);f.link(geom+8,vb);f.link(geom+64,holder)
        import mmh3
        digest=mmh3.hash64(bytes(vertices)+indices,signed=False)[0]
        while digest in self.digests:digest=(digest+1)&0xffffffffffffffff
        self.digests.add(digest)
        struct.pack_into("<Q",f.v,geom+48,digest)
        return geom,extremes(points)

    def solid(self,item):
        """Whether an item is paint or another plain matter. Glass, lamps and what glows are not."""
        table,count=struct.unpack_from("<QH",self.f.v,self.f.group+16)
        material=self.slot_base+item[5]
        if not 0<=material<count:raise ValueError("invalid material index")
        shader,=struct.unpack_from("<I",self.f.v,struct.unpack_from("<Q",self.f.v,table-VIRTUAL+8*material)[0]-VIRTUAL)
        return shader in SOLID and "cover" not in item[2]

    def encode_section(self,item):
        pts,ns,uv,ix,bone,slot=item
        values=corner_values(self.f.v,self.f.group,self.slot_base+slot,self.joint_names.get(bone,""),self.finish.get(slot))
        if slot in self.finish12 and values.get(12)==PAINTED:
            values={**values,12:self.finish12[slot]}
        if "cover" in uv:           # Astra XO Modkit: the light of a lamp reaches some seven centimetres inside it. Farther away the glass has to glow by itself, so each corner has its own last byte
            cover,uv=uv["cover"],{k:v for k,v in uv.items() if k!="cover"}
            if values.get(1,b"")[:2]==b"\x3f\xff":
                values={**values,12:b"".join(values[12][:3]+bytes((min(255,max(0,round(255*c[0]))),)) for c in cover)}
        from vehicle_glass import is_glass
        layers=values.get(1,b"")[:2]==b"\x3f\xff" or is_glass(self.f.v,self.f.group,self.slot_base+slot)
        g,b=self.geometry(pts,ns,uv,ix,bone,values,layers)
        return VIRTUAL+g,self.slot_base+slot,b,bone

    def level_data(self,sections, *, include_root=False):
        f=self.f
        count=len(sections)
        if not 0<count<65536:raise ValueError("invalid geometry count")
        geometry,materials,bounds,section_bones=zip(*sections)
        model=f.clone(self.model,64)
        from native_palette import section_masks
        palette_count=struct.unpack_from("<H",f.v,self.geom+44)[0]
        if palette_count != self.skeleton_count or palette_count % 256 != f.v[model+48]:
            raise ValueError("unsupported reference skeleton palette")
        masks=b"".join(j if isinstance(j,bytes) else
                       section_masks([j],palette_count,f.v[model+49],include_root=include_root or j in self.wheel_samples)
                       for j in section_bones)
        f.link(model+40,append(f.v,masks))
        f.link(model+8,append(f.v,struct.pack("<"+"Q"*count,*geometry)))
        struct.pack_into("<HH",f.v,model+16,count,count)
        struct.pack_into("<H",f.v,model+54,count)
        f.link(model+32,append(f.v,struct.pack("<"+"H"*count,*materials)))
        lo=tuple(map(min,zip(*(b[0] for b in bounds))));hi=tuple(map(max,zip(*(b[1] for b in bounds))))
        raw=b"".join(struct.pack("<4f4f",*a,0,*b,0) for a,b in [(lo,hi),*bounds])
        f.link(model+24,append(f.v,raw))
        return model,lo,hi,bounds

    def groups(self,sections,most=65535,*,include_root=False):
        """One version of the car: (its record, lowest and highest corner, the room of each part). Astra XO Modkit: in groups of at most `most` parts, see foremost.py."""
        f=self.f
        cut=[sections[i:i+most] for i in range(0,len(sections),most)] or [sections]
        models,lows,highs,bounds=zip(*(self.level_data(part,include_root=include_root) for part in cut))
        self.sizes=[len(part) for part in cut]
        table=append(f.v,struct.pack("<"+"Q"*len(models),*(VIRTUAL+model for model in models)))
        level=append(f.v,struct.pack("<QHHI",VIRTUAL+table,len(models),len(models),0))
        return level,tuple(map(min,zip(*lows))),tuple(map(max,zip(*highs))),[box for part in bounds for box in part]

    def replace(self,doc,data,config,reference,grid,lamps=None,led_slots=None):
        f=self.f
        skeleton=reference["drawable"]["skeleton"]
        self.skeleton_count=len(skeleton)
        self.panel_sections={}
        self.hinges={}
        self.creases=bool(config.get("cut_creases")) and not grid      # Astra XO Modkit: only the closest version gets more triangles
        donor=config.get("donor","phoenix")
        preserve=config.get("retain_donor_windows",False)
        if donor=="deviant" and not preserve:
            raise ValueError("Deviant requires retained donor glass")
        if config.get("panels"):
            from panels import alignment, folds, JOINTS, mapping, read_groups
            joints=mapping(skeleton,read_groups(f,skeleton),donor)
        bones={b["name"]:b["index"] for b in reference["drawable"]["skeleton"]}
        self.joint_names={index:name for name,index in bones.items()}
        # Astra XO Modkit: glass that nothing breaks. Without the table of its panes the game has no pieces to break it into.
        windows={} if config.get("solid_glass") and not preserve else read_windows(f.v)
        if config.get("crack_glass"):
            from vehicle_glass import bulletproof
            windows=bulletproof(windows)                # it gets cracks and holds
        if preserve or config.get("panels"):
            from donor_deformation import bindings
            if self.channels.get(17,())[:3]!=(33,8,0x42):
                raise ValueError("Unexpected donor deformation channel")
        if preserve:
            from donor_sections import retain
            extra=retain(f,donor,windows,skeleton)
        spare={}
        if not preserve and getattr(self,"channels",{}).get(17,())[:3]==(33,8,0x42):
            from donor_deformation import part_records
            spare=part_records(f,skeleton)
        cage={}
        if not preserve and getattr(self,"channels",{}).get(17,())[:3]==(33,8,0x42):
            from donor_deformation import cages
            cage=cages(f,skeleton,donor)
        self.wheel_samples={}
        if config.get("wheels") and config.get("wheel_source","imported")=="imported" and self.channels.get(17,())[:3]==(33,8,0x42):
            from donor_deformation import wheel_bindings
            from wheel_assembly import rolling_joints
            self.wheel_samples=wheel_bindings(donor,skeleton,rolling_joints(bones))
        self.window_slots={}
        bounds_by_level=[]
        for lod in range(4):
            at=f.draw+80+8*lod
            if struct.unpack_from("<Q",f.v,at)[0]:
                # Each present native LOD owns its model list and buffer descriptors.
                from seat_group import steering_instance
                steering=steering_instance(doc,config) if config.get("apply_seat_anchors") else None
                # bind_windows may split glass onto its own joints. Only replace
                # the chassis and selected panel records on this path.
                self.joint_deformation = dict(spare.get(lod,{}))
                if config.get("panels") and not preserve:
                    self.joint_deformation.update(bindings(f, lod, donor, skeleton, panel_roles=config["panels"]))
                self.joint_deformation.update(cage)         # Astra XO Modkit: its own place in the cage for every vertex, see dents.py
                self.joint_deformation.update(self.wheel_samples)
                if steering is not None and "steeringwheel" in bones and 17 in self.channels:
                    from donor_deformation import steering_binding
                    self.joint_deformation.update(steering_binding(f,lod,donor,skeleton))
                items=parts(doc,data,config,reference,grid,lamps,led_slots)
                if self.size is None and 4 in getattr(self,"channels",{}):
                    from wear import size
                    items=list(items)
                    shared=self.wrap if self.wrap is not None else {}
                    if "size" not in shared:                # the first version decides for all, or dirt would jump when the game changes to another one
                        shared["size"]=size(items)
                    self.size=shared["size"]
                if self.wrap is not None and cage:
                    from donor_deformation import cages, wrapped
                    if "made" not in self.wrap:             # the close-up version comes first, it has the whole shape
                        items=list(items)
                        self.wrap["made"]=wrapped(doc,data,config,reference,donor,items)
                    if self.wrap["made"]:
                        self.joint_deformation.update(cages(f,skeleton,donor,self.wrap["made"]))
                if (config.get("detail") or {}).get("low"):     # Astra XO Modkit: the second version in this file is a lighter one, see compiler/detail.py
                    if bounds_by_level:
                        from detail import lower
                        from vehicle_glass import is_glass
                        items=lower(first,config["detail"],lambda slot: is_glass(f.v,f.group,self.slot_base+slot))
                    else:
                        items=first=list(items)
                if preserve:
                    self.deformation=bindings(f,lod,donor,skeleton)
                    encoded=[self.encode_section(item) for item in items]
                    slots=dict.fromkeys(windows,len(encoded))
                    encoded.extend(extra[lod])
                else:
                    from foremost import GROUP,arranged,grouped,plan        # Astra XO Modkit: the game draws bullet holes and paint on the first parts of a group only
                    items=list(items)
                    if not bounds_by_level:                     # all versions in this file have the same parts
                        order=plan(items,self.solid)
                    encoded,slots=grouped(*bind_windows(arranged(items,order),f,self.slot_base,bones,windows,self.encode_section))
                level,lo,hi,bounds=self.groups(encoded,include_root=True) if preserve else self.groups(encoded,GROUP)
                sections={}
                if config.get("panels"):
                    by_joint={bones[joint]:role for role,joint in JOINTS.items()}
                    for index,(_,_,_,joint) in enumerate(encoded):
                        if isinstance(joint,int) and joint in by_joint:
                            sections.setdefault(by_joint[joint],[]).append(index)
                    if sections.keys()!=config["panels"].keys():
                        raise ValueError("Missing or unselected moving panels")
                if bounds_by_level and (sections!=self.panel_sections or slots!=self.window_slots):
                    raise ValueError("Inconsistent panel or glass assignments across drawable LODs")
                self.panel_sections=sections
                self.window_slots=slots
                for role,ids in sections.items():
                    pivot=joints[JOINTS[role]]["pivot"]
                    self.hinges[role]=alignment(role,pivot,[bounds[i] for i in ids],folds(((config.get("gear") or {}).get("swing") or {}).get(role)))
                f.link(at,level)
                bounds_by_level.append(bounds)
        if not bounds_by_level:
            raise ValueError("Missing drawable levels")
        write_windows(f.v,windows,self.window_slots)
        self.unmatched_windows=sorted(windows.keys()-self.window_slots.keys())
        self.streaming_rows(bounds_by_level)
        lo=tuple(map(min,zip(*(a for level in bounds_by_level for a,b in level))))
        hi=tuple(map(max,zip(*(b for level in bounds_by_level for a,b in level))))
        center=tuple((a+b)/2 for a,b in zip(lo,hi))
        struct.pack_into("<4f",f.v,f.draw+32,*center,math.dist(center,hi))
        struct.pack_into("<3f",f.v,f.draw+48,*lo);struct.pack_into("<3f",f.v,f.draw+64,*hi)
        return len(bounds)


    def streaming_rows(self,bounds_by_level):
        # Version 3: level -> model -> geometry -> spatial texture-streaming elements.
        # Layout follows OpenRage geometry/cut and geometry_replace.
        f=self.f
        table=f.ptr(f.draw+176)
        if f.v[f.draw+184]!=3:
            raise ValueError("unrecognized drawable streaming table")
        levels=len(bounds_by_level)
        count=len(bounds_by_level[0])
        if any(len(level)!=count for level in bounds_by_level):
            raise ValueError("Inconsistent section counts across streaming levels")
        density=bytes(f.v[f.ptr(table):f.ptr(table)+16])
        boxes=b"".join(struct.pack("<20f",*lo,0,*hi,0,1,0,0,0,0,1,0,0,0,0,1,0)
                       for bounds in bounds_by_level for lo,hi in bounds)
        def ranges(n,width):
            return b"".join(struct.pack("<HH",i*width,(i+1)*width) for i in range(n))
        n=count*levels
        sizes=getattr(self,"sizes",None) or [count]         # Astra XO Modkit: the parts of each group, the same in every version
        if sum(sizes)!=count:
            raise ValueError("The groups do not hold all parts")
        ends=[sum((sizes*levels)[:k]) for k in range(len(sizes)*levels+1)]
        parts=b"".join(struct.pack("<HH",a,b) for a,b in zip(ends,ends[1:]))
        for row,(raw,items) in enumerate(((density*n,4*n),(ranges(levels,len(sizes)),levels),
                (parts,levels*len(sizes)),(ranges(n,1),n),(boxes,n))):
            field=table+16*row
            f.link(field,append(f.v,raw))
            struct.pack_into("<HHI",f.v,field+8,items,items,0)
