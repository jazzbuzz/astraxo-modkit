# The quick in-game menu for launchers prepared with the original Vehicle Forge, for Astra XO Modkit.
# Copyright (C) 2026 JazzBuzz. Part of the separate Vehicle Forge program.
# SPDX-License-Identifier: GPL-3.0-only
"""The in-game menu of launchers that were prepared with the original Vehicle Forge.

Since 19 December 2026 that menu searches all vehicles in the game for lamps, again and again, as soon as one custom car
is installed. Players lost about a third of their frame rate. A new setup builds the quick menu from the source in
tools/companion. This file finds launchers that still have the slow one, builds the quick one and swaps that single file.
The old file and its approval are kept, so there is a way back. It is part of Vehicle Forge and runs in its process:

    python run.py menu swap KEY        lines that start with "@@ " are for the modkit's page
    python run.py menu undo KEY
    run.py serve answers menu.view and menu.needs
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import workspace_paths  # noqa: F401  (run.py has set up the engine's search path)

HERE = Path(__file__).resolve().parent
ENGINE = HERE if (HERE / "studio").is_dir() else HERE.parents[1] / "engine"
DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "AstraXOModkit"      # the modkit's folder, where it keeps the old menus

COMPANION = ENGINE / "tools" / "companion"
VISE = "https://github.com/letilav0/VISE.git"
MENU = "plugins/vise-menu.asi"
KEPT = DATA / "Menus"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SWITCHES = [f"-DVISE_BUILD_{part}=ON" for part in ("CORE", "HOSTS", "PLUGINS", "MENU_PLUGIN")]
TOOLS = {"Git": ("Git for Windows", "Fetches the source code. Keep its default options.", ""),
         "CMake": ("CMake", "Runs the build. Keep its default options.", ""),
         "Visual Studio": ("Microsoft C++ Build Tools", "The compiler, several GB. In its installer tick “Desktop development with C++”.", "https://visualstudio.microsoft.com/visual-cpp-build-tools/")}
TARGETS = ["vise_menu_asi", "vise_menu_corona_tests", "vise_menu_portable_tests", "vise_menu_offline_smoke", "vise_menu_ui_tests"]
_kinds = {}


def ensure(path):
    path.mkdir(parents=True, exist_ok=True)
    return path


def remove(path):
    def again(call, name, _):
        try:
            os.chmod(name, 0o700)
            call(name)
        except OSError:
            pass
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, onerror=again)
    elif os.path.lexists(path):
        os.remove(path)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json(path, value):
    path = Path(path)
    ensure(path.parent)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump(value, f, indent=2, ensure_ascii=False)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.remove(name)


def record():
    return json.loads((COMPANION / "companion.json").read_text(encoding="utf-8"))


def carries_fix(path):
    return record()["marker"].encode() in Path(path).read_bytes()


def _policy(exe, fingerprint):
    """The person's own approval of this launcher. Launchers with a fixed set of parts have none, and stay as they are."""
    from vehicle_runtime.compatibility import HOSTS
    from vehicle_runtime.local_pairing import approval
    return None if fingerprint in HOSTS else approval(exe, fingerprint)


def _built_from(menu):
    """The source revisions a menu file was built from, by the notes of every launcher approved on this PC."""
    from vehicle_runtime.platform_support import engine_home
    found = set()
    for path in (engine_home() / "LocalRunnerApprovals").glob("*.json"):
        note = read_json(path, {})
        try:
            if note["componentSha256"][MENU] == menu:
                found.add(note["provenance"]["viseForgeBuiltRevision"])
        except (KeyError, TypeError):
            continue
    return found


def kind(exe, fingerprint):
    """"slow", "quick", or "" when it is another menu or nobody can tell. Only for launchers whose parts were checked."""
    policy = _policy(exe, fingerprint)
    if not policy:
        return ""
    menu = policy["componentSha256"][MENU]
    if menu not in _kinds:
        _kinds[menu] = "quick" if carries_fix(exe.parent / MENU) else "slow" if _built_from(menu) & set(record()["slow"]) else ""
    return _kinds[menu]


def needs():
    """Free tools that are missing for the build: the list of the engine's own setup, without the parts only a launcher needs."""
    from tools import setup_sources
    missing = setup_sources.missing_build_tools(needs_inputs=True)
    return [{"name": name, "what": what, "url": own or url} for start, (name, what, own) in TOOLS.items() for found, _, url in missing if found.startswith(start)]


# ------------------------------------------------------------------ building it

def build(work, folder, say, kit=("-A", "x64")):
    """Compile the quick menu and run its own tests. `folder` is the launcher's, for the two title profiles."""
    import project
    import workspace_paths
    from tools import managed_git, setup_sources
    from vehicle_runtime.filesystem import require_build_volume
    parent = workspace_paths.root(project.HOME) / "RunnerSources"
    require_build_volume(work)
    ensure(parent)
    say("Getting the source")
    packed = setup_sources.companion(parent)
    headers = json.loads((packed / "tools/native-headers.json").read_text(encoding="utf-8"))
    inputs = setup_sources.checkout(parent, "vise-authorized", VISE, headers["revision"])
    env = managed_git.managed_environment((packed, inputs), setup_sources.build_environment())
    source, out, profiles = work / "source", work / "build", ensure(work / "profiles")

    def run(*command, cwd=work):
        command = [shutil.which(str(command[0]), path=env["PATH"]) or str(command[0]), *map(str, command[1:])]
        print(">", *command, flush=True)
        if subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW).returncode:
            raise ValueError("The build stopped at this step: " + Path(command[0]).stem)

    run("git", "clone", "--no-local", "--no-checkout", "--", packed, source)
    env = managed_git.new_clone_environment(source, str(packed), env, record=True)
    run("git", "checkout", "--detach", "HEAD", cwd=source)
    python = Path(sys.executable)
    run(python.with_name("python.exe") if python.name.lower() == "pythonw.exe" else python, source / "tools/Prepare-NativeHeaders.py", inputs, cwd=source)
    for name in ("1.0.2.1.json", "natives.1.0.2.1.json"):
        shutil.copyfile(folder / "profiles" / name, profiles / name)
    shutil.copyfile(source / "profiles/schema.json", profiles / "schema.json")
    say("Compiling. This takes a few minutes")
    run("cmake", "-S", source, "-B", out, *kit, f"-DVISE_PROFILE_INPUT:PATH={profiles}", *SWITCHES)
    run("cmake", "--build", out, "--config", "Release", "--parallel", "4", "--target", *TARGETS)
    say("Testing it")
    run("ctest", "--test-dir", out, "-C", "Release", "--output-on-failure", "--no-tests=error", "-R", r"^vise\.offline\.menu_")
    made = sorted(out.rglob("vise-menu.asi"))
    if len(made) != 1:
        raise ValueError("The build finished without the menu.")
    return made[0]


# ------------------------------------------------------------------ swapping it

def _launcher(key):
    """(program, approval, folder, its seven parts), or a plain reason why this launcher has to stay as it is."""
    from project import digest
    from vehicle_runtime import reference_host, runners
    exe = runners.executable(key).resolve(strict=True)
    host = digest(exe)
    policy = _policy(exe, host)
    if not policy:
        raise ValueError("This launcher can't take another menu.")
    pair, missing = runners.component_pair(host, {name: exe.parent / name for name in runners.COMPONENTS}, exe)
    if missing:
        raise ValueError("This launcher needs a repair first. Go on with the setup.")
    reference_host.idle({"process": exe.name})
    return exe, policy, host, pair


def _put(key, exe, policy, parts):
    """One approval and the files that go with it, both or neither. The engine keeps a copy of what was there."""
    from vehicle_runtime import integration
    from vehicle_runtime.local_pairing import approval_path
    paper = approval_path(exe)
    before = paper.read_bytes()
    write_json(paper, policy)
    try:
        return integration.change(key, component_source=parts)
    except BaseException:
        paper.write_bytes(before)
        raise


def swap(key, say=lambda text: print("@@", text, flush=True), make=build):
    """Give one launcher the quick menu. Everything else in it stays byte for byte the same."""
    import project
    from project import digest
    exe, policy, host, pair = _launcher(key)
    if kind(exe, host) != "slow":
        raise ValueError("This launcher doesn’t have the slow menu.")
    note = record()
    ready = ensure(KEPT) / f"vise-menu-{note['commit'][:12]}.asi"
    work = Path(tempfile.mkdtemp(prefix="menu-", dir=ensure(workspace_paths.root(project.HOME) / "Jobs"))).resolve()
    try:
        if not (ready.is_file() and carries_fix(ready)):
            made = make(work, exe.parent, say)
            if not carries_fix(made):
                raise ValueError("The finished menu is not the quick one.")
            fresh = ready.with_suffix(".new")
            shutil.copyfile(made, fresh)
            fresh.replace(ready)
        say("Putting it in place")
        parts = work / "parts"
        for name in pair:
            ensure((parts / name).parent)
            shutil.copyfile(ready if name == MENU else exe.parent / name, parts / name)
        origin = {**(policy.get("provenance") or {}), "menu": {"companion": note["commit"], "upstream": note["revision"], "replaced": pair[MENU]}}
        backup = _put(key, exe, {**policy, "componentSha256": {**pair, MENU: digest(ready)}, "provenance": origin}, parts)
        write_json(KEPT / f"{key}.json", {"backup": backup, "approval": policy, "now": digest(ready)})
    finally:
        remove(work)


def _way_back(key):
    kept = read_json(KEPT / f"{key}.json") or {}
    return kept if Path(kept.get("backup") or "?").is_dir() else None


def undo(key):
    """The menu the launcher had before."""
    exe, policy, _, pair = _launcher(key)
    kept = _way_back(key)
    if not kept or kept["now"] != pair[MENU]:
        raise ValueError("The old menu of this launcher is no longer here.")
    _put(key, exe, kept["approval"], Path(kept["backup"]))
    (KEPT / f"{key}.json").unlink()


def view(key, exe, fingerprint):
    """What the page shows about the menu of one launcher."""
    now = kind(exe, fingerprint)
    return {"menu": now, "undo": now == "quick" and bool(_way_back(key))}


def main(argv):
    """menu swap KEY or menu undo KEY. The last line of a failure starts with "Error: "."""
    import traceback
    what, key = argv
    try:
        {"swap": swap, "undo": undo}[what](key)
    except Exception as exc:
        traceback.print_exc()
        print(f"Error: {exc}", flush=True)
        return 1
    return 0
