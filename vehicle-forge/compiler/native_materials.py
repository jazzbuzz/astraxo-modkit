"""Build separate native shader records and owned textures for glTF materials."""
import hashlib
import struct
import zlib
from reference_fragment import append, VIRTUAL, PHYSICAL


def solid_png(rgba):
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    scan = (b"\0"+bytes(rgba)*4)*4
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",4,4,8,6,0,0,0))
            +chunk(b"IDAT",zlib.compress(scan))+chunk(b"IEND",b""))


def srgb(value):
    return round(255*(12.92*value if value<=.0031308 else 1.055*value**(1/2.4)-.055))


def parameter_hash(name):
    value=0
    for byte in name.lower().encode("ascii"):
        value=((value+byte)*1025)&0xffffffff
        value^=value>>6
    value=(value*9)&0xffffffff
    return ((value^(value>>11))*32769)&0xffffffff


STANDARD, GLASS, LIGHT, FAR = "412da645", "fa9cc069", "5a693bbe", "476ac73a"
LAMP = "389206d1"           # the glass over a lamp. The game lights it by the joint it hangs on, see lamp_glass()
PAINT = "4aa38282"          # the game's own car paint: colour below, clear coat above. How it shines is a finish of the game, see finishes.py
BOWL = "03b27476"           # what lies behind the glass of a lamp. The same as the paint, and it shines with the lamp whose joint it hangs on
TINT = "19df25d7"           # the one picture of the paint that colours it, read at a single spot
PICTURE, DRAWN = "346394ea", 0x5F88DAE9     # with 1 at this number the colour below the clear coat comes from this picture, by the first texture coordinates: liveries, wraps, carbon
BUMPS = "84c69350", "58b6e707"              # the bumps of its two layers. The ones of the Phoenix are drawn for its own body: on another one they scatter the light, so ours are flat.
                            # The other 20 pictures stay the game's own
DIFFUSE, BUMP = "c8e8c282", "1e77bf4c"
SECOND = "7d4f12e2"                         # the colour picture of the second layer (Astra XO Modkit)
GRAINED = {"matte", "satin", "plastic", "rubber", "leather", "carbon"}   # surfaces whose bumps come from the model (Astra XO Modkit)
OVERLAY = ("7485dafb", "cc155f4b")          # dirtdiffusetex and dirtnoisetex


def texture_name(f, obj):
    """The number of a native texture's name. The object points into its own name record at +16, the number is at +8.
    From Vehicle Forge b1e9ac99 (reference_data.texture_name_hash)."""
    link = f.ptr(obj+48)
    if (link < 16 or link+16 > len(f.v) or f.ptr(link) != link-11
            or struct.unpack_from("<Q", f.v, link-16)[0] != 6):
        raise ValueError("Invalid native texture name record")
    return struct.unpack_from("<I", f.v, link-8)[0]


def bound_textures(f, shader):
    """Every picture a native material is bound to: {param hash: (slot, texture object)}. Read from the fragment itself. The prepared index
    leaves some out, because it looks at the record behind the right one."""
    record = shader["record_off"]
    info = f.ptr(record+32)
    slots = f.ptr(record+16) if f.v[info+1] else 0
    result = {}
    for k in range(f.v[info+4]):
        key, desc = struct.unpack_from("<II", f.v, info+8+8*k)
        if desc & 3 == 0:
            index = desc >> 2
            if index >= f.v[info+1]:
                raise ValueError("Invalid texture slot")
            if struct.unpack_from("<Q", f.v, slots+8*index)[0]:
                obj = f.ptr(slots+8*index)
                if texture_name(f, obj):
                    result[f"{key:08x}"] = (index, obj)
    return result


def neutral_overlay(f, shaders):
    """The pictures for dirt and its noise that draw nothing: glass, lamps and paint of the same fragment use one and the same for both."""
    found = {}
    for shader in shaders:
        maps = bound_textures(f, shader)
        if all(k in maps for k in OVERLAY):
            names = {texture_name(f, maps[k][1]) for k in OVERLAY}
            if len(names) == 1:
                found[names.pop()] = {k: maps[k][1] for k in OVERLAY}
    return next(iter(found.values())) if len(found) == 1 else {}


def write_numbers(f, block, reflected, values):
    """Set named numbers of a cloned material. One that this material doesn't have is left out. A number whose name nobody knows goes by its hash."""
    buffers = sorted({c["buffer"] for c in reflected})
    for name, value in values.items():
        for c in reflected:
            if int(c["hash"],16) == (name if isinstance(name,int) else parameter_hash(name)) and c["count"] == len(value):
                struct.pack_into(f"<{len(value)}f", f.v, f.ptr(block+8*buffers.index(c["buffer"]))+c["offset"], *value)


def read_number(f, shader, name):
    """A named number of one of the donor's own materials."""
    wanted, buffers = int(name,16) if len(name)==8 else parameter_hash(name), sorted({c["buffer"] for c in shader["constants"]})
    for c in shader["constants"]:
        if int(c["hash"],16) == wanted:
            return struct.unpack_from("<f", f.v, f.ptr(f.ptr(shader["record_off"]+8)+8*buffers.index(c["buffer"]))+c["offset"])[0]
    return 0.


def game_light(strength):
    """How bright the game has to make a light that glows by itself, for its strength in a model file (1 to 16 in the garage). Measured on walls of lights in the real game on 28 December
    2026 (Astra XO Modkit): at night 8 is a dull grey, 30 to 300 is bright in its own colour, 500 has a halo, and from 1500 on red and blue turn white. By day this material never
    glows, whatever the number. The same number as in the file made every neon tube and every LED look switched off beside the game's own lamps."""
    return min(10.*max(float(strength),0.)**1.6,900.)


HUE = .62                   # see game_hue()


def game_hue(data):
    """The picture a light that glows by itself needs, so that one sees its own colours in the game (Astra XO Modkit). The game bends them: of red, green and blue the weaker ones get
    weaker still, so pink neon was red, violet was blue and orange nearly red, while the same colours on paint were right. Measured on 30 December 2026 with a chart of ten colours that
    glowed on the ground in GTA VI 1.0.2.1: each share of the strongest one, to the power of HUE, comes out as it should. White, red, green and blue stay as they are."""
    import numpy as np
    from io import BytesIO
    from PIL import Image
    with Image.open(BytesIO(data)) as source:
        alpha=source.convert("RGBA").getchannel("A") if "A" in source.getbands() or "transparency" in source.info else None
        a=np.asarray(source.convert("RGB"))
    if np.ptp(a,2).max(initial=0)<2:
        return data
    # Tables and bands of rows: the biggest picture took five seconds and a gigabyte, and a PC may have no more than eight.
    step=np.arange(256)/255
    linear=np.where(step<=.04045,step/12.92,((step+.055)/1.055)**2.4)
    share,top=(linear**HUE).astype("f4"),(linear**(1-HUE)).astype("f4")      # top*(x/top)**HUE is x**HUE*top**(1-HUE)
    fine=np.arange(65536)/65535
    back=np.round(np.where(fine<=.0031308,fine*12.92,1.055*fine**(1/2.4)-.055)*255).astype("u1")
    out=np.empty_like(a)
    for y in range(0,len(a),128):
        rows=a[y:y+128]
        out[y:y+128]=back[np.minimum(share[rows]*top[rows.max(2)][...,None]*65535+.5,65535).astype("u2")]
    image=Image.fromarray(out,"RGB")
    if alpha:
        image.putalpha(alpha)
    kept=BytesIO()
    image.save(kept,"PNG")
    return kept.getvalue()


def lamp_glass(f, shaders):
    """The clearest lamp glass of the donor that is lit from outside the cabin: f81f58f6 is 1 on those and 0 on the one inside. The one with the milky
    look is over the number plate, and the bumpy ones carry the pattern of the Phoenix's own lenses."""
    found = [s for s in shaders if s["name_hash"] == LAMP]
    return min(found, key=lambda s: (read_number(f,s,"f81f58f6") != 1, read_number(f,s,"fdb5d5a7") <= 1, read_number(f,s,"transmission_roughness"), read_number(f,s,"bumpiness")), default=None)


def lamp_bulb(f, shaders):
    """The glass of the donor's own bulbs: it does not bend the light. A lens shows what lies behind it as a picture, and what bends the light itself is not in that picture:
    a bulb of the same glass as the lens was not to be seen in the game, 29 December 2026."""
    found = [s for s in shaders if s["name_hash"] == LAMP and read_number(f,s,"f81f58f6") == 1 and read_number(f,s,"fdb5d5a7") <= 1]
    return min(found, key=lambda s: read_number(f,s,"bumpiness"), default=None)


def choose_shader(material):
    from automotive import classify
    return classify(material)["shader"]


def white_led_slots(doc, rows, lamps, overrides, front_emitters=None):
    """Only retune neutral emitters exclusively used by front lighting."""
    import re
    from vehicle_lighting import EXCLUDE, HINTS
    if front_emitters is not None:
        return {i for i, front in front_emitters.items() if front and rows[i]["role"] == "light"
                and rows[i]["name"] not in overrides and min(rows[i]["emission"]) > 0
                and len(set(rows[i]["emission"])) == 1}
    accepted, other = set(), set()
    for lamp in lamps.values():
        idx = lamp["material"]
        label = re.sub("[^a-z0-9]+", " ", lamp["label"].lower())
        front = re.search(r"head ?(?:light|lamp)|\bdrls?\b|day ?(?:time|light|running)|(?:low|high) ?beam", label)
        conflict = EXCLUDE.search(label) or re.search(
            r"\b(red|amber|orange|blue|purple|violet|pink|green|rgb|yellow|rear|tail)\b", label) or any(
            re.search(pattern, label) for role, pattern in HINTS
            if role not in ("low", "high", "daytime"))
        (accepted if front and not conflict else other).add(idx)
    # A shared material may also be used by a primitive excluded by detection.
    seen = {tuple(map(int, key.split(":")[:2])) for key in lamps}
    for i, node in enumerate(doc["nodes"]):
        if "mesh" in node:
            for j, prim in enumerate(doc["meshes"][node["mesh"]]["primitives"]):
                if (i,j) not in seen:
                    other.add(prim.get("material"))
    return {i for i in accepted - other if i >= 0 and rows[i]["role"] == "light"
            and rows[i]["name"] not in overrides and min(rows[i]["emission"]) > 0
            and len(set(rows[i]["emission"])) == 1}


def neutral_map(data):
    from PIL import Image, ImageChops
    from io import BytesIO
    with Image.open(BytesIO(data)) as image:
        r,g,b = image.convert("RGB").split()
        return all(ImageChops.difference(ch,g).getextrema()[1] <= 2 for ch in (r,b))


def normal_map(data):
    """The normal map of a model the way the game takes it: only red and green, which way a spot leans to the right and up. Astra XO Modkit."""
    from io import BytesIO
    from PIL import Image
    with Image.open(BytesIO(data)) as im:
        r,g,_ = im.convert("RGB").split()
    output=BytesIO()
    Image.merge("RGBA",(r,g,Image.new("L",r.size,0),Image.new("L",r.size,255))).save(output,"PNG")
    return output.getvalue()


def led_mask(data):
    """Use bright neutral texels as coverage, never a solid emissive housing."""
    from io import BytesIO
    from PIL import Image, ImageChops
    with Image.open(BytesIO(data)) as im:
        r,g,b,a = im.convert("RGBA").split()
    lo = ImageChops.darker(ImageChops.darker(r,g),b)
    hi = ImageChops.lighter(ImageChops.lighter(r,g),b)
    neutral = ImageChops.subtract(hi,lo).point(lambda x: max(0,255-12*x))
    coverage = lo.point(lambda x: min(255,max(0,(x-135)*4)))
    mask = ImageChops.multiply(ImageChops.multiply(coverage,neutral),a)
    output=BytesIO()
    Image.merge("RGB",(mask,mask,mask)).save(output,"PNG")
    return output.getvalue()


def front_variants(appearance, regions, overrides, white_leds):
    """Local material slots for front islands sharing rear or housing materials."""
    rows, materials = appearance["automotive"], appearance["materials"]
    selected, slots = {}, {}
    has_emitters = bool(white_leds) or any(
        rows[i]["role"] == "light" and min(rows[i]["emission"]) > 0
        and len(set(rows[i]["emission"])) == 1
        for i,_,_,*flags in regions.values() if len(flags)<2 or flags[1]!="reverse")
    sides = {}
    for i,side,*_ in regions.values():
        sides.setdefault(i,set()).add(side)
    for key,(idx,side,vertices,*flags) in regions.items():
        normalize = bool(flags and flags[0])
        role = flags[1] if len(flags)>1 else ""
        row, mat = rows[idx], materials[idx]
        if (idx in white_leds and role != "daytime") or row["name"] in overrides:
            continue
        rgb = row["emission"]
        atlas = (not has_emitters and row["role"] in ("chrome","metal","gloss","matte") and not any(rgb)
                 and "emissiveTexture" not in mat and "baseColorTexture" in mat.get("pbrMetallicRoughness",{})
                 and sides[idx] >= {"left","right"})
        if not atlas and not (row["role"]=="light" and min(rgb)>0 and len(set(rgb))==1):
            continue
        variant = (idx, normalize, role)
        if variant not in slots:
            slot = slots[variant] = len(rows)
            white_leds.add(slot)
            if atlas:
                # The UV mask selected the islands already. Sampling it a second
                # time as emission darkens the subpixel strips at native mips.
                # Preserve the diffuse atlas, emit only on the selected faces.
                ext=dict(mat.get("extensions",{}))
                ext["KHR_materials_emissive_strength"]={"emissiveStrength":10.}
                materials.append(dict(mat,emissiveFactor=[1.,1.,1.],extensions=ext))
            elif role == "daytime":
                # Reuse the existing automatic LED emission level for dedicated
                # neutral DRLs; explicit surface edits can still replace it.
                ext=dict(mat.get("extensions",{}))
                strength=ext.get("KHR_materials_emissive_strength",{}).get("emissiveStrength",1.)
                ext["KHR_materials_emissive_strength"]={"emissiveStrength":max(strength,10.)}
                materials.append(dict(mat,extensions=ext))
            else:
                materials.append(mat)
            rows.append(dict(row,role="light",shader="5a693bbe",ledIslands=atlas,neutralEmission=normalize,neutralRole=role,notes=list(row["notes"])))
        node,prim,_=map(int,key.split(":"))
        selected.setdefault((node,prim),{}).update(dict.fromkeys(vertices,slots[variant]))
    return selected


class MaterialCompiler:
    def __init__(self,fragment,drawable,work,tool):
        self.f,self.shaders,self.work,self.tool=fragment,drawable["shaders"],work,tool
        self.maps={s["record_off"]:bound_textures(fragment,s) for s in self.shaders}
        self.overlay=neutral_overlay(fragment,self.shaders)
        self.textures={}
        self.waiting=[]             # textures whose converter still runs, in the order they were asked for: see finish()
        self.work.mkdir(exist_ok=True,parents=True)

    def texture(self, data, linear, two_channels=False):
        # data is an encoded source image or a constant fallback.
        name="gltf_"+hashlib.sha256(bytes([linear,two_channels])+data).hexdigest()[:20]
        if name in self.textures:
            return self.textures[name][1]
        directory=self.work/name
        job=None
        if not directory.exists():
            image=self.work/(name+".image")
            # The native encoder selects the decoder by file extension.
            image=image.with_suffix(".png" if data.startswith(b"\x89PNG") else ".jpg")
            image.write_bytes(data)
            import build_events
            if build_events.on_stage: print("Texture conversion  /  "+str(name),flush=True)
            job=build_events.start_tool([self.tool,image,name,directory]+(["--linear-rg"] if two_channels else ["--linear"] if linear else []),check=True)
        # The converters run side by side. Their room in the file is kept now, so that everything lies where it lay when they ran one after the other,
        # and finish() fills it in the same order: the object (112 bytes), its name record (32), and the pixels at the end of the physical part.
        obj=append(self.f.v,bytes(112))
        record=append(self.f.v,bytes(32))
        self.textures[name]=(None,obj)
        self.waiting.append((name,directory,job,obj,record))
        return obj

    def finish(self,place=True):
        """Waits for the converters in the order they were started and puts their textures in. The first one that failed stops the build with its own
        error, as before; the ones that did not start yet are called off and the ones that run are waited for, so that none of them is left behind.
        After another error (place=False) they are only called off."""
        waiting,self.waiting=self.waiting,[]
        try:
            for name,directory,job,obj,record in waiting if place else ():
                if job:job.result()
                self.place(name,directory,obj,record)
        finally:
            for *_,job,_,_ in waiting:
                if job and job.cancel() is False:job.exception()

    def place(self,name,directory,obj,record):
        import mmh3
        v=(directory/"virtual.bin").read_bytes()
        p=(directory/"physical.bin").read_bytes()
        def ptr(at):return struct.unpack_from("<Q",v,at)[0]-VIRTUAL
        source=ptr(ptr(48))
        hash32=struct.unpack_from("<I",v,ptr(32))[0]
        if struct.unpack_from("<HH",v,56)!=(1,1) or ptr(source+40)!=source+80:
            raise ValueError("unrecognized texture object")
        f=self.f
        f.v[obj:obj+112]=v[source:source+112]
        pixel=append(f.p,p,65536)
        struct.pack_into("<Q",f.v,obj+24,PHYSICAL+pixel)
        f.link(obj+40,obj+80)
        f.v[record:record+32]=struct.pack("<QQQQ",6,hash32,0,mmh3.hash64(name.encode(),signed=False)[0])
        f.link(record+16,record+5)
        f.link(obj+48,record+16)
        self.textures[name]=(hash32,obj)

    def compile(self,appearance,root,white_leds=()):
        try:
            return self.shade(appearance,root,white_leds)
        except BaseException:
            self.finish(False)
            raise

    def shade(self,appearance,root,white_leds):
        f=self.f; old_table=f.ptr(f.group+16)
        count=struct.unpack_from("<H",f.v,f.group+24)[0]
        table=bytearray(f.v[old_table:old_table+8*count])
        from automotive import plan
        rows=appearance.get("automotive") or plan(appearance)
        for index,(material,row) in enumerate(zip(appearance["materials"],rows,strict=True)):
            family=row["shader"]
            by_family = {s["name_hash"]:s for s in reversed(self.shaders)}
            # A picture on a window is a cut-out sticker. Far away there is no material that leaves its empty parts out, there it stays glass, which draws nothing.
            donor=(row["role"]=="bulb" and lamp_bulb(f,self.shaders) or lamp_glass(f,self.shaders) if family==LAMP else None) or by_family.get(family) or by_family[GLASS if row["role"] in ("film","lamp","bulb") and GLASS in by_family else FAR]
            maps=self.maps[donor["record_off"]]
            family=donor["name_hash"]
            if family!=row["shader"]:
                warning="LOD template substitutes "+family+" for "+row["shader"]
                if warning not in row["notes"]:
                    row["notes"].append(warning)
            shader=f.clone(donor["record_off"],64)
            # Slots include unreflected/null entries. Preserve the native descriptor span.
            info=f.ptr(shader+32)
            slot_count=f.v[info+1]
            # The native block owns the constant-buffer table, constant bytes and
            # texture slots contiguously (OpenRage material::lay). Keep relative
            # placement as well as the shader's measured serialized-length field.
            old_block=f.ptr(shader+8)
            old_slots=f.ptr(shader+16)
            if old_slots < old_block:
                raise ValueError("unexpected shader block ordering")
            block=f.clone(old_block,old_slots-old_block+8*slot_count)
            f.link(shader+8,block)
            slots=block+old_slots-old_block
            f.link(shader+16,slots)
            buffers=f.v[info]
            for i in range(buffers):
                orig=f.ptr(old_block+8*i)
                if not old_block <= orig < old_slots:
                    raise ValueError("constant buffer outside material block")
                f.link(block+8*i,block+orig-old_block)
            f.link(shader+32,f.clone(info,8+8*f.v[info+4]))
            strength=material.get("extensions",{}).get("KHR_materials_emissive_strength",{}).get("emissiveStrength",1)
            if family=="5a693bbe":
                reflected=donor["constants"]
                buffer_ids=sorted({c["buffer"] for c in reflected})
                for c in reflected:
                    if int(c["hash"],16)==parameter_hash("emissivemultiplier") and c["count"]==1:
                        dst=f.ptr(block+8*buffer_ids.index(c["buffer"]))+c["offset"]
                        struct.pack_into("<f",f.v,dst,game_light(strength))
            # The first native material of a family can be dashboard trim, with a bump picture, dirt and a shine of its own (hi: bump f114e561, mid: dirt 9fa02642
            # and fresnel .75). Copied onto the whole car they scatter the light and wash out every colour. zexrox found it for Vehicle Forge.
            # Astra XO Modkit: grain of leather, weave and tread of a model, and the ribs of lamp glass and reflectors, see normal_map()
            bump=material.get("normalTexture") if family in (STANDARD,LAMP,BOWL) else None
            write_numbers(f,block,donor["constants"],{"fresnel":(0.,),"bumpiness":(float(bump.get("scale",1)) if bump else 0.,)} if family in (STANDARD,GLASS,LIGHT)
                          else {"bumpiness":(1.5*float(bump.get("scale",1)) if bump else 0.,)} if family==LAMP else {})         # the game's own ribbed glass has 1.4 to 2
            pbr=material.get("pbrMetallicRoughness",{})
            rgba=pbr.get("baseColorFactor",[1,1,1,1])
            def image(ref,factors,linear_rg=False):
                if set(ref.get("extensions", {})) - {"KHR_texture_transform"}:
                    raise ValueError("Unsupported texture coordinate extension")
                tex=appearance["textures"][ref["index"]]
                data=(root/appearance["images"][tex["source"]]["path"]).read_bytes()
                if not linear_rg and all(x==1 for x in factors):
                    return data
                from material_pixels import bake
                return bake(data,factors,linear_rg=linear_rg)

            def colour(ref,factors):
                return image(ref,factors) if ref else solid_png(
                    [*(srgb(x) for x in factors[:3]),round(255*factors[3])])

            diffuse=colour(pbr.get("baseColorTexture"),rgba)
            if family=="476ac73a" and index in white_leds and not row.get("ledIslands"):
                # The distant template only samples diffuse. Keep the lamp's
                # luminance detail and alpha, without a second shader correction.
                mask=material.get("emissiveTexture")
                if not mask or neutral_map(image(mask,[1]*4)) or (row.get("neutralEmission") and mask==pbr.get("baseColorTexture")):
                    from PIL import Image
                    from io import BytesIO
                    with Image.open(BytesIO(diffuse)) as source:
                        gray=source.convert("L")
                        output=BytesIO()
                        Image.merge("RGBA",(gray,gray,gray,source.convert("RGBA").getchannel("A"))).save(output,"PNG")
                        diffuse=output.getvalue()
            bindings={"c8e8c282":self.texture(diffuse,False)}
            if family!="476ac73a":
                mr=[row["metallic"],row["roughness"]]
                ref=pbr.get("metallicRoughnessTexture")
                data=image(ref,mr,True) if ref else solid_png([*(round(255*x) for x in mr),0,255])
                bindings["c6f46e79"]=self.texture(data,True,two_channels=True)
            if family=="5a693bbe":
                if row.get("ledAtlas") or "_lightMask" in material:
                    from light_assignments import custom_image
                    from material_pixels import bake
                    mask=custom_image(material["_lightMask"]) if "_lightMask" in material else led_mask(diffuse)
                    data=bake(mask,[*material["emissiveFactor"],1])
                else:
                    data=colour(material.get("emissiveTexture"),[*material["emissiveFactor"],1])
                if row.get("neutralEmission"):
                    from material_pixels import grayscale_emission
                    from PIL import Image
                    from io import BytesIO
                    output = BytesIO()
                    with Image.open(BytesIO(data)) as source:
                        grayscale_emission(source).save(output,"PNG")
                    data = output.getvalue()
                # Vehicle Forge makes white LEDs greener here (.537, 1, .492), because they turned violet in its night capture of 1.0.2.1. That came from the dirt pictures of the
                # donor. Without them white is white, and this made it green: seen on a wall of lights in the game on 28 December 2026 (Astra XO Modkit)
                bindings["8e0d63ee"]=self.texture(game_hue(data),False)
            if family=="476ac73a":
                bindings={k:bindings["c8e8c282"] for k in ("c8e8c282","346394ea","7d4f12e2") if k in maps}
            if BUMP in maps and family in (STANDARD,GLASS,LIGHT,LAMP):
                bindings[BUMP]=self.texture(normal_map(image(bump,[1]*4)) if bump else solid_png([128,128,0,255]),True,two_channels=True)          # flat without one
            if family in (PAINT,BOWL):
                drawn=PICTURE in maps and "baseColorTexture" in pbr        # a livery below the coat, or what a model has painted into its lamp
                bindings={PICTURE if drawn else TINT:bindings["c8e8c282"]} if row.get("tint",True) else {}
                if drawn and bindings:
                    write_numbers(f,block,donor["constants"],{DRAWN:(1.,)})
                    if SECOND in maps:bindings[SECOND]=bindings[PICTURE]         # the Phoenix has the same picture in both colour slots (Astra XO Modkit)
                # Astra XO Modkit: grain of leather, weave and tread keep their bumps on the game's paint. Paint, mirrors and metal stay flat: there they scattered the light.
                grain=bump if family==BOWL or (row.get("finish") or "").partition("/")[2] in GRAINED else None
                if row.get("tint",True) and (family==PAINT or bump):   # a bowl without ribs of its own keeps those of the game: they spread the light over the whole lamp
                    lean=self.texture(normal_map(image(grain,[1]*4)) if grain else solid_png([128,128,0,255]),True,two_channels=True)
                    bindings.update({k:lean for k in BUMPS if k in maps})
            bindings.update({k:v for k,v in self.overlay.items() if k in maps})
            for key,texture in bindings.items():
                slot=maps[key][0]
                if not 0<=slot<slot_count:raise ValueError("texture binding outside reflected table")
                f.link(slots+8*slot,texture)
            table.extend(struct.pack("<Q",VIRTUAL+shader))
        self.finish()
        f.link(f.group+16,append(f.v,table))
        struct.pack_into("<HH",f.v,f.group+24,len(table)//8,len(table)//8)
        dictionary=f.ptr(f.group+8) if struct.unpack_from("<Q",f.v,f.group+8)[0] else append(f.v,bytes(64))
        if struct.unpack_from("<H",f.v,dictionary+56)[0]:raise ValueError("reference already owns textures")
        ordered=sorted(self.textures.values())
        if len(set(h for h,_ in ordered))!=len(ordered):raise ValueError("texture dictionary hash collision")
        struct.pack_into("<I",f.v,dictionary+24,1)
        for off,fmt,values in ((32,"I",[h for h,_ in ordered]),(48,"Q",[VIRTUAL+x for _,x in ordered])):
            f.link(dictionary+off,append(f.v,struct.pack("<"+fmt*len(values),*values)))
            struct.pack_into("<HH",f.v,dictionary+off+8,len(values),len(values))
        f.link(f.group+8,dictionary)
        return count
