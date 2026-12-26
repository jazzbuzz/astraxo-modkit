# Vehicle Forge command-line bridge for Astra XO Modkit.
# Copyright (C) 2026 JazzBuzz. Part of the separate Vehicle Forge program.
# SPDX-License-Identifier: GPL-3.0-only
#
# This is the only file of ours in the vehicle-forge/ folder. It is GPL-3.0-only, like the
# Vehicle Forge engine it drives, and it is published with that source. It runs Vehicle Forge
# as its own program: a command, a JSON file in, a JSON file out, so the garage never has to
# import the engine. There is no shared memory and no import in either direction.
"""Usage: python run.py COMMAND IN.json OUT.json

Commands:
  fit          Measure the hubs and axles of a model.      in: {source, config}        out: {fit}
  inspect      Report wheels, ground planes and more.      in: {source, config}        out: {report}
  preflight    The engine's strict project check.          in: {project}               out: {ok} or error
  export       Write a shareable .vadd package.            in: {project, dest}          out: {dest}
  gta5-scan    List the cars inside a GTA 5 mod.           in: {source}                 out: {found, ...}
  gta5-convert Convert one GTA 5 car to a project.         in: {source, key, target}    out: {project, info}
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _engine_root():
    """The engine lives beside this file in the package (vehicle-forge/), or at ../../engine in the repo."""
    if (HERE / "studio").is_dir() and (HERE / "compiler").is_dir():
        return HERE
    return HERE.parents[1] / "engine"


def _setup_path():
    root = _engine_root()
    for folder in ("", "research", "compiler", "studio"):
        path = str(root / folder) if folder else str(root)
        if path not in sys.path:
            sys.path.insert(0, path)


def fit(data):
    import project
    doc, blob = project.read_geometry_source(Path(data["source"]))
    from fit_scene import auto_fit
    return {"fit": auto_fit(doc, blob, data["config"]) or {}}


def inspect(data):
    import project
    doc, blob = project.read_geometry_source(Path(data["source"]))
    from fit_scene import inspect_scene
    return {"report": inspect_scene(doc, blob, data["config"])}


def identity(data):
    import project
    import vehicle_identity
    doc, _ = project.read_geometry_source(Path(data["source"]))
    values, origins = vehicle_identity.detect(doc, Path(data["source"]))
    return {"values": values, "origins": origins}


def preflight(data):
    import project
    project.preflight(data["project"], source_only=bool(data.get("source_only", True)))
    return {"ok": True}


def export(data):
    import project
    project.export(data["project"], Path(data["dest"]))
    return {"dest": data["dest"]}


def gta5_scan(data):
    import gta5_archive
    import gta5_convert
    files = gta5_archive.discover(Path(data["source"]))
    found = list(gta5_convert.models(files))
    locked = any(k.endswith(".yft") and v[:4] == b"FXAP" for k, v in files.items())
    out = []
    for key, edition in found[:200]:
        stem = Path(key).stem.removesuffix("_hi")
        out.append({"key": key, "edition": edition, "stem": stem, "file": Path(key).name})
    return {"found": out, "locked": locked, "has_car": bool(found)}


def gta5_convert(data):
    import gta5_archive
    import gta5_convert as converter
    files = gta5_archive.discover(Path(data["source"]))
    target = Path(data["target"])
    info = converter.convert(files, data["key"], target)
    info["edition"] = data.get("edition", "")
    p = converter.make_project(target, info)
    return {"project": p, "info": info}


COMMANDS = {"fit": fit, "inspect": inspect, "identity": identity, "preflight": preflight, "export": export,
            "gta5-scan": gta5_scan, "gta5-convert": gta5_convert}


def _jsonable(obj):
    """Turn the numpy the engine returns into plain numbers and lists, the way a saved car stores them."""
    try:
        import numpy as np
    except ImportError:
        np = None
    if np is not None:
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def main(argv):
    if len(argv) != 3 or argv[0] not in COMMANDS:
        sys.stderr.write(__doc__)
        return 2
    _setup_path()
    command, in_path, out_path = argv
    data = json.loads(Path(in_path).read_text(encoding="utf-8"))
    try:
        result = COMMANDS[command](data)
    except Exception as exc:        # a plain line the garage can show
        sys.stderr.write(f"{type(exc).__name__}: {exc}\n")
        return 1
    Path(out_path).write_text(json.dumps(result, ensure_ascii=False, default=_jsonable), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
