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

       python run.py serve

       python run.py menu swap|undo KEY      (astra_menu.py)

Also the commands of answers.py, the questions the modkit asks about launchers, installed cars and the game files.

stays open and answers one JSON line per question on stdin, {"id", "command", "data"}, with one JSON line on
stdout, {"id", "result"} or {"id", "error"}. The same commands, plus the facts a game build needs:
  stock-ids        The game's own vehicle ids, once this PC is set up.        out: {ids}
  reference-file   Where the reference of the game's own car lies.            out: {path}
  placement        Where the game puts a car: its placement matrix.            in: {doc, config, reference}  out: {matrix}
  anchors          The wheel anchors the engine sees on a scene.               in: {doc, config}  out: {anchors}
  handling-fields  The handling values a build may carry, with their limits.  out: {fields}
  lamp-role        The lamp of a GTA 5 light channel.                          in: {channel, front}  out: {role}
  new              A new project for a model, the way Studio makes one.        in: {source}  out: {project}
  rules            Studio's settings for a fresh import (brakes, seat guides).  in: {project, source}  out: {project, changes}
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


def _jobs():
    """The converter unpacks RAR files in the engine's Jobs folder."""
    import project
    import workspace_paths
    (workspace_paths.root(project.HOME) / "Jobs").mkdir(parents=True, exist_ok=True)


def gta5_scan(data):
    import gta5_archive
    import gta5_convert
    _jobs()
    files = gta5_archive.discover(Path(data["source"]))
    found = list(gta5_convert.models(files))
    locked = any(k.endswith(".yft") and v[:4] == b"FXAP" for k, v in files.items())
    out = []
    for key, edition in found[:200]:
        stem = Path(key).stem.removesuffix("_hi")
        out.append({"key": key, "edition": edition, "stem": stem, "file": Path(key).name, "size": len(files[key])})
    metas = {k: v.decode("utf-8", "replace") for k, v in files.items() if Path(k).name == "vehicles.meta"}
    skipped = [{"file": k, "why": why, "locked": shut} for k, why, shut in files.skipped[:100]]          # what stayed out: a damaged language file does no harm, a locked .yft does
    return {"found": out, "locked": locked, "has_car": bool(found), "metas": metas, "skipped": skipped}


def gta5_convert(data):
    import gta5_archive
    import gta5_convert as converter
    _jobs()
    files = gta5_archive.discover(Path(data["source"]))
    target = Path(data["target"])
    info = converter.convert(files, data["key"], target)
    info["edition"] = data.get("edition", "")
    p = converter.make_project(target, info)
    return {"project": p, "info": info}


def stock_ids(data):
    import project
    from reference_data import stock_ids as ids
    return {"ids": list(ids(project.HOME))}


def reference_file(data):
    import project  # noqa: F401  (sets up the engine's home first, like Studio does)
    import reference_data
    return {"path": str(reference_data.settings())}


def placement(data):
    from complex_drawable import scene_instances
    return {"matrix": scene_instances(data["doc"], data["config"], data["reference"], placement_only=True)}


def anchors(data):
    from complex_drawable import scene_nodes
    return {"anchors": scene_nodes(data["doc"], data["config"])[1]}


def handling_fields(data):
    import handling_catalog
    return {"fields": handling_catalog.flat()}


def lamp_role(data):
    from vehicle_lighting import gta5_lamp_role
    return {"role": gta5_lamp_role(data.get("channel"), bool(data.get("front")))}


def new(data):
    import project
    return {"project": project.new(Path(data["source"]))}


def rules(data):
    import project
    import import_rules
    p = data["project"]
    doc, blob = project.read_geometry_source(Path(data["source"]))
    changes = import_rules.apply_verified(p, doc, blob)
    return {"project": p, "changes": changes}


COMMANDS = {"fit": fit, "inspect": inspect, "identity": identity, "preflight": preflight, "export": export,
            "gta5-scan": gta5_scan, "gta5-convert": gta5_convert, "stock-ids": stock_ids, "reference-file": reference_file,
            "placement": placement, "anchors": anchors, "handling-fields": handling_fields, "lamp-role": lamp_role, "new": new, "rules": rules}


def _jsonable(obj):
    """Turn what the engine returns into plain JSON: numpy into numbers and lists, a path into {"__path__": text}, a set into a list."""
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
        if isinstance(obj, np.bool_):
            return bool(obj)
    if isinstance(obj, Path):
        return {"__path__": str(obj)}
    if isinstance(obj, (set, frozenset)):
        return sorted(obj, key=str)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _decode(obj, call):
    """The other way: {"__path__"} is a path again, {"__call__": n} a function that asks the caller and waits for its answer."""
    if isinstance(obj, dict):
        if set(obj) == {"__path__"}:
            return Path(obj["__path__"])
        if set(obj) == {"__call__"}:
            return lambda *args: call(obj["__call__"], args)
        return {k: _decode(v, call) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode(v, call) for v in obj]
    return obj


def _error(exc):
    """An error as the caller can raise it again: its kind, the kinds below it, and its arguments where they are plain."""
    args = []
    for a in exc.args:
        try:
            json.dumps(a)
            args.append(a)
        except (TypeError, ValueError):
            args.append(str(a))
    out = {"error": str(exc), "type": type(exc).__name__, "kinds": [k.__name__ for k in type(exc).__mro__], "args": args}
    if isinstance(exc, OSError) and exc.errno is not None:          # with the file it is about, as Python says it
        out["os"] = [exc.errno, exc.strerror, *(None if f is None else str(f) for f in (exc.filename,)), getattr(exc, "winerror", None),
                     None if exc.filename2 is None else str(exc.filename2)]
    return out


def serve(stdin, out):
    """One question per line, one answer per line, until stdin closes. What the engine prints goes to stderr, never into an answer.

    A question is {"id", "command", "data"}. For the commands of answers.py data is {"args": [...], "kwargs": {...}}.
    While a command runs it may ask back, {"id", "call": n, "args"}, when the caller gave it a function; the caller answers {"reply"}."""
    sys.stdout = sys.stderr
    sys.path.insert(0, str(HERE))
    import answers

    def send(obj):
        out.write(json.dumps(obj, ensure_ascii=False, default=_jsonable) + "\n")
        out.flush()

    for line in stdin:
        if not line.strip():
            continue
        ask = {}
        try:
            ask = json.loads(line)
            number = ask.get("id")

            def call(n, args, number=number):
                send({"id": number, "call": n, "args": list(args)})
                reply = json.loads(stdin.readline() or "{}")
                return _decode(reply.get("reply"), call)
            data = _decode(ask.get("data") or {}, call)
            if ask["command"] in answers.ANSWERS:
                result = answers.ANSWERS[ask["command"]](*data.get("args", ()), **data.get("kwargs", {}))
            else:
                result = COMMANDS[ask["command"]](data)
            answer = {"id": number, "result": result}
        except Exception as exc:        # the caller raises it again; the program stays up for the next question
            answer = {"id": ask.get("id"), **_error(exc)}
        try:
            send(answer)
        except (TypeError, ValueError) as exc:
            send({"id": ask.get("id"), **_error(exc)})
    return 0


def main(argv):
    if argv == ["setup"]:           # Vehicle Forge's setup window, see astra_setup.py
        _setup_path()
        sys.path.insert(0, str(HERE))
        import astra_setup
        return astra_setup.run()
    if argv[:1] == ["menu"] and len(argv) == 3:          # the quick in-game menu, see astra_menu.py
        _setup_path()
        sys.path.insert(0, str(HERE))
        import astra_menu
        return astra_menu.main(argv[1:])
    if argv == ["serve"]:
        _setup_path()
        return serve(sys.stdin, sys.__stdout__)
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
