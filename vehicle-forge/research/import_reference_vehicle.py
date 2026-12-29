"""Compile independent native detail tiers from a local model."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

def source_keys(doc, bindings):
    """Lighting analysis uses the filtered mesh. Export uses original glTF indices."""
    result = {}
    for (node, index), values in bindings.items():
        mesh = doc["meshes"][doc["nodes"][node]["mesh"]]
        indices = mesh.get("_source_primitives")
        result[node, indices[index] if indices is not None else index] = values
    return result


def material_compiler(fragment, drawable, output, tools):
    from native_materials import MaterialCompiler
    from vehicle_runtime.platform_support import find_tool
    return MaterialCompiler(fragment, drawable, output / "textures",
                            find_tool(tools.resolve(), "vehicle-texture-dictionary"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path,help="new private output directory")
    parser.add_argument("--config", type=Path, help="vehicle import JSON")
    parser.add_argument("--base-color-tools", type=Path,
                        help="embed the source body base-color texture using the experimental reference shader binding")
    parser.add_argument("--model-id", help="emit privately named fragments for independent registration")
    args = parser.parse_args()
    if not args.model_id or not args.base_color_tools:
        parser.error("Provide the independent model identity and the texture tool directory")
    config=json.loads(args.config.read_bytes()) if args.config else {}
    from donor_profiles import require
    donor=require(config.get("donor","phoenix"))
    source=args.source.resolve(strict=True)
    dest=args.destination.resolve()
    if dest.exists():
        raise FileExistsError(dest)
    manifest={"source":source.name,"sourceSHA256":hashlib.sha256(source.read_bytes()).hexdigest(),
              "reference":donor.title(),"physics":"retained reference","tiers":{}}
    manifest["configuration"]=config
    with TemporaryDirectory(dir=dest.parent) as temp:
        out=Path(temp)/"vehicle"
        out.mkdir()
        from material_sources import store_materials
        manifest["sourceAppearance"]=store_materials(source,out)
        materials=manifest["sourceAppearance"].get("materials",[])
        complex_materials=args.base_color_tools and (args.model_id or len(materials)>1 or any(
            "baseColorTexture" not in m.get("pbrMetallicRoughness",{}) for m in materials))
        if args.model_id:
            import re
            if (not complex_materials or not re.fullmatch(r"[a-z0-9_]+", args.model_id)
                    or args.model_id in ("phoenix","deviant")):
                raise ValueError("independent export requires a distinct model ID and the complex drawable writer")
            manifest["modelId"] = args.model_id
        binding=None
        if complex_materials:
            from reference_fragment import ReferenceFragment
            from complex_drawable import DrawableWriter
            from glb_geometry import read_geometry_source
            doc,binary=read_geometry_source(source)
            manifest["meshletJointRevision"]=1
            from complex_drawable import LOOK
            manifest["modkitLook"]=LOOK             # Astra XO Modkit
            if config.get("wheels") and config.get("wheel_source","imported")=="imported":
                from reference_data import reference as load_reference
                from wheel_assembly import rolling_joints, validate_components
                # Astra XO Modkit names the pieces of a wheel. A classic project has at least rims with tyres.
                parts=config.get("wheel_components") or ["rims","tyres"]
                validate_components(parts)
                manifest["importedWheelAssembly"]=sorted(parts)
                manifest["wheelRenderJoints"]=rolling_joints(
                    b["name"] for b in load_reference(donor+".zft")[1]["drawable"]["skeleton"])
                print("Imported wheel components:",", ".join(sorted(parts)),flush=True)
            from automotive import plan
            rows=plan(doc,config.get("material_overrides"),config.get("material_finishes"))
            from vehicle_lighting import summary, bindings, legacy_gta5_lighting
            if legacy_gta5_lighting(doc):
                print("Warning: Older GTA V conversion lacks source light IDs. Reimport the original mod to recover intended rear and indicator colors.",flush=True)
            from light_assignments import resolve, resolve_auto, apply_edits, manual_bindings, surface_bindings, prepared
            manual=resolve(doc,binary,config)
            rear={}
            midline=[]
            vehicle_bounds=[]
            ready=prepared(doc,config)
            if ready is None:
                candidates,regions,white_leds,led_regions=resolve_auto(source,doc,binary,config,rows,rear,midline,vehicle_bounds)
            else:
                from vehicle_lighting import detect
                detect(doc,binary,config,vehicle_bounds=vehicle_bounds)
                candidates,regions,white_leds,led_regions={},{},set(),{}
                print("Prepared lamp surfaces:",len(ready),flush=True)
            print("Rear lamp islands:",len(rear),flush=True)
            # A static emissive shader on an automatic stop lamp would falsely
            # signal braking continuously. Keep its source until state binding
            # is verified. Explicit edits still take precedence.
            bindings_edits={**rear,**manual}
            edits={**{k:v for k,v in rear.items() if v[3]["role"]=="tail"},**manual}
            white_leds.difference_update(idx for _,idx,_,_ in edits.values())
            print(summary(candidates),flush=True)
            manual_bindings(doc,binary,config,bindings_edits,candidates,regions,midline[0] if midline else 0.)
            from vehicle_lighting import prefer_source_channels, fit_emitters
            fit_emitters(doc,binary,config,candidates,regions)
            candidates=prefer_source_channels(doc,candidates,regions,manual,config.get("material_overrides") or {})
            lamp_map=None
            if config.get("import_mode","auto")!="manual":
                from complex_drawable import compatible_samplers
                for index,row in enumerate(rows):
                    material,notes=compatible_samplers(doc["materials"][index],row)
                    doc["materials"][index]=material
                    manifest["sourceAppearance"]["materials"][index]=material
                    for note in notes:
                        row["notes"].append(note)
                        print("Warning:",row["name"],note,flush=True)
            manifest["sourceAppearance"]["automotive"]=rows
            from native_materials import front_variants
            led_slots=front_variants(manifest["sourceAppearance"],led_regions,config.get("material_overrides") or {},white_leds)
            apply_edits(manifest["sourceAppearance"],edits,led_slots,white_leds,{})
            led_slots.update(ready or {})
            wrap={}                                     # Astra XO Modkit: the damage cage, wrapped around this car
            for suffix,grid in (("_hi",0),("_mid",.025),("",.08)):
                name=donor+suffix+".zft"
                from reference_data import reference as load_reference
                import running_gear                     # Astra XO Modkit: wheels of another size, axles and hinges at other places
                path,stock=load_reference(name)
                reference=running_gear.moved(stock,config)
                selected=bindings(candidates,rows,reference["drawable"]["skeleton"],regions)
                for pair,_,ids,item in edits.values():
                    if item["role"]=="ignore":
                        for vertex in ids:
                            selected.get(pair,{}).pop(vertex,None)
                if lamp_map is not None and selected!=lamp_map:
                    raise ValueError("Inconsistent donor lamp joints across vehicle LODs")
                lamp_map=selected
                print(f"{name}: {len(selected)} lamp primitives (state response unverified)",flush=True)
                fragment=ReferenceFragment(path)
                import collision                        # Astra XO Modkit: walls and bullets hit this car's own shape
                before=collision.donor(fragment,stock["drawable"]["skeleton"]) if config.get("fit_collision") else None
                running_gear.write(fragment,stock,config)
                from lamp_pose import translate, aim_headlights
                import numpy as np
                from emitter_layout import layout as emitter_layout, compile_layout
                from complex_drawable import scene_instances
                placement=np.asarray(scene_instances(doc,config,reference,placement_only=True))
                bones=reference["drawable"]["skeleton"]
                records=emitter_layout(doc,config,candidates,regions,lamp_map,bones,placement,vehicle_bounds)
                positions,owners,aims=compile_layout(records,config,placement,candidates)
                translate(fragment,bones,positions)
                manifest["lampPlaces"]={joint:[round(float(v),4) for v in at] for joint,at in sorted(positions.items())}        # Astra XO Modkit: see component_catalog.place_lamps
                aim_headlights(fragment,bones,positions,owners,aims)
                import exhaust_pose                     # Astra XO Modkit: smoke, flames and nitrous come out of this car's own pipes
                if exhaust_pose.place(fragment,bones,placement,config.get("exhaust")):
                    print("Positioned exhaust joints",flush=True)
                if config.get("closed_windows"):        # Astra XO Modkit: windows that have no room in their door, see panes.py of the modkit
                    from joint_pose import tie
                    tie(fragment,bones,config["closed_windows"])
                print("Positioned lamp assemblies:", ", ".join(sorted(positions)),flush=True)
                compiler=material_compiler(fragment,reference["drawable"],out,args.base_color_tools)
                import build_events
                tier = {"_hi":"High", "_mid":"Medium", "":"Base"}[suffix]
                build_events.stage(tier + " LOD · Materials and textures")
                base=compiler.compile(manifest["sourceAppearance"],out,white_leds)
                build_events.stage(tier + " LOD · Geometry")
                writer=DrawableWriter(fragment,base)
                writer.wrap=wrap
                import finishes                         # Astra XO Modkit: the finishes of the game by name
                places=finishes.places(rows)
                writer.finish={i:places[row["finish"]] for i,row in enumerate(rows) if row.get("finish")}
                writer.finish12={i:finishes.corner12(row["finish"]) for i,row in enumerate(rows) if row.get("finish")}
                surfaces=surface_bindings(lamp_map,rear,manual)
                count=writer.replace(doc,binary,config,reference,grid,source_keys(doc,surfaces),source_keys(doc,led_slots))
                for role,(gap,edge) in writer.hinges.items():
                    # Advisory fit margins, independent of the native motion limits.
                    prefix="Warning: review" if gap>.02 or edge>.10 else "Checked"
                    print(f"{prefix} {tier} {role} hinge, bounds gap {gap:.4f}, "
                          f"edge offset {edge:.4f} vehicle units",flush=True)
                if wrap.get("made"):                    # joints that belong to the damage cage, in each of the three files
                    import anchors
                    tied=anchors.settle(fragment,stock["drawable"]["skeleton"],wrap["made"])
                if before is not None and wrap.get("made") and getattr(wrap["made"],"shape",None):
                    from running_gear import Gear
                    bones_,kept=stock["drawable"]["skeleton"],bytes(fragment.v)
                    collision.fit(fragment,bones_,collision.plan(wrap["made"].shape,Gear(fragment,bones_),before),"laid" in wrap["made"].shape)
                    problems=collision.check(fragment,bones_)
                    if problems:            # never a broken file: then walls hit the donor's shape as before
                        fragment.v[:]=kept
                        print("Warning: the shape for walls and bullets stays the donor's:","; ".join(problems[:3]),flush=True)
                    else:
                        print("Fitted the shape for walls and bullets",flush=True)
                if wrap.get("made") and not suffix:     # the last version is the file with the physics: the cage lies there, and everything that hangs in it
                    kept=bytes(fragment.v)
                    try:
                        anchors.write(fragment,stock["drawable"]["skeleton"],tied)
                        print("Wrapped the damage cage around the car, and tied everything to it",flush=True)
                    except ValueError as error:         # never a half written file: then the car dents like the donor
                        fragment.v[:]=kept
                        print("Warning: the damage cage stays as it is:",error,flush=True)
                if writer.unmatched_windows:
                    from vehicle_glass import WINDOW_BONES
                    names=[WINDOW_BONES.get(child,str(child)) for child in writer.unmatched_windows]
                    print(f"Warning: {tier} LOD has no unique glass match for {', '.join(names)}. "
                          "Breakable glass disabled for these windows.",flush=True)
                if args.model_id:
                    original = Path(name).stem
                    target = args.model_id + suffix
                    fragment.rename_vehicle(original, target)
                    name = target + ".zft"
                if config.get("wheel_source", "imported") == "native":
                    from vehicle_fit import orient_right_wheels
                    fragment.v=bytearray(orient_right_wheels(fragment.v))
                payload=fragment.finish()
                (out/name).write_bytes(payload)
                manifest["tiers"][name]={"bytes":len(payload),"geometries":count,
                    "materialSlotBase":base,"sha256":hashlib.sha256(payload).hexdigest()}
                if writer.panel_sections:
                    manifest["tiers"][name]["panelSections"]=writer.panel_sections
            (out/"automotive.json").write_text(json.dumps(rows,indent=2))
        (out/"import.json").write_text(json.dumps(manifest,indent=2))
        from patience import patient                    # Astra XO Modkit: a virus scanner may still look into it
        patient(out.rename,dest)
