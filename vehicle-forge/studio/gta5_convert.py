"""Convert a CodeWalker fragment in bind pose into an ordinary editable GLB."""
from collections import defaultdict
from pathlib import Path
import hashlib
import io
import os
import json
import re
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib

import numpy as np
from PIL import Image
from gta5_archive import FLAGS, discover, LIMIT


def models(files):
    """Every car of a mod: (path, edition). Tuning parts are none: the ones a carcols.meta names, what lies in a vehiclemods archive, and beside a vehicles.meta everything it doesn't name. An owner of a
    LaFerrari mod was asked to choose between fifteen exhausts, roofs and stickers (Astra XO Modkit, 31 December 2026)."""
    liveries = livery_models(files) | kit_models(files)
    stem = lambda key: Path(key).stem.removesuffix("_hi")
    known = {}
    for key in files:
        if key.endswith(".yft") and package(key) not in known:
            named = {item.findtext("modelName","").strip().lower() for root in metas(files,"vehicles.meta",package(key)) for item in root.iter("Item")} - {""}
            there = {stem(k) for k in files if k.endswith(".yft") and package(k)==package(key)}
            known[package(key)] = named & there
    for key, blob in sorted(files.items()):
        if stem(key) in liveries or key.endswith(".yft") and (known[package(key)] and stem(key) not in known[package(key)]
                                                              or "/vehiclemods/" in "/"+key and not any(stem(key) in v for v in known.values())):
            continue
        if key.endswith(".yft") and not (key.endswith("_hi.yft") and key[:-7]+".yft" in files):
            version, = struct.unpack_from("<I", blob, 4)
            if blob[:4] != b"RSC7" or version not in (162, 171):
                continue
            yield key, ("Enhanced" if version == 171 else "Legacy")


def xml(data):
    if b"<!DOCTYPE" in data.upper():
        raise ValueError("Unexpected XML document type")
    return ET.fromstring(data.translate(None, bytes(i for i in range(32) if i not in (9,10,13))))


def shared_files():
    for value in os.getenv("VEHICLE_FORGE_GTAV_TEXTURES","").split(os.pathsep):
        if not value.strip():
            continue
        path = Path(value.strip()).expanduser()
        if not path.exists():
            raise ValueError("Check VEHICLE_FORGE_GTAV_TEXTURES. Missing path: "+str(path))
        yield discover(path)


def package(key):
    """Where the mod of a file begins: its dlc.rpf, or the folder above a FiveM stream folder."""
    prefix = key.rsplit("dlc.rpf/",1)[0]+"dlc.rpf/" if "dlc.rpf/" in key else ""
    if not prefix and "/stream/" in key:
        prefix = key.rsplit("/stream/",1)[0]+"/"
    return prefix


def metas(files, filename, prefix=""):
    for path, data in sorted(files.items()):
        if path.startswith(prefix) and Path(path).name == filename:
            try:
                yield xml(data)
            except (ValueError, ET.ParseError):
                continue


def livery_models(files):
    """Models a carcols.meta names as liveries. They only carry a picture for a car, they are no cars. From Astra XO Modkit."""
    return {item.findtext("modelName","").strip().lower() for root in metas(files,"carcols.meta") for item in root.iter("Item")
            if item.findtext("type","").strip()=="VMT_LIVERY_MOD"} - {""}


def kit_models(files):
    """Models a carcols.meta names as tuning parts, and the ones those bring along. They are pieces of a car, no cars. Unless a vehicles.meta
    names one as a car of its own. From Astra XO Modkit."""
    named = {item.findtext("modelName","").strip().lower() for root in metas(files,"vehicles.meta") for item in root.iter("Item")}
    parts = set()
    for root in metas(files,"carcols.meta"):
        for mod in root.iter("Item"):
            if mod.find("type") is not None and mod.findtext("modelName"):
                parts.add(mod.findtext("modelName","").strip().lower())
                parts |= {x.text.strip().lower() for x in mod.findall("linkedModels/item")+mod.findall("linkedModels/Item") if x.text}
    return parts - named - {""}


def joaat(text):
    """The game's hash of a word, as .gxt2 files key their texts."""
    h = 0
    for c in text.lower().encode("utf-8"):
        h = (h+c) & 0xFFFFFFFF
        h = (h+(h<<10)) & 0xFFFFFFFF
        h ^= h>>6
    h = (h+(h<<3)) & 0xFFFFFFFF
    h ^= h>>11
    return (h+(h<<15)) & 0xFFFFFFFF


def gxt2(data):
    """{hash: text} of a .gxt2 file: '2TXG', a count, (hash, offset) pairs, then the texts, each ending with a zero."""
    out = {}
    try:
        if data[:4] not in (b"2TXG", b"GXT2"):
            return out
        count, = struct.unpack_from("<I",data,4)
        for i in range(min(count,100_000)):
            h, at = struct.unpack_from("<II",data,8+8*i)
            if 0 < at < len(data):
                out.setdefault(h,data[at:data.index(b"\0",at)].decode("utf-8","replace").strip())
    except (struct.error, ValueError):
        pass
    return out


def words_of(files, prefix):
    """What the mod calls its labels: AddTextEntry in a .lua, else a .gxt2. Returns a function of the label. From Astra XO Modkit."""
    words, hashed = {}, {}
    for path, data in sorted(files.items()):
        if not path.startswith(prefix):
            continue
        if path.endswith(".lua"):
            for label, text in re.findall(r"""AddTextEntry\(\s*['"]([^'"]+)['"]\s*,\s*['"]([^'"\n]*)['"]""",data.decode("utf-8","replace")):
                words.setdefault(label.lower(),text.strip())
        elif path.endswith(".gxt2"):
            for h, text in gxt2(data).items():
                hashed.setdefault(h,text)
    return lambda label: words.get(label.strip().lower()) or hashed.get(joaat(label.strip())) or "" if label and label.strip() else ""


def kit_mods(files, key):
    """The visibleMods of the kits the car's carvariations.meta gives it, in the order of carcols.meta. From Astra XO Modkit."""
    prefix, stem = package(key), Path(key).stem.removesuffix("_hi")
    kits = {k.text.strip().lower() for root in metas(files,"carvariations.meta",prefix) for item in root.iter("Item")
            if item.findtext("modelName","").strip().lower()==stem for k in item.findall("kits/Item") if k.text}
    for root in metas(files,"carcols.meta",prefix):
        for kit in root.iter("Item"):
            name = kit.findtext("kitName","").strip().lower()
            if not name or not (name in kits if kits else stem in name):
                continue
            yield from kit.findall("visibleMods/Item")


def model_file(files, prefix, model):
    if not re.fullmatch("[a-z0-9_-]+",model):
        return None
    data = next((v for k,v in sorted(files.items()) if k.startswith(prefix) and Path(k).name==model+".yft"),None)
    return data if data and data[:4]==b"RSC7" and struct.unpack_from("<I",data,4)[0] in (162,171) else None


def livery_mods(files, key):
    """The liveries a car brings as files of their own: VMT_LIVERY_MOD in the kits its carvariations.meta gives it, in the order of carcols.meta,
    with the names a .lua of the mod gives their labels. [(name or "", yft)]. From Astra XO Modkit."""
    prefix = package(key)
    words = words_of(files,prefix)
    out, seen = [], set()
    for mod in kit_mods(files,key):
        model = mod.findtext("modelName","").strip().lower()
        if mod.findtext("type","").strip()!="VMT_LIVERY_MOD" or model in seen:
            continue
        data = model_file(files,prefix,model)
        if data:
            seen.add(model)
            out.append((words(mod.findtext("modShopLabel","")),data))
    return out


def siren_settings(files, key):
    """The lights of a police car, ambulance or fire engine as its carcols.meta describes them: the sirenSettings its carvariations.meta names.
    {"bpm": beats a minute, "lights": [{"colour": "#rrggbb", "sequence": 32 beats of on and off}]} in the order of the joints siren1, siren2 ..., or None. From Astra XO Modkit."""
    prefix, stem = package(key), Path(key).stem.removesuffix("_hi")
    wanted = None
    for root in metas(files,"carvariations.meta",prefix):
        for item in root.iter("Item"):
            if item.findtext("modelName","").strip().lower()==stem and item.find("sirenSettings") is not None:
                try:
                    wanted = int(item.find("sirenSettings").get("value","0"),0)
                except ValueError:
                    wanted = None
    if not wanted:
        return None
    for root in metas(files,"carcols.meta",prefix):
        for sirens in root.iter("Sirens"):
            for s in sirens.findall("Item"):
                id_ = s.find("id")
                try:
                    if id_ is None or int(id_.get("value","-1"),0)!=wanted:
                        continue
                    bpm = int(float((s.find("sequencerBpm") if s.find("sequencerBpm") is not None else ET.Element("x",value="600")).get("value","600")))
                    out = []
                    for light in s.findall("sirens/Item")[:20]:
                        colour = int(light.find("color").get("value","0xFFFFFFFF"),0) if light.find("color") is not None else 0xFFFFFFFF
                        seq = light.find("flashiness/sequencer")
                        out.append({"colour":"#%06x" % (colour & 0xFFFFFF),"sequence":int(seq.get("value","0"),0) & 0xFFFFFFFF if seq is not None else 0})
                except (ValueError, TypeError):
                    continue
                return {"bpm":max(30,min(2400,bpm)),"lights":out} if out else None
    return None


# What GTA 5 calls each kind of tuning part, in the words of a mod shop. From Astra XO Modkit.
KINDS = {"VMT_SPOILER":"Spoiler","VMT_BUMPER_F":"Front bumper","VMT_BUMPER_R":"Rear bumper","VMT_SKIRT":"Side skirts","VMT_EXHAUST":"Exhaust",
         "VMT_CHASSIS":"Roll cage","VMT_GRILL":"Grille","VMT_BONNET":"Hood","VMT_WING_L":"Left fender","VMT_WING_R":"Right fender","VMT_ROOF":"Roof",
         "VMT_PLTHOLDER":"Plate holder","VMT_PLTVANITY":"Vanity plate","VMT_INTERIOR1":"Trim","VMT_INTERIOR2":"Dashboard","VMT_INTERIOR3":"Dials",
         "VMT_INTERIOR4":"Door speakers","VMT_INTERIOR5":"Seats","VMT_SEATS":"Seats","VMT_STEERING":"Steering wheel","VMT_KNOB":"Shift lever",
         "VMT_PLAQUE":"Plaque","VMT_ICE":"Speakers","VMT_TRUNK":"Trunk","VMT_HYDRO":"Hydraulics","VMT_ENGINEBAY1":"Engine block",
         "VMT_ENGINEBAY2":"Air filter","VMT_ENGINEBAY3":"Struts","VMT_CHASSIS2":"Arch covers","VMT_CHASSIS3":"Aerials","VMT_CHASSIS4":"Trim",
         "VMT_CHASSIS5":"Tank","VMT_DOOR_L":"Doors","VMT_DOOR_R":"Right doors","VMT_LIGHTBAR":"Light bar","VMT_WHEELS":"Wheels",
         "VMT_WHEELS_REAR_OR_HYDRAULICS":"Rear wheels","VMT_ENGINE":"Engine","VMT_BRAKES":"Brakes","VMT_GEARBOX":"Transmission","VMT_HORN":"Horn",
         "VMT_SUSPENSION":"Suspension","VMT_ARMOUR":"Armour"}


def kind_name(kind):
    return KINDS.get(kind) or kind.removeprefix("VMT_").replace("_"," ").capitalize() or "Part"


def tuning_mods(files, key):
    """Every tuning part a car brings as a file of its own, liveries aside. From Astra XO Modkit.
    Returns (parts, missing): parts = [{"id", "type", "kind", "name", "linked", "off", "bone", "files": {model: yft}}] in the order of carcols.meta,
    missing = [{"id", "name", "why"}] for the ones whose file is not in the mod."""
    prefix = package(key)
    words = words_of(files,prefix)
    out, missing, seen, count = [], [], set(), defaultdict(int)
    for mod in kit_mods(files,key):
        model, kind = mod.findtext("modelName","").strip().lower(), mod.findtext("type","").strip()
        if not model or kind in ("","VMT_LIVERY_MOD") or model in seen:
            continue
        seen.add(model)
        count[kind] += 1
        label = words(mod.findtext("modShopLabel","")) or f"{kind_name(kind)} {count[kind]}"
        linked = [x.text.strip().lower() for x in mod.findall("linkedModels/item")+mod.findall("linkedModels/Item") if x.text and x.text.strip()]
        off = [x.text.strip().lower() for x in mod.findall("turnOffBones/item")+mod.findall("turnOffBones/Item") if x.text and x.text.strip()]
        found = {m: model_file(files,prefix,m) for m in [model,*linked]}
        if not found[model]:
            missing.append({"id":model,"name":label[:60],"why":"its file is not in the mod"})
            continue
        for m in linked:
            if not found[m]:
                missing.append({"id":m,"name":label[:60],"why":"a piece it brings along is not in the mod"})
        out.append({"id":model,"type":kind,"kind":kind_name(kind),"name":label[:60],"linked":[m for m in linked if found[m]],"off":off,
                    "bone":mod.findtext("bone","").strip().lower() or "chassis","files":{m:v for m,v in found.items() if v}})
    return out, missing


def resources(files, key):
    stem = key[:-4].removesuffix("_hi")
    name = Path(stem).name
    if not re.fullmatch("[a-z0-9_-]+", name):
        raise ValueError("Unsupported vehicle identifier")
    prefix = package(key)
    def find(filename):
        if not filename or Path(filename).name != filename:
            raise ValueError("Invalid resource name")
        local = str(Path(key).with_name(filename).as_posix())
        if local in files:
            return files[local]
        match = [v for k,v in files.items() if k.startswith(prefix) and Path(k).name==filename]
        if len(match)>1:
            raise ValueError("Multiple candidates for "+filename+". Select a single DLC.")
        return match[0] if match else None
    meta = find("vehicles.meta")
    row = next((x for x in xml(meta).findall(".//InitDatas/Item")
                if x.findtext("modelName","").lower()==name),None) if meta else None
    txd = row.findtext("txdName",name).lower() if row is not None else name
    parts = {"model.yft":files.get(stem+"_hi.yft",files[key])}
    dictionaries = [txd,name]
    if meta:
        parents = {item.findtext("child","").lower():item.findtext("parent","").lower()
                   for item in xml(meta).findall(".//txdRelationships/Item")}
        current = txd
        while current in parents and parents[current] not in dictionaries:
            current = parents[current]
            dictionaries.append(current)
        dictionaries.append(xml(meta).findtext("residentTxd","").lower())
    dictionaries.append("vehshare")
    for texture in dict.fromkeys(filter(None,dictionaries)):
        data = find(texture+".ytd")
        if data:
            parts[str(len(parts))+".ytd"] = data
    version = 5 if parts["model.yft"][4:8]==struct.pack("<I",171) else 13
    # Prefer the selected DLC, then same-edition dictionaries in this package.
    # Do not silently choose between different copies of the same dictionary.
    for source in [files, *shared_files()]:
        candidates = {}
        for path, data in source.items():
            if not path.endswith(".ytd") or data[:4]!=b"RSC7" or data[4:8]!=struct.pack("<I",version):
                continue
            if source is files and not path.startswith(prefix) and Path(path).stem not in dictionaries:
                continue
            if any(data is other or data == other for other in parts.values()):
                continue
            candidates.setdefault(Path(path).name,[]).append(data)
        for filename, matches in sorted(candidates.items()):
            if len(matches)>1 and not all(x==matches[0] for x in matches):
                raise ValueError("Ambiguous shared dictionary "+filename+". Select a narrower resource directory.")
            if sum(map(len,parts.values()))+len(matches[0]) > 2*LIMIT:
                raise ValueError("Select a smaller GTA V texture library (1 GiB maximum).")
            parts[str(len(parts))+".ytd"]=matches[0]
    handling = find("handling.meta")
    values = {}
    if handling and row is not None:
        identifier = row.findtext("handlingId","").lower()
        for item in xml(handling).findall("./HandlingData/Item"):
            if identifier and item.findtext("handlingName","").lower()==identifier:
                for field in ("fMass","fInitialDriveForce","fBrakeForce","fSteeringLock","fSuspensionRaise",
                              "fInitialDriveMaxFlatVel","nInitialDriveGears","fDriveBiasFront","fDriveInertia","fClutchChangeRateScaleUpShift","fTractionCurveMax","fInitialDragCoeff"):          # Astra XO Modkit: the second row for its engine (garage/motor.py)
                    value = item.find(field)
                    if value is not None:
                        parsed = float(value.get("value"))
                        if np.isfinite(parsed):
                            values[field] = parsed
                guns = [x.text.strip() for x in item.findall(".//uWeaponHash/Item") if x.text and x.text.strip()]          # Astra XO Modkit: what its own guns fire (garage/own_guns.py)
                if guns:
                    values["weapons"] = guns[:8]
                break
    return name, parts, row, values


def share_wheels(names, groups):
    """GTA 5 draws one wheel in all four places when a car brings no others. groups: {joint: its shapes}.
    A wheel without a shape takes the one across, then those of the front. The last step is from Astra XO Modkit.
    Returns {joint: whose shape it is} for the ones from the other side: GTA 5 turns them half around, or a rim would show its back."""
    own,turned = set(groups),{}
    for i,label in enumerate(names):
        if i in own or not re.fullmatch("wheel_[lr][fr]",label):
            continue
        across = "l" if label[-2]=="r" else "r"
        for other in (label[:-2]+across+label[-1],label[:-1]+"f",label[:-2]+across+"f"):
            if other in names and names.index(other) in own:
                groups[i] = groups[names.index(other)]
                if other[-2]==across:
                    turned[i] = names.index(other)
                break
    return turned


def whole(data):
    """Is a resource there to its end? One that was cut off while it was downloaded stops in the middle of what is packed in it."""
    if data[:4]!=b"RSC7":
        return False
    unpack = zlib.decompressobj(-15)
    try:
        for at in range(16,len(data),1<<20):
            unpack.decompress(data[at:at+(1<<20)])
    except zlib.error:
        return False
    return unpack.eof


def turn(q):
    """The rotation of a joint, made whole. Old mods have some that are a little too long or too short, or no rotation at all, and the game takes them as they are: one such joint stopped a whole
    car with "invalid quaternion" (Astra XO Modkit, 31 December 2026)."""
    q = [x if np.isfinite(x) else 0. for x in map(float,q)]
    size = float(np.sqrt(sum(x*x for x in q)))
    return [x/size for x in q] if size > 1e-6 else [0.,0.,0.,1.]


def convert(files, key, destination):
    name, parts, row, handling = resources(files,key)
    mods = livery_mods(files,key)
    for i, (_, data) in enumerate(mods):
        parts[f"liv{i}.yft"] = data
    tuning, unread = tuning_mods(files,key)
    pieces = {}                     # every file of a tuning part once, also when two parts share it
    for entry in tuning:
        for model, data in entry["files"].items():
            pieces.setdefault(model,f"mod{len(pieces)}.yft")
            parts[pieces[model]] = data
    reader = Path(__file__).resolve().parents[1]/"tools/gta5/bin/Release/net8.0/Read.dll"
    if not reader.is_file():
        raise ValueError("Build the optional GTA V reader first. See docs/GTA-V.md.")
    with tempfile.TemporaryDirectory(dir=Path(destination).parent) as tmp:
        folder = Path(tmp)
        for filename, data in parts.items():
            (folder/filename).write_bytes(data)
        read_all = lambda: subprocess.run(["dotnet",str(reader),*parts],cwd=tmp,capture_output=True,timeout=240,creationflags=FLAGS)
        proc, damaged = read_all(), []
        if proc.returncode:             # one damaged picture file must not stop the car: it goes in without it (Astra XO Modkit)
            bad = [n for n, data in parts.items() if not whole(data)]
            if "model.yft" in bad:
                raise ValueError("Invalid compressed entry: "+key)
            if bad:
                damaged = sorted({Path(path).name for path, data in files.items() for n in bad if data is parts[n]})
                for n in bad:
                    del parts[n]
                proc = read_all()
        if proc.returncode:
            said = proc.stderr.decode(errors="replace").strip().splitlines()
            raise ValueError("GTA V reader failed: "+(said[0] if said else "no reason given")[:400])
        root = xml((folder/"model.yft.xml").read_bytes())
        carried = [(label, second_picture(xml((folder/f"liv{i}.yft.xml").read_bytes()))) for i, (label, _) in enumerate(mods) if f"liv{i}.yft" in parts]
        read = {}
        for model, file in pieces.items():
            try:
                read[model] = xml((folder/(file+".xml")).read_bytes())
            except (OSError, ValueError, ET.ParseError):
                pass
        kit = []
        for entry in tuning:
            got = [(m, read[m]) for m in entry["files"] if m in read]
            if not got or got[0][0]!=entry["id"]:
                unread.append({"id":entry["id"],"name":entry["name"],"why":"the reader could not open its file"})
                continue
            kit.append({**{k:v for k,v in entry.items() if k!="files"},"models":got})
        info = write_glb(root,folder,destination,name,row,mods=carried,tuning=kit,unread=unread)
        info["sourceHandling"] = handling
        if damaged:
            info["damaged"] = damaged
        sirens = siren_settings(files,key)
        if sirens:
            info["sirens"] = sirens
        return info


def second_picture(root):
    """The livery picture a livery file brings: the second diffuse picture of its paint."""
    for shader in root.findall("Drawable/ShaderGroup/Shaders/Item"):
        for p in shader.findall("Parameters/Item"):
            if p.get("type")=="Texture" and p.get("name","").lower()=="diffusesampler2" and p.findtext("Name"):
                return p.findtext("Name").lower()
    return ""


def liveries(folder, textures, destination, materials, seconds, mods=()):
    """Every livery the paint can wear, as a picture beside the model. A GTA 5 paint lays its second diffuse picture over the colour where
    that is not see-through, by the second set of coordinates. Which one: a livery file of the mod, or a sign of the dictionary by its number
    (car_sign_1, car_sign_2 ...), else the picture the paint names. Empty stand-ins don't count. From Astra XO Modkit."""
    if not materials:
        return None
    names = [(label or f"Livery {i+1}",key) for i,(label,key) in enumerate(mods)]
    for second in sorted(seconds):
        sign = re.fullmatch(r"(.+_sign_)\d+",second)
        if sign and not mods:
            signs = (re.fullmatch(re.escape(sign[1])+r"(\d+)",k) for k in textures)
            names += [(f"Livery {n}",m[0]) for n,m in sorted((int(m[1]),m) for m in signs if m)]
        else:
            names.insert(0,("Standard" if mods else "Livery",second))
    rows, seen = [], set()
    for label, key in names:
        if key in seen or key not in textures:
            continue
        seen.add(key)
        with Image.open(folder/textures[key]) as image:
            image = image.convert("RGBA")
        if not image.getchannel("A").getextrema()[1]:
            continue
        if max(image.size) > 4096:
            image.thumbnail((4096,4096),Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        image.save(buf,"PNG",compress_level=6)
        file = "skin-"+hashlib.sha256(buf.getvalue()).hexdigest()[:12]+".png"
        (Path(destination).parent/file).write_bytes(buf.getvalue())
        rows.append({"name":label[:60],"file":file})
    return {"materials":sorted(set(materials)),"list":rows} if rows else None


def number(item, tag):
    return int(item.find(tag).get("value"))


def xyz(item):
    return np.array([float(item.get(k)) for k in "xyz"])


def streams(geom):
    vb = geom.find("VertexBuffer")
    layout = {}
    width = 0
    for field in vb.find("Layout"):
        size = 2 if field.tag.startswith("TexCoord") else 3 if field.tag in ("Position","Normal") else 4
        layout[field.tag] = slice(width,width+size)
        width += size
    values = np.fromstring(vb.findtext("Data"),sep=" ",dtype="<f4").reshape(-1,width)
    faces = np.fromstring(geom.findtext("IndexBuffer/Data"),sep=" ",dtype="<i4").reshape(-1,3)
    if not np.isfinite(values).all() or faces.min()<0 or faces.max()>=len(values):
        raise ValueError("Invalid vertex or index data")
    return {k:values[:,v] for k,v in layout.items()},faces


def repair_normals(pos, indices, normals):
    """Repair only zero-length source normals using area-weighted incident faces."""
    result = normals.copy()
    missing = np.linalg.norm(result,axis=1)<1e-8
    if missing.any():
        faces = indices.reshape(-1,3)
        a,b,c = pos[faces].transpose(1,0,2)
        cross = np.cross(b-a,c-a)
        sums = np.zeros_like(result)
        for column in faces.T:
            np.add.at(sums,column,cross)
        result[missing] = sums[missing]
        # Coincident vertices or opposite faces can cancel out.
        for i in np.flatnonzero(np.linalg.norm(result,axis=1)<1e-8):
            local = cross[(faces==i).any(axis=1)]
            result[i] = local[np.argmax(np.linalg.norm(local,axis=1))]
    lengths = np.linalg.norm(result,axis=1,keepdims=True)
    if np.any(lengths<1e-12):
        raise ValueError("Cannot infer normals from degenerate triangles")
    return result/lengths


# GTA V vehicle_lightsemissive stores the light function in Colour0 alpha.
# Do not interpret that byte as opacity, a material index or a GTA VI joint.
def lamp_channels(attrs, faces):
    if "Colour0" not in attrs:
        return np.zeros(len(faces), dtype=int)
    ids = attrs["Colour0"][faces,3]
    return np.where((ids==ids[:,:1]).all(1),ids[:,0],0).astype(int)


def lamp_role(channel, front):
    from vehicle_lighting import gta5_lamp_role
    role = gta5_lamp_role(channel,front)
    return {"low":"headlight","tail":"taillight","brake":"brakelight"}.get(role,role)


def mirror(bone, model=""):
    """The joint across the car: door_dside_f and door_pside_f, wheel_lf and wheel_rf, misc_l and misc_r. A part that comes along with another
    (linkedModels) is the other half of a pair, like the right of two side skirts, and hangs there. From Astra XO Modkit."""
    for a, b in (("dside","pside"),("_lf","_rf"),("_lr","_rr"),("_lm","_rm"),("_l","_r")):
        for x, y in ((a,b),(b,a)):
            if x in bone and (x not in ("_l","_r") or bone.endswith(x)):
                return bone.replace(x,y) if x not in ("_l","_r") else bone[:-2]+y
    return bone


TIERS = ("High","Medium","Low","VeryLow")
STEP = .03
NEIGHBOURS = np.array([(x*1_000_000+y)*1_000+z for x in (-1,0,1) for y in (-1,0,1) for z in (-1,0,1)],np.int64)


def voxels(points):
    """Cells of 3 cm, as one number each."""
    c = np.floor(np.asarray(points)/STEP).astype(np.int64)+500
    return (c[:,0]*1_000_000+c[:,1])*1_000+c[:,2]


def sample(pos, triangles, most):
    """Points spread over a surface by area, at most about `most`, plus its corners."""
    a,b,c = pos[triangles].transpose(1,0,2)
    area = np.linalg.norm(np.cross(b-a,c-a),axis=1)/2
    if not len(area) or area.sum()<=0:
        return pos
    rng = np.random.default_rng(5)
    n = int(min(most,max(1,area.sum()/(STEP*STEP/4))))
    pick = rng.choice(len(area),n,p=area/area.sum())
    u,v = rng.random((2,n))
    flip = u+v>1
    u[flip],v[flip] = 1-u[flip],1-v[flip]
    return np.concatenate([a[pick]+(b[pick]-a[pick])*u[:,None]+(c[pick]-a[pick])*v[:,None],pos])


def write_glb(root, folder, destination, name, row=None, mods=(), tuning=(), unread=None):
    unread = [] if unread is None else unread
    doc = dict(asset={"version":"2.0","generator":"Vehicle Forge"},scene=0,
               scenes=[{"nodes":[]}],nodes=[],meshes=[],accessors=[],bufferViews=[],
               materials=[],images=[],textures=[])
    blob = bytearray()

    def view(data):
        blob.extend(bytes(-len(blob)%4))
        doc["bufferViews"].append(dict(buffer=0,byteOffset=len(blob),byteLength=len(data)))
        blob.extend(data)
        return len(doc["bufferViews"])-1

    def accessor(data, kind, indices=False):
        data = np.asarray(data,dtype="<u4" if indices else "<f4")
        entry = dict(bufferView=view(data.tobytes()),type=kind,count=data.size if indices else len(data),
                     componentType=5125 if indices else 5126)
        if kind=="VEC3":
            entry.update(min=data.min(0).tolist(),max=data.max(0).tolist())
        doc["accessors"].append(entry)
        return len(doc["accessors"])-1

    textures = {k.lower():v for k,v in json.loads((folder/"textures.json").read_text()).items()}
    cache = {}
    missing = set()

    def texture(key):
        if key not in textures:
            if key:
                missing.add(key)
            return None
        if key not in cache:
            with Image.open(folder/textures[key]) as image:
                buf = io.BytesIO()
                image.convert("RGBA").save(buf,"PNG",compress_level=1)
            cache[key] = len(doc["images"])
            doc["images"].append(dict(bufferView=view(buf.getvalue()),mimeType="image/png"))
            doc["textures"].append(dict(source=cache[key]))
        return dict(index=cache[key])

    variants = {}
    def variant(index,role):
        if not role:
            return index
        mat = dict(doc["materials"][index])
        mat["name"] += f" {role} {index}"
        key = index,role
        if key in variants:
            return variants[key]
        variants[key] = len(doc["materials"])
        doc["materials"].append(mat)
        return variants[key]

    seconds = {}
    alike = {}

    def shaders(drawable):
        """The materials of one drawable: [material of each shader]. A part of a mod that has the very same material as the car takes the car's,
        so a new paint reaches it too (Astra XO Modkit)."""
        slots = []
        group = drawable.find("ShaderGroup/Shaders")
        for shader in (group if group is not None else []):
            kind = shader.findtext("Name","").lower()
            samplers = {p.get("name","").lower():p.findtext("Name","").lower()
                        for p in shader.findall("Parameters/Item") if p.get("type")=="Texture"}
            diffuse = samplers.get("diffusesampler","")
            paint = "paint" in kind
            glass = "vehglass" in kind
            pbr = dict(metallicFactor=.55 if paint else 0.,roughnessFactor=.2 if paint or glass else .65)
            material = dict(name=kind+" "+diffuse,pbrMetallicRoughness=pbr)
            tex = texture(diffuse)
            if tex and not (paint and "specmap" in diffuse):
                pbr["baseColorTexture"] = tex
            if glass:
                material["alphaMode"]="BLEND"
                pbr["baseColorFactor"]=[.65,.72,.8,.32]
            if "lightsemissive" in kind:
                factor = shader.find("Parameters/Item[@name='matDiffuseColor']")
                tint = xyz(factor) if factor is not None else np.ones(3)
                # HDR control values are not normalized diffuse colour factors.
                material["emissiveFactor"] = (tint if np.all((0<=tint)&(tint<=1)) and tint.any()
                                               else np.ones(3)).tolist()
                # The source diffuse color participates in both reflected and emitted light.
                # Keep its normalized factor and the source emission multiplier separately.
                pbr["baseColorFactor"] = [*material["emissiveFactor"],1.]
                multiplier = shader.find("Parameters/Item[@name='emissiveMultiplier']")
                if multiplier is not None:
                    strength = float(multiplier.get("x", "1"))
                    if np.isfinite(strength) and 0 <= strength <= 100:
                        material["extensions"] = {"KHR_materials_emissive_strength":{"emissiveStrength":strength}}
                if tex:
                    material["emissiveTexture"]=tex
            bump = texture(samplers.get("bumpsampler",""))
            if bump:
                material["normalTexture"]=bump
            same = json.dumps([material,samplers.get("diffusesampler2","") if paint else ""],sort_keys=True)
            if same not in alike:
                alike[same] = len(doc["materials"])
                if paint and samplers.get("diffusesampler2"):
                    seconds[len(doc["materials"])] = samplers["diffusesampler2"]
                doc["materials"].append(material)
            slots.append(alike[same])
        return slots

    def skeleton(drawable):
        bones = list(drawable.find("Skeleton/Bones")) if drawable.find("Skeleton/Bones") is not None else []
        matrices = []
        for b in bones:
            q = [float(b.find("Rotation").get(k)) for k in "xyzw"]
            matrix = np.eye(4)
            matrix[:3,:4] = np.asarray(affine(dict(rotation=turn(q),translation=xyz(b.find("Translation")).tolist(),
                                                    scale=xyz(b.find("Scale")).tolist())))[:3,:4]
            parent = number(b,"ParentIndex")
            matrices.append(matrices[parent]@matrix if 0<=parent<len(matrices) else matrix)
        return bones, matrices

    from vehicle_scene import affine
    d = root.find("Drawable")
    slots = shaders(d)
    bones, matrices = skeleton(d)
    tags = {number(b,"Tag"):i for i,b in enumerate(bones)}
    names = [b.findtext("Name","") for b in bones]
    groups, twice = defaultdict(list), set()
    for child in root.findall("Physics/LOD1/Children/Item"):
        drawer = child.find("Drawable")
        if drawer is not None and number(child,"BoneTag") in tags and any(drawer.find("DrawableModels"+t+"/Item") is not None for t in TIERS):
            joint = tags[number(child,"BoneTag")]
            # a motorbike has every wheel twice in here, once for each of two bodies it hits things with: one of them is enough (Astra XO Modkit)
            sign = hashlib.sha256(b"".join(ET.tostring(m) for t in TIERS for m in drawer.findall("DrawableModels"+t))).digest()
            if (joint,sign) not in twice:
                twice.add((joint,sign))
                groups[joint].append(drawer)
    turned = {}
    for i,whose in share_wheels(names,groups).items():
        turned[i] = np.diag([-1.,-1.,1.,1.])@matrices[whose]           # half around the upright axis, at the place of its own joint
        turned[i][:3,3] = matrices[i][:3,3]
    parts = defaultdict(list)
    axis = np.array([[1,0,0],[0,0,1],[0,-1,0]])
    surface = []                    # what the best detail level drew, to know a lower level's copy of it
    lower = []                      # pieces that only a lower detail level has (Astra XO Modkit)
    grid = {}

    def covered(pos):
        """How much of these points lies on what is drawn already, within 3 cm."""
        if "keys" not in grid:
            pts = [sample(p,t,40_000) for p,t in surface]
            grid["keys"] = np.unique(voxels(np.concatenate(pts))) if pts else np.zeros(0,np.int64)
        near = voxels(pos)[:,None]+NEIGHBOURS[None,:]
        return np.isin(near,grid["keys"]).any(1).mean() if len(pos) else 1.

    def draw(drawer, joint, slots, place, key, best_only=False, label=lambda owner: ""):
        """The geometry of one drawable: its best detail level, and from the lower ones what only they have."""
        drawn = set()
        for level, tier in enumerate(TIERS):
            models = drawer.find("DrawableModels"+tier)
            if models is None or not len(models):
                continue
            here = set()
            for model in models:
                for geom in model.find("Geometries"):
                    attrs,faces = streams(geom)
                    if joint is None and "BlendWeights" in attrs and number(model,"HasSkin"):
                        palette = np.fromstring(geom.findtext("BoneIDs",""),sep=",",dtype=int)
                        weights = attrs["BlendWeights"]
                        ids = attrs["BlendIndices"][np.arange(len(weights)),weights.argmax(1)].astype(int)
                        if len(palette):
                            ids = palette[np.clip(ids,0,len(palette)-1)]
                        tri = ids[faces]
                        owners = np.where(tri[:,1]==tri[:,2],tri[:,1],tri[:,0])
                    else:
                        owners = np.full(len(faces),joint if joint is not None else number(model,"BoneIndex"))
                    shader_index = number(geom,"ShaderIndex")
                    if shader_index>=len(slots):
                        raise ValueError("Invalid YFT shader reference")
                    if drawn:
                        keep = ~np.isin(owners,list(drawn))
                        if not keep.any():
                            continue
                        faces,owners = faces[keep],owners[keep]
                    here |= set(np.unique(owners).tolist())
                    mat = doc["materials"][slots[shader_index]]
                    channels = lamp_channels(attrs,faces) if "emissiveFactor" in mat else np.zeros(len(faces),int)
                    pairs = owners.astype(np.int64)*256 + channels
                    for pair in np.unique(pairs):
                        owner, channel = divmod(int(pair),256)
                        used,idx = np.unique(faces[pairs==pair].ravel(),return_inverse=True)
                        transform = place(owner,model)
                        linear = axis@transform[:3,:3]
                        pos = attrs["Position"][used]@linear.T+axis@transform[:3,3]
                        if np.linalg.det(linear)<0:
                            idx = idx.reshape(-1,3)[:,::-1].ravel()
                        triangles = idx.reshape(-1,3)
                        a,b,c = pos[triangles].transpose(1,0,2)
                        valid = np.linalg.norm(np.cross(b-a,c-a),axis=1)>1e-12
                        if not valid.any():
                            continue
                        if not valid.all():
                            keep,idx = np.unique(triangles[valid].ravel(),return_inverse=True)
                            used,pos = used[keep],pos[keep]
                        if drawn:
                            if covered(sample(pos,idx.reshape(-1,3),3000))>.6:
                                continue                # a coarser copy of something that is drawn already
                            lower.append(label(owner))
                        else:
                            surface.append((pos,idx.reshape(-1,3)))
                        out = {"POSITION":accessor(pos,"VEC3")}
                        if "Normal" in attrs:
                            normals = attrs["Normal"][used]@np.linalg.inv(linear)
                            normals = repair_normals(pos,idx,normals)
                            out["NORMAL"]=accessor(normals,"VEC3")
                        for n in range(2):
                            if "TexCoord"+str(n) in attrs:
                                out[f"TEXCOORD_{n}"]=accessor(attrs["TexCoord"+str(n)][used],"VEC2")
                        parts[key(owner)].append(dict(attributes=out,indices=accessor(idx,"SCALAR",True),
                                                      extras={"gta5LightChannel":channel} if channel else {},
                                                      material=variant(slots[shader_index],lamp_role(channel,pos[:,2].mean()<0))))
            drawn |= here
            if best_only and drawn:
                break

    own = lambda owner, model: matrices[owner] if not number(model,"HasSkin") else np.eye(4)
    draw(d,None,slots,own,int,label=lambda owner: names[owner] if owner<len(names) else "")
    for joint,drawers in groups.items():
        for drawer in drawers:
            draw(drawer,joint,slots,lambda owner, model: turned.get(owner,matrices[owner]),int,label=lambda owner: names[owner])
    for i,b in enumerate(bones):
        node = dict(name=names[i],extras=dict(sourceJoint=number(b,"Tag"),pivot=(axis@matrices[i][:3,3]).tolist()))
        if names[i] in ("forks_u","handlebars"):          # the fork of a motorbike turns about its own upright axis, which leans back (Astra XO Modkit)
            node["extras"]["up"] = (axis@matrices[i][:3,2]).tolist()
        if parts[i]:
            node["mesh"]=len(doc["meshes"])
            doc["meshes"].append(dict(name=names[i],primitives=parts[i]))
        doc["nodes"].append(node)
        parent = number(b,"ParentIndex")
        if parent<0:
            doc["scenes"][0]["nodes"].append(i)
        else:
            doc["nodes"][parent].setdefault("children",[]).append(i)
    kit, seen_lower = [], lower[:]        # a tuning part's own coarser levels are no piece of the car
    for entry in tuning:                # the tuning parts of the mod, each a piece of its own on the joint it hangs on (Astra XO Modkit)
        made = []
        for model, part in entry["models"]:
            bone = entry["bone"] if model==entry["id"] else mirror(entry["bone"],model)        # the other half of a pair hangs on the joint across
            at = names.index(bone) if bone in names else names.index(entry["bone"]) if entry["bone"] in names else names.index("chassis") if "chassis" in names else 0
            drawable = part.find("Drawable")
            if drawable is None:
                continue
            own_slots = shaders(drawable)
            _, inner = skeleton(drawable)
            n = len(doc["nodes"])
            place = lambda owner, model, inner=inner: matrices[at]@(inner[owner] if not number(model,"HasSkin") and owner<len(inner) else np.eye(4))
            draw(drawable,None,own_slots,place,lambda owner, n=n: n,label=lambda owner, m=model: m)
            for kid in part.findall("Physics/LOD1/Children/Item"):
                drawer = kid.find("Drawable")
                if drawer is not None:
                    draw(drawer,0,own_slots,lambda owner, model: matrices[at],lambda owner, n=n: n,True)
            if not parts[n]:
                continue
            doc["nodes"].append(dict(name=model,mesh=len(doc["meshes"]),extras=dict(gta5Mod=entry["id"],gta5Kind=entry["type"],pivot=(axis@matrices[at][:3,3]).tolist())))
            doc["meshes"].append(dict(name=model,primitives=parts[n]))
            doc["nodes"][at].setdefault("children",[]).append(n)
            made.append(model)
        if entry["id"] in made:
            kit.append({k:v for k,v in entry.items() if k!="models"}|{"linked":[m for m in entry["linked"] if m in made]})
        else:
            unread.append({"id":entry["id"],"name":entry["name"],"why":"its file holds no shape"})
    used_slots = sorted({p["material"] for mesh in doc["meshes"] for p in mesh["primitives"]})
    remap = {slot:i for i,slot in enumerate(used_slots)}
    doc["materials"] = [doc["materials"][slot] for slot in used_slots]
    for mesh in doc["meshes"]:
        for primitive in mesh["primitives"]:
            primitive["material"] = remap[primitive["material"]]
    for field in ("textures","images"):
        if not doc[field]:
            del doc[field]
    if any("KHR_materials_emissive_strength" in m.get("extensions",{}) for m in doc["materials"]):
        doc["extensionsUsed"] = ["KHR_materials_emissive_strength"]
    doc["extras"] = dict(sourceModel=name,sourceLightingVersion=1,missingTextures=sorted(missing),wheelsTurned=True)
    if kit:
        doc["extras"]["tuning"] = kit
    if unread:
        doc["extras"]["unread"] = unread
    if seen_lower:
        doc["extras"]["lowerOnly"] = sorted(set(filter(None,seen_lower)))
    found = liveries(folder,textures,destination,[remap[i] for i in seconds if i in remap],set(seconds.values()),mods)
    if found:
        doc["extras"]["liveries"] = found
    if row is not None:
        doc["extras"]["vehicle"]={x.tag:x.text for x in row if x.tag in
                                  ("vehicleMakeName","gameName","handlingId","vehicleClass","layout","audioNameHash")}
    blob.extend(bytes(-len(blob)%4))
    doc["buffers"]=[dict(byteLength=len(blob))]
    header=json.dumps(doc,separators=(",",":"),allow_nan=False).encode()
    header+=b" "*(-len(header)%4)
    with destination.open("xb") as stream:
        stream.write(struct.pack("<4sIII4s",b"glTF",2,28+len(header)+len(blob),len(header),b"JSON"))
        stream.write(header)
        stream.write(struct.pack("<I4s",len(blob),b"BIN\0"))
        stream.write(blob)
    return doc["extras"]


def make_project(glb, info):
    import project
    from fit_scene import auto_fit
    from import_rules import apply_verified
    p = project.new(glb)
    model = info["sourceModel"]
    meta = info.get("vehicle", {})
    p.update(model=model, name=meta.get("gameName") or model,
             manufacturer=meta.get("vehicleMakeName") or "", gta5=info)
    if p["manufacturer"].casefold()==model.casefold():
        p["manufacturer"]=""
    p["modelName"]=p["name"]
    from startup_family import VEHICLE_CLASSES
    category = meta.get("vehicleClass","").removeprefix("VC_")
    category = {"SPORTS":"SPORT","SPORTS_CLASSIC":"SPORT_CLASSIC"}.get(category,category)
    if category in VEHICLE_CLASSES:
        p["fit"]["vehicle_class"]=category
        p["category"]=category.title()
    doc, data = project.read_geometry_source(glb)
    cfg = p["config"]
    cfg.update(auto_fit(doc,data,cfg) or {})
    apply_verified(p,doc,data)
    pivots = {n["name"][-2:]:dict(node=n["name"],point=n["extras"]["pivot"])
              for n in doc["nodes"] if "mesh" in n and re.fullmatch("wheel_[lr][fr]",n["name"])}
    if len(pivots)==4:
        cfg.update(wheels=pivots,wheel_source="imported",anchor_only=[],wheel_meshes=[])
    for n in doc["nodes"]:
        if n["name"] in ("seat_dside_f","seat_pside_f","seat_f","seat_r"):          # the last two: a motorbike, one behind the other
            pivot = n["extras"]["pivot"]
            side = {"seat_f":"left","seat_r":"right"}.get(n["name"]) or ("left" if pivot[0]<0 else "right")
            cfg.setdefault("seat_preview",{})[side] = dict(position=pivot,yaw=0,confidence="Source seat joint")
    p["fit"]["private_handling_info"]=True
    from handling_catalog import FIELDS
    mass = info.get("sourceHandling",{}).get("fMass")
    low, high = FIELDS["fMass"][-2:]
    if category not in ("MOTORCYCLE","CYCLE"):
        low = 600               # only a motorbike is that light. A car that says less stays with the weight of the game's own, as before (Astra XO Modkit)
    if mass is not None and low <= mass <= high:
        p["fit"]["handling_overrides"] = {"fMass":mass}
    return p
