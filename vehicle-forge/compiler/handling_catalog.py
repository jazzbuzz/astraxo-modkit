"""Private build 1.0.2.1 HANDLING_FILE. Keep the donor catalog local."""
import hashlib
import struct
import zlib
from late_vehicle_package import hash32

STOCK = '4d7adac9aba0ed0e68e7f182caefe062a41176b8456ab84312cb376aaef8becd'
STRIDES = {65:208,111:248,93:352,20:48,96:72,63:56,112:40,86:528}


def framed(body):
    frame = len(body) - 20
    if body[frame:frame+8] != b"CHKS\0\0\0\x14" or body[-4:] != b"zppp":
        raise ValueError("unsupported checksum frame")
    struct.pack_into(">II", body, frame + 8, 0, 0)
    h = 0x3fac7125
    for byte in body:
        h = ((h + (byte if byte < 128 else byte - 256)) * 0x401) & 0xffffffff
        h ^= h >> 6
    h = h * 9 & 0xffffffff
    struct.pack_into(">II", body, frame + 8, len(body), (h ^ (h >> 11)) * 0x8001 & 0xffffffff)
    return bytes(body)


def original(path):
    chunks=[]
    with path.open('rb') as f:
        f.seek(473280512)
        for _ in range(59):
            start=f.tell()
            raw=f.read(65536)
            stream=zlib.decompressobj()
            data=stream.decompress(raw,65537)
            if not stream.eof or len(data)>65536:
                raise ValueError('Invalid local handling chunk')
            chunks.append(data)
            f.seek((start+len(raw)-len(stream.unused_data)+15)&~15)
    payload=b''.join(chunks)
    if hashlib.sha256(payload).hexdigest()!=STOCK:
        raise ValueError('Unsupported local handling catalog')
    return payload


def split(payload):
    end=struct.unpack_from('>I',payload,4)[0]
    offset=0x790
    blocks={}
    for i in range(1,121):
        length=struct.unpack_from('<I',payload,12+16*(i-1))[0]
        offset=(offset+15)&~15
        blocks[i]=bytearray(payload[offset:offset+length])
        offset+=length
    if offset!=end or payload[end:end+4]!=b'LSCH':
        raise ValueError('Invalid handling catalog boundaries')
    return blocks


# SDK trial bounds for this donor, not engine-wide limits.
FIELDS = {
    "fSuspensionRaise": (105,156,0.02,0,0.05),
    "fEngineInertia": (93,24,0.165,0.01,1.0),
    "fMass": (65,8,1660,150,4000),
    "fBrakeForce": (86,180,0.375,0.04,1.3),
    "fSteeringLock": (86,8,0.725,0.1,0.99),
    # Astra XO Modkit: the Handling page (modkit/garage/handling.py). Bounds only ever grow: an installed car is checked against this table at every start.
    # The donor's values were read byte for byte from the stock catalog. Names in quotes of our own ("fCentreOfMassZ") are labels for one float of a Vec3 or an unnamed field.
    "fTractionBias": (86,256,0.5035,0.40,0.64),
    "fBrakeBias": (86,184,0.54,0.1,0.9),
    "fHandBrakeForce": (86,204,0.39,0.04,1.5),
    "fLowSpeedTractionLossMult": (86,264,0.82,0,2.5),
    "fCentreOfMassZ": (65,40,0.21,-0.25,0.55),
    "fInertiaZ": (65,56,1.775,0.9,3.0),
    "fDownforce112": (112,24,0.85,0,3.0),
    "fDriveBias": (86,96,0,0,1),          # the share of the engine that goes to the front wheels
    # An engine of its own (modkit/garage/motor.py, docs/ENGINE.md), read in the game's code and measured on its runway on 2 January 2027.
    # The speed in m/s at the highest revs of the last gear (from 45 m/s on the game takes a little less). Nothing else sets the top speed, and no car gets past it.
    "fMaxFlatVelocity": (111,156,60,5,170),
    "fEngineTorqueMultiplier": (93,32,453,5,9000),      # Nm where the curve is 1
    "fEngineBraking": (93,28,62,0,600),                 # Nm the engine holds back at the highest revs without gas
    "fTurboSpool": (93,76,0.5,0.05,8),                  # how fast the turbo comes, in halves a second from empty (-1) to full (+1)
    "fTurboFull": (93,80,0,-0.5,1.5),                   # what a full turbo adds to the force, in parts of it. No car of the game uses the three, the code for it is there and works
    "fTurboEmpty": (93,84,0,-0.8,0.5),                  # and an empty one
    "fGearUpSeconds": (111,132,0.42,0.01,1.5),
    "fGearDownSeconds": (111,136,0.08,0.005,1.0),
    "fInitialDragCoeff": (65,12,0.00049,0.0001,0.002),  # the air holds back with .9 times this times the speed squared, whatever the car weighs
}


# Astra XO Modkit: what is more than one number. The gears lie in a list of block 16 (reverse first, below zero), the force over the revs in a curve of block 13 with its points
# in block 118. Both are the donor's, so a car with an own set gets a list and a curve of its own, as its tyres do. All of a set or nothing of it:
# "gear.1" to "gear.N" without a hole, each longer than the one before; "revs.idle", "revs.top" and the force at CURVE points evenly apart between them.
CURVE,GEARS = 10,10
MOTOR = {
    "revs.idle": (850,10,4000),
    "revs.top": (5000,1500,22000),
    **{f"torque.{i+1}": (v,0,1) for i,v in enumerate((0.68,0.8278,0.9267,0.984,0.9876,0.9415,0.8589,0.7655,0.6787,0.58))},
    "gear.R": (-2.78,-15,-0.2),
    **{f"gear.{i+1}": (v,0.1,15) for i,v in enumerate((2.8,1.99,1.39,1.0)+(1.0,)*(GEARS-4))},
}
GEAR_LIST,CURVES,CURVE_POINTS = (111,184,16),(93,16,13,48),(118,20)


# Astra XO Modkit: what each axle has of its own, as "front.fSuspensionRaise". Its place in the block, the donor's value in front and behind, and the bounds.
# Raise is how far the springs hold the body up, the limits are how far a wheel may go up and down from there.
AXLES = {
    "fSuspensionRaise": (156,(0.02,0.02),-0.35,0.5),
    "fSuspensionUpperLimit": (140,(0.1,0.12),0.02,0.6),
    "fSuspensionLowerLimit": (144,(-0.155,-0.155),-0.7,-0.02),
    # How hard the springs are held back going in and coming out, and the bar that keeps the car flat in a bend. Front and rear differ, so they live here and not in FIELDS.
    "fSuspensionCompDamp": (8,(0.258,0.258),0.05,0.8),
    "fSuspensionReboundDamp": (12,(0.574,0.568),0.1,1.6),
    "fAntiRollBarForce": (172,(0,0),0,1),
}


# Astra XO Modkit: the two tyres of a car, front and rear, in block 8 (struct 0xCCF2259C, 52 bytes each), reached from the 86 record at +504. The names are ours:
# the two floats fit a grip curve's top and bottom (GTA V's fTractionCurveMax/Min), but their real names are not known. Shared with the Phoenix, so extend copies them first.
TYRES = {
    "fTyreGripMax": (36,(1.49,1.49),0.2,3.2),
    "fTyreGripMin": (40,(1.2,1.2),0.15,3.4),
    "fTyreLateral": (8,(30.0,30.0),10,60),          # 30 in every car of the game. Measured 29 December 2026: smaller turns the car in harder (Quick turns: yaw 37/41/46 deg/s at 45/30/18)
}
TYRE = 52


def per_axle(field,table=None):
    """(0 in front or 1 behind, place, the donor's value, low, high) for a value of one axle, else None. `table` TYRES asks for a tyre."""
    table=AXLES if table is None else table
    end,_,name=str(field).partition(".")
    if end not in ("front","rear") or name not in table:
        return None
    place,own,low,high=table[name]
    return ("front","rear").index(end),place,own[end=="rear"],low,high


def flat():
    """Every key a car may carry, as {key: (the donor's value, low, high)}; one per axle as "front.x" and "rear.x". What the page shows."""
    out={k:tuple(v[-3:]) for k,v in FIELDS.items()}
    for table in (AXLES,TYRES):
        for name,(_,own,low,high) in table.items():
            for i,end in enumerate(("front","rear")):
                out[end+"."+name]=(own[i],low,high)
    return {**out,**MOTOR}


def motor(values):
    """([reverse, first gear, ...] or None, [(revs, force), ...] or None) a car has of its own, else ValueError for half a set."""
    own=[k for k in values if k in MOTOR]
    gears=sorted(int(k[5:]) for k in own if k.startswith("gear.") and k!="gear.R")
    ratios=[values[f"gear.{i}"] for i in gears]
    if gears!=list(range(1,len(gears)+1)) or "gear.R" in own and not gears or any(b>=a for a,b in zip(ratios,ratios[1:])):
        raise ValueError("The gears must be a whole set, each longer than the one before")
    need=("revs.idle","revs.top",*(f"torque.{i+1}" for i in range(CURVE)))
    have=[k in values for k in need]
    if any(have) and (not all(have) or values["revs.top"]<values["revs.idle"]+500 or max(values[k] for k in need[2:])<=0):
        raise ValueError("The engine's curve must be whole")
    idle,top=(values["revs.idle"],values["revs.top"]) if all(have) else (0,0)
    return ([values.get("gear.R",MOTOR["gear.R"][0]),*ratios] if gears else None,
            [(0,0),*((idle+(top-idle)*i/(CURVE-1),values[k]) for i,k in enumerate(need[2:]))] if all(have) else None)


def validate(values,private):
    if not isinstance(values,dict) or (values and private is not True):
        raise ValueError("Handling overrides require a private profile")
    for field,value in values.items():
        if field not in FIELDS and field not in MOTOR and not per_axle(field) and not per_axle(field,TYRES) or type(value) not in (int,float):
            raise ValueError("Unsupported handling property: "+str(field))
        low,high=(per_axle(field) or per_axle(field,TYRES) or FIELDS.get(field) or MOTOR[field])[-2:]
        if not low<=value<=high:
            raise ValueError(f"{field} must be between {low} and {high}")
    motor(values)
    return values


def extend(stock,names,overrides=None,*,donors=None):
    names=tuple(names)
    overrides=overrides or {}
    if set(overrides).difference(names):
        raise ValueError("Handling profile missing for override")
    if hashlib.sha256(stock).hexdigest()!=STOCK:
        raise ValueError('Unexpected handling catalog version')
    blocks=split(stock)
    refs,root,profiles=blocks[7],blocks[62],blocks[79]
    stock_pool=bytes(blocks[105])
    stock_tyres=bytes(blocks[8])
    count=1097
    if struct.unpack_from('<QHH',root)!=(7,count,count) or len(profiles)!=72*count:
        raise ValueError('Unexpected root handling array')
    keys=[struct.unpack_from('<I',profiles,i*72+8)[0] for i in range(count)]
    table=bytearray(refs[:count*8])
    if donors is None:
        donors = dict.fromkeys(names,"phoenix")
    for name in sorted(names):
        from donor_profiles import require
        profile=require(donors.get(name))
        if profile=="deviant" and overrides.get(name):
            raise ValueError("Deviant requires its stock handling settings")
        donor=keys.index(hash32(profile))*72
        values=validate(overrides.get(name,{}),True)
        key=hash32(name)
        if not key or key in keys:
            raise ValueError('Handling profile collision: '+name)
        keys.append(key)
        row=profiles[donor:donor+72]
        struct.pack_into('<I',row,8,key)
        n,used,child=struct.unpack_from('<IIQ',row,16)
        if (n,used,child&0xfffff)!=(8,8,7):
            raise ValueError('Unsupported donor handling children')
        struct.pack_into('<Q',row,24,7|(len(refs)<<20))
        for ref in struct.unpack_from('<8Q',refs,child>>20):
            index,off=ref&0xfffff,ref>>20
            stride=STRIDES[index]
            block=blocks[index]
            if off%stride or len(block)%stride or off+stride>len(block):
                raise ValueError('Invalid handling component extent')
            refs.extend(struct.pack('<Q',index|(len(block)<<20)))
            start=len(block)
            block.extend(block[off:off+stride])
            if index==96:
                axle,count,capacity=struct.unpack_from("<QHH",block,start+8)
                pool=blocks[105]
                src=axle>>20
                if ((axle&0xfffff,count,capacity)!=(105,2,2) or src%240 or
                        len(pool)%240 or src+480>len(pool)):
                    raise ValueError("Invalid suspension axle array")
                dest=len(pool)
                pool.extend(pool[src:src+480])
                struct.pack_into("<Q",block,start+8,105|(dest<<20))
                for field,value in values.items():
                    if field not in FIELDS:          # one axle, or a tyre
                        continue
                    target,offset,default,_,_=FIELDS[field]
                    if target==105:
                        for axle_start in (dest,dest+240):
                            if pool[axle_start+offset:axle_start+offset+4]!=struct.pack("<f",default):
                                raise ValueError("Unexpected axle default for "+field)
                            struct.pack_into("<f",pool,axle_start+offset,value)
                for field,value in values.items():          # after the ones for both axles: the closer word counts
                    if own:=per_axle(field):
                        end,offset,default,_,_=own
                        at=dest+240*end+offset
                        if stock_pool[src+240*end+offset:src+240*end+offset+4]!=struct.pack("<f",default):
                            raise ValueError("Unexpected axle default for "+field)
                        struct.pack_into("<f",pool,at,value)
            if index==86 and any(per_axle(field,TYRES) for field in values):     # Astra XO Modkit: own tyres only for a car that changes them, so every other car stays byte for byte
                tyre,count,capacity=struct.unpack_from("<QHH",block,start+504)
                src=tyre>>20
                if ((tyre&0xfffff,count,capacity)!=(8,2,2) or src%TYRE or
                        len(blocks[8])%TYRE or src+2*TYRE>len(blocks[8])):
                    raise ValueError("Invalid tyre array")
                dest=len(blocks[8])
                blocks[8].extend(blocks[8][src:src+2*TYRE])
                struct.pack_into("<Q",block,start+504,8|(dest<<20))
                for field,value in values.items():
                    if own:=per_axle(field,TYRES):
                        end,offset,default,_,_=own
                        if stock_tyres[src+TYRE*end+offset:src+TYRE*end+offset+4]!=struct.pack("<f",default):
                            raise ValueError("Unexpected tyre default for "+field)
                        struct.pack_into("<f",blocks[8],dest+TYRE*end+offset,value)
            gears,curve=motor(values)
            if index==GEAR_LIST[0] and gears:           # Astra XO Modkit: gears of its own, one list behind all the others
                _,place,pool=GEAR_LIST
                if struct.unpack_from("<Q",block,start+place)[0]&0xfffff!=pool or len(blocks[pool])%4:
                    raise ValueError("Invalid gear list")
                struct.pack_into("<QHH",block,start+place,pool|(len(blocks[pool])<<20),len(gears),len(gears))
                blocks[pool].extend(struct.pack(f"<{len(gears)}f",*gears))
            if index==CURVES[0] and curve:              # and its own force over the revs
                _,place,pool,size=CURVES
                points,wide=CURVE_POINTS
                old=struct.unpack_from("<Q",block,start+place)[0]
                src=old>>20
                if old&0xfffff!=pool or src%size or len(blocks[pool])%size or len(blocks[points])%wide or struct.unpack_from("<Q",blocks[pool],src+32)[0]&0xfffff!=points:
                    raise ValueError("Invalid engine curve")
                new=bytearray(blocks[pool][src:src+size])
                struct.pack_into("<I",new,8,hash32(name+" engine"))         # the game's curves carry a name of their own here; the same one always belongs to the same points
                struct.pack_into("<QHH",new,32,points|(len(blocks[points])<<20),len(curve),len(curve))
                struct.pack_into("<Q",block,start+place,pool|(len(blocks[pool])<<20))
                blocks[pool].extend(new)
                blocks[points].extend(b"".join(struct.pack("<5f",revs,force,0,0,0) for revs,force in curve))
            for field,value in values.items():
                if field not in FIELDS:
                    continue
                target,offset,default,_,_=FIELDS[field]
                if index==target:
                    if block[start+offset:start+offset+4]!=struct.pack("<f",default):
                        raise ValueError("Unexpected template coefficient for "+field)
                    struct.pack_into("<f",block,start+offset,value)
        if set(x&0xfffff for x in struct.unpack_from("<8Q",refs,len(refs)-64))!=set(STRIDES):
            raise ValueError("Incomplete handling child set")
        table.extend(struct.pack('<Q',79|(len(profiles)<<20)))
        profiles.extend(row)
    if len(keys)>65534:
        raise ValueError('Handling profile count exceeds native capacity')
    if len(keys)>count:
        struct.pack_into('<QHH',root,0,7|(len(refs)<<20),len(keys),len(keys))
        refs.extend(table)
    out=bytearray(stock[:0x790])
    for i,block in blocks.items():
        struct.pack_into('<I',out,12+(i-1)*16,len(block))
        out.extend(bytes(-len(out)%16))
        out.extend(block)
    struct.pack_into('>I',out,4,len(out))
    out.extend(stock[0x38e6a0:])
    result=framed(out)
    if split(result)!=blocks:
        raise ValueError('Handling catalog readback failed')
    return result
