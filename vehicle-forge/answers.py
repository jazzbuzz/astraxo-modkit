# Vehicle Forge answers for Astra XO Modkit.
# Copyright (C) 2026 JazzBuzz. Part of the separate Vehicle Forge program.
# SPDX-License-Identifier: GPL-3.0-only
#
# The questions Astra XO Modkit asks Vehicle Forge about launchers, installed cars and the game files, by name.
# `run.py serve` answers them in its own process; the modkit only sends a name and plain values (see run.py).
# Every answer is Vehicle Forge's own function, listed here, nothing else can be asked.
"""ANSWERS: {name: function}. A name is a group of ours and the function's own name, like "launchers.directory"."""
import hashlib
import importlib
import itertools
import os
import zipfile
from pathlib import Path

GROUPS = {
    "launchers": ("vehicle_runtime.runners", "directory executable profiles active label rename add detect inspect target_conflict saved_target component_pair"),
    "store": ("vehicle_runtime.library", "installation_folder check_build refresh publish ordinary_path"),
    "copies": ("vehicle_runtime.direct", "settle policy suits is_copy profile copies current prepare use tidy storage _toml unfinished"),
    "names": ("vehicle_runtime.families", "is_window title window_settings"),
    "views": ("vehicle_runtime.game_environment", "mend lost release own_view"),
    "play_link": ("vehicle_runtime.launcher_link", "entry places _upgrade_entry stock_path config_path original candidate connect windows"),
    "host": ("vehicle_runtime.reference_host", "idle"),
    "versions": ("vehicle_runtime.runner_selection", "versions description version_hint"),
    "storage": ("vehicle_runtime.package_storage", "runtime_data builds location"),
    "status": ("vehicle_runtime.package_status", "snapshot revision"),
    "settings": ("vehicle_runtime.runner_storage", "family graphics_card addon_for get_addon"),
    "running": ("vehicle_runtime.processes", "games"),
    "work": ("workspace_paths", "root"),
    "resources": ("game_resources", "read cache_path"),
    "reference": ("reference_data", "environment handling_ready stock_ids"),
    "files": ("vehicle_runtime.integration", "_copy"),
    "project": ("project", "display_name project_directory"),
    "lamps": ("own_lamps", "checked"),
}


def _bound(module, name):
    def answer(*args, **kwargs):
        return getattr(importlib.import_module(module), name)(*args, **kwargs)
    answer.__name__ = name
    return answer


ANSWERS = {f"{group}.{name}": _bound(module, name) for group, (module, names) in GROUPS.items() for name in names.split()}


# ------------------------------------------------------------------ what needs more than one call

_prints = {}


def _digest(path):
    """runners.digest and library.digest, remembered while size, date and file number stay the same: launcher and game are hundreds of megabytes,
    and switching one car off read every installed car again."""
    s = os.stat(path)
    key = (str(path), s.st_size, s.st_mtime_ns, s.st_ino)
    if key not in _prints:
        with open(path, "rb") as f:
            _prints[key] = hashlib.file_digest(f, "sha256").hexdigest()
    return _prints[key]


def facts():
    """The fixed values the modkit needs to know."""
    import project
    from complex_drawable import LOOK
    from vehicle_runtime import direct, game_files, runner_storage, runners
    from vehicle_runtime.local_pairing import RUNNER_PROFILES
    return {"REFERENCE": runners.REFERENCE, "RUNNERS_HOME": runners.HOME, "COMPONENTS": list(runners.COMPONENTS), "DRIVEN": sorted(direct.DRIVEN), "PLACE": direct.PLACE,
            "LOOK": LOOK, "TITLE": runner_storage.TITLE, "PROFILES": {k: list(v) for k, v in RUNNER_PROFILES.items()}, "HOME": project.HOME,
            "GAME_TITLE": game_files.TITLE, "GAME_SIZE": game_files.SIZE}


_locks, _numbers = {}, itertools.count(1)


def lock():
    """Take the lock of the car library, the one the engine takes while it installs. Held by this program until unlock()."""
    from vehicle_runtime import library
    held = library.locked()
    held.__enter__()
    number = next(_numbers)
    _locks[number] = held
    return number


def unlock(number):
    held = _locks.pop(number, None)
    if held:
        held.__exit__(None, None, None)
    return True


def launchers_in(folder, names):
    """Which of these program names in a folder are launchers by the engine's lists and by a look into the program."""
    from vehicle_runtime import direct, families
    folder = Path(folder)
    if folder.name.lower() in families.MADE:
        names = [n for n in names if families.ENGINE.fullmatch(n)]
    return [folder / n for n in names if families.PROGRAM.fullmatch(n) and not families.WINDOWS.search(n) and not families.is_window(folder / n)
            and (families.SURE.fullmatch(n) or direct.suits(folder / n))]


def is_program(name):
    """Is this a name a launcher program may have, by the engine's list?"""
    from vehicle_runtime import families
    return bool(families.PROGRAM.fullmatch(name))


def download(url, size, pin, target, cancelled=lambda: False, told=lambda done: None):
    from vehicle_runtime import forge_package
    return forge_package.download(url, size, pin, Path(target), cancelled, told)


def check_archive(archive, root):
    """The engine's check of every name in a ZIP before it is unpacked."""
    from vehicle_runtime import forge_package
    with zipfile.ZipFile(archive) as z:
        forge_package.check_entries(z, root)
    return True


def instances(doc, config, reference):
    """(node, matrix, corner) of every part as the game places it."""
    from complex_drawable import scene_instances
    return [list(row) for row in scene_instances(doc, config, reference, with_nodes=True)]


def setup_digest():
    """Unless somebody in this process gave the engine a remembering one already (the full edition's game.py does)."""
    import project
    from vehicle_runtime import library, runners
    if runners.digest is project.digest:
        runners.digest = _digest
    if library.digest is project.digest:
        library.digest = _digest
    return True


def check_calls(say, stop):
    """For the modkit's test of the line between both programs: it speaks, asks whether to stop, and says what it heard."""
    say("one")
    say("two")
    return {"stop": stop(), "path": Path("x") / "y"}


def menu_view(key, exe, fingerprint):
    import astra_menu
    return astra_menu.view(key, Path(exe), fingerprint)


def menu_record():
    import astra_menu
    return astra_menu.record()


def menu_needs():
    import astra_menu
    return astra_menu.needs()


ANSWERS.update({"menu.view": menu_view, "menu.needs": menu_needs, "menu.record": menu_record, "check.calls": check_calls, "facts": facts, "store.lock": lock, "store.unlock": unlock, "names.launchers_in": launchers_in, "names.is_program": is_program, "pack.download": download,
                "pack.check": check_archive, "instances": instances})
setup_digest()
