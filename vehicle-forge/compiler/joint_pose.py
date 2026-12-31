"""Translate named native skeleton targets using validated resource pointers."""
import struct
import numpy as np

def translate(fragment, bones, positions, *, allow_child=None, stay=(), tied=False):
    """Move joints to `positions`. What hangs on a moved joint goes along (when allow_child agrees), or to a place of its own when it is named in `positions`, too.
    stay: names of joints that hang on a moved one and don't go along. They, and all that hangs on them, may have been moved before by somebody else (lamps are).
    tied: the record of what bends in a crash is made anew afterwards (seat_group.tie). It notes the anchor of every joint in the damage cage, and around a body as small as a motorbike
    that one lies beside the joint: up to 5 centimetres for the seats of the Phoenix. So its numbers go along without being compared."""
    if not positions:
        return
    v, ptr = fragment.v, fragment.ptr
    sk = ptr(fragment.draw+24)
    descriptors, inverse, local = (ptr(sk+field) for field in (40,48,56))
    if len(bones) != struct.unpack_from("<H",v,sk+108)[0]:
        raise ValueError("Skeleton count mismatch")
    world = ptr(ptr(160)+32) if struct.unpack_from("<Q",v,160)[0] else None
    pending = {}

    def shift(at, expected, delta):
        old = np.asarray(struct.unpack_from("<3f",v,at))
        if at in pending or expected is not None and not np.allclose(old,expected,rtol=0,atol=3e-6):
            raise ValueError(f"Incompatible joint pose table: {name} stands at {old.round(4).tolist()}, not at {np.round(expected,4).tolist()}")
        pending[at] = old+delta

    def matrix(bone):
        return np.asarray(bone["bind_matrix"]).reshape(4,4)

    offsets = {}
    for b in bones:
        i, parent, name = b["index"], b["parent"], b["name"]
        if name in positions:
            if parent is None or parent in offsets and allow_child is None:
                raise ValueError("Unsupported target joint hierarchy")
            delta = positions[name] - np.asarray(b["pivot"])
            local_delta = (delta - offsets.get(parent,0)) @ np.linalg.inv(matrix(bones[parent])[:3,:3])
            shift(descriptors+80*i+16,b["translation"],local_delta)
            shift(local+64*i+48,b["translation"],local_delta)
        elif parent in offsets and name in stay:
            back = offsets[parent] @ np.linalg.inv(matrix(bones[parent])[:3,:3])
            for at in (descriptors+80*i+16,local+64*i+48):
                shift(at,struct.unpack_from("<3f",v,at),-back)
            continue
        elif parent in offsets:
            if allow_child is None or not allow_child(bones[parent]["name"],name):
                raise ValueError(f"Unexpected child of target joint: {name}")
            delta = offsets[parent]
        else:
            continue
        offsets[i] = delta
        inv = np.linalg.inv(matrix(b))
        shift(inverse+64*i+48,inv[3,:3],-delta @ inv[:3,:3])
        if world is not None:
            shift(world+48*i+16,None if tied else b["pivot"],delta)
    if set(positions)-{bones[i]["name"] for i in offsets}:
        raise ValueError("Missing target joint")
    for at, xyz in pending.items():
        struct.pack_into("<3f",v,at,*xyz)


def tie(fragment, bones, names):
    """Astra XO Modkit: hang joints on the joint above their own parent, without moving them. For the glass of a door: the game rolls the window down with the joint between the two.

    A skeleton says four times how its joints hang together, all of it read off the Phoenix on 29 December 2026: the list of parents (skeleton +0x40), and in the 80 bytes of each joint the next
    one on the same parent (+0x44, 65535: none), its parent (+0x46), its own number (+0x48, +0x4c) and the first number behind all that hangs on it (+0x4e). Only for the last joint of a chain."""
    v, ptr = fragment.v, fragment.ptr
    sk = ptr(fragment.draw+24)
    rows, local, parents = ptr(sk+40), ptr(sk+56), ptr(sk+64)
    number = {b["name"]: b["index"] for b in bones}
    half = lambda at: struct.unpack_from("<H", v, at)[0]
    for name in names:
        i = number[name]
        mover = half(rows+80*i+70)
        if mover != i-1 or bones[mover]["parent"] is None:
            raise ValueError("Unsupported joint hierarchy: "+name)
        above = half(rows+80*mover+70)
        if half(parents+2*i) != mover or half(rows+80*i+68) != 65535 or half(rows+80*mover+68) != 65535 or half(rows+80*i+78) != i+1 or half(rows+80*mover+78) != i+1:
            raise ValueError("Unsupported joint hierarchy: "+name)
        table = [np.eye(4) for _ in range(2)]
        for m, k in zip(table, (i, mover)):
            m[:, :3] = np.frombuffer(bytes(v[local+64*k:local+64*k+64]), "<f4").reshape(4, 4)[:, :3]
        own = table[0] @ table[1]
        for k in range(4):
            struct.pack_into("<3f", v, local+64*i+16*k, *own[k, :3])
        struct.pack_into("<4f", v, rows+80*i, *rotation_quaternion(own[:3, :3]))
        struct.pack_into("<3f", v, rows+80*i+16, *own[3, :3])
        struct.pack_into("<H", v, parents+2*i, above)
        struct.pack_into("<H", v, rows+80*i+70, above)
        struct.pack_into("<H", v, rows+80*mover+68, i)
        struct.pack_into("<H", v, rows+80*mover+78, i)


def rotation_quaternion(row):
    """Native row-vector rigid transform to XYZW quaternion."""
    m=np.asarray(row,dtype=float).T
    if m.shape!=(3,3) or not np.allclose(m@m.T,np.eye(3),atol=2e-5) or not np.isclose(np.linalg.det(m),1.,atol=2e-5):
        raise ValueError("Invalid rigid joint orientation")
    # Eigenvector of the symmetric quaternion matrix avoids singular cases at 180 degrees.
    a,b,c=m[0];d,e,f=m[1];g,h,i=m[2]
    k=np.array([[a-e-i,b+d,c+g,h-f],[b+d,e-a-i,f+h,c-g],[c+g,f+h,i-a-e,d-b],[h-f,c-g,d-b,a+e+i]])
    _,vectors=np.linalg.eigh(k)
    q=vectors[:,-1];return q if q[3]>=0 else -q


def rotate_leaf(fragment,bones,name,rotation):
    """Replace a verified rigid leaf orientation, retaining its current translation."""
    from vehicle_scene import affine
    f=fragment;v=f.v;ptr=f.ptr;sk=ptr(f.draw+24)
    descriptors,inverse,local=(ptr(sk+field) for field in (40,48,56))
    world=ptr(ptr(160)+32) if struct.unpack_from("<Q",v,160)[0] else None
    bone,=(b for b in bones if b["name"]==name)
    i=bone["index"]
    if bone["parent"] is None or any(b["parent"]==i for b in bones):raise ValueError("Unsupported animated joint hierarchy")
    parent=np.asarray(bones[bone["parent"]]["bind_matrix"]).reshape(4,4)
    def matrix(at):
        m=np.eye(4);m[:,:3]=np.array([struct.unpack_from("<3f",v,at+16*j) for j in range(4)]);return m
    old=matrix(local+64*i);oldbind=old@parent
    q=struct.unpack_from("<4f",v,descriptors+80*i)
    if not np.allclose(np.asarray(affine({"rotation":q}))[:3,:3].T,old[:3,:3],atol=3e-5):
        raise ValueError("Inconsistent native joint quaternion")
    if not np.allclose(matrix(inverse+64*i),np.linalg.inv(oldbind),atol=3e-5):
        raise ValueError("Inconsistent native inverse bind")
    target=np.asarray(rotation,dtype=float)
    worldq=rotation_quaternion(target)
    new=old.copy();new[:3,:3]=target@np.linalg.inv(parent[:3,:3]);localq=rotation_quaternion(new[:3,:3]);inv=np.linalg.inv(new@parent)
    if world is not None:
        q=struct.unpack_from("<4f",v,world+48*i+32)
        if not np.allclose(np.asarray(affine({"rotation":q}))[:3,:3].T,oldbind[:3,:3],atol=3e-5):raise ValueError("Inconsistent native world quaternion")
        struct.pack_into("<4f",v,world+48*i+32,*worldq)
    struct.pack_into("<4f",v,descriptors+80*i,*localq)
    for j in range(3):struct.pack_into("<3f",v,local+64*i+16*j,*new[j,:3])
    for j in range(4):struct.pack_into("<3f",v,inverse+64*i+16*j,*inv[j,:3])
