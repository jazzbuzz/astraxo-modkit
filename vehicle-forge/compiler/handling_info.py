"""Private 1.0.2.1 handlinginfo dependency. No stock payload in exported projects."""
import hashlib
import struct
import zlib
from late_vehicle_package import hash32
from donor_profiles import PINS, require

# Astra XO Modkit: the resource says whose it is, by the number the game knows a car by. The game keeps every loaded one in a list under that
# number. When one goes, the FIRST with its number is taken out. All our cars said they were the Phoenix, so after a while a Phoenix of the
# traffic got the memory of one that was gone, and the game crashed. Found on 1 January 2027 in the log of the owner's drive; the list is at
# 2e0ecd0 (in) and 2e0ed80 (out) of the game 1.0.2.1, the crash at 1c3a4de. And no car of ours was ever found under its own name.
OWNER = 16312
OWNED = (0xb027d799, 32, 0x50000000 + OWNER - 8)        # the row of its table that leads there
NAMED = 1                                               # of a finished list of cars: each has its own name. A list without it is made anew once (reference_host.py)

def owner(model):
    import mmh3
    return mmh3.hash64(model.encode(), signed=False)[0]

def named(resource, model, profile="phoenix"):
    """A finished one made before 0.99.27 gets the name of its car. Everything else comes back as it is."""
    at = 16 + OWNER
    if resource[at:at+8] != struct.pack("<Q", owner(require(profile))):
        return resource
    return resource[:at] + struct.pack("<Q", owner(model)) + resource[at+8:]

def clone(archive, model, profile="phoenix"):
    offset,size={"phoenix":(190263312,2415),"deviant":(170303504,2406)}[require(profile)]
    with archive.open("rb") as stream:
        stream.seek(offset)
        data=bytearray(zlib.decompress(stream.read(size)))
    if hashlib.sha256(data).hexdigest()!=PINS[profile][4]:
        raise ValueError("Unsupported local donor handlinginfo resource")
    key=hash32(model)
    if not key or key in (hash32("phoenix"),hash32("deviant")):
        raise ValueError("Reserved handling ID")
    # Two 528-byte groups, 16 controls and sixteen 32-byte slots per group.
    # Single occupied slot. Preserve the linked 0x103 map and all value bytes.
    start=14976
    slot=start+528*((hash32(profile)>>7)&1)+16
    entry=data[slot:slot+32]
    if struct.unpack_from("<I",entry)[0]!=hash32(profile):
        raise ValueError("Unexpected donor handling ID")
    data[start:start+1056]=(bytes([128])*16+bytes(512))*2
    group=start+528*((key>>7)&1)
    data[group]=key&127
    struct.pack_into("<I",entry,0,key)
    data[group+16:group+48]=entry
    if struct.unpack_from("<IIQ",data,16240)!=OWNED or struct.unpack_from("<Q",data,OWNER)[0]!=owner(profile):
        raise ValueError("Unexpected donor handling owner")
    struct.pack_into("<Q",data,OWNER,owner(model))
    return struct.pack("<4s4BII",b"RSC8",3,31,0,0,len(data),3)+data



def inspect_private(resource, model, profile="phoenix"):
    """Prove an identity-only clone still has every donor link and secondary byte."""
    key=hash32(model)
    if not key or key in (hash32("phoenix"),hash32("deviant")):
        raise ValueError("Reserved handling ID")
    data=bytearray(resource[16:])
    if len(data)!=17840 or resource[:16]!=struct.pack("<4s4BII",b"RSC8",3,31,0,0,len(data),3):
        raise ValueError("Invalid handling resource envelope")
    kind,length,ref=struct.unpack_from("<IIQ",data,16224)
    if (kind,length,ref)!=(0x101,1056,0x50000000+14976):
        raise ValueError("Unexpected handling map descriptor")
    if struct.unpack_from("<Q",data,OWNER)[0] not in (owner(model),owner(require(profile))):     # the second: made before 0.99.27, named() sets it right on the way into the game
        raise ValueError("Handling resource of another vehicle")
    struct.pack_into("<Q",data,OWNER,owner(profile))
    start=ref-0x50000000
    group=start+528*((key>>7)&1)
    if data[group]!=key&127 or struct.unpack_from("<I",data,group+16)[0]!=key:
        raise ValueError("Incorrect handling map bucket, control or key")
    entry=data[group+16:group+48]
    data[group]=128
    data[group+16:group+48]=bytes(32)
    if data[start:start+1056]!=(bytes([128])*16+bytes(512))*2:
        raise ValueError("Unexpected additional handling entry")
    donor=hash32(require(profile))
    slot=start+528*((donor>>7)&1)
    data[slot]=donor&127
    struct.pack_into("<I",entry,0,donor)
    data[slot+16:slot+48]=entry
    if hashlib.sha256(data).hexdigest()!=PINS[profile][4]:
        raise ValueError("Handling clone differs from the verified linked donor data")
    return key


def binding(body, model_id):
    from late_vehicle_package import directory, address, model, u
    blocks=directory(body)
    at,_=model(body,blocks,model_id)
    _,deps=address(u("Q",body,at+72),blocks,12)
    return at+172,deps+8


def validate_presets(body,model_id):
    import mmh3
    from late_vehicle_package import directory,system,u
    tables=directory(body)
    ident=mmh3.hash64(model_id.encode(),signed=False)[0]
    def rows(kind,size):
        for schema,length,pointer in tables:
            if schema!=kind:continue
            if length%size:raise ValueError("Invalid preset pool")
            start=system(pointer)
            yield from range(start,start+length,size)
    groups=[u("I",body,i+8) for i in rows(0x78814510,208) if u("Q",body,i+24)==ident]
    if len(groups)!=1:raise ValueError("Missing or ambiguous private preset family")
    expected=hash32(model_id)
    for kind,size,parent,field in ((0x51019114,144,16,20),(0xfc1c7000,240,12,16)):
        found=[i for i in rows(kind,size) if u("I",body,i+parent)==groups[0]]
        if not found or any(u("I",body,i+field)!=expected for i in found):
            raise ValueError("Private handling preset mismatch: "+model_id)


def validate_binding(body, model_id, private):
    from late_vehicle_package import u
    field,resource=binding(body,model_id)
    if private:
        expected=(hash32(model_id),hash32(model_id+"_handlinginfo"))
    else:
        expected=(hash32("phoenix"),hash32("phoenix/handlinginfo"))
    if (u("I",body,field),u("I",body,resource))!=expected:
        raise ValueError("Handling definition and streaming dependency disagree for "+model_id)
    return field,resource
