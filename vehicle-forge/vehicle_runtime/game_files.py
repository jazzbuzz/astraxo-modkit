"""Which files are GTA VI, and where they really lie (Astra XO Modkit).

Vehicle Forge took everything in the folder of the game for a part of it, and turned a folder with a link in it away. On the PCs of
other people a part of the game lies on another drive with a link in its place, the launcher with its saves lives right beside it,
and so do its zip, pictures and other tools. The game always has the same version here (compatibility.TITLE), so its files are
known: some on top, the textures below data\\ttdb and the packs below pack.
"""
import os
from pathlib import Path
import re
import stat

from . import families
from .filesystem import leads_away

TITLE, SIZE = "game_scarlett_master.exe", 120181760
# Launchers keep small files of their own beside the game, bindings.ini with the keys for example, and write them anew when somebody changes a key. The game has no
# files of these kinds. Up to 0.98.0 every such change locked the cars out.
NOTES = (".ini", ".txt", ".log", ".toml", ".json", ".cfg")
GAME = (".rpf", ".exe", ".dll", ".ttpf", ".bin", ".xvd", ".pri", ".xml", ".config", ".alignmentchunk")
PACKS = (".rpf", ".ttpf")
LAUNCHER = {"larp-launcher.exe", "launcher-config.json", "vodka-portable.txt", "lmb.toml"}
OURS = {"gameenvironments", "runnerbuilds", "runnersessions"}            # folders the engine makes itself. The view of the game would be a part of itself
ROOM = 3000                     # so many names are looked at in folders nobody knows


def pieces(source):
    """[(where it really lies, its name below the folder, (size, date) or None for a folder), ...] of all that belongs to the game. The folder itself comes first, and
    every folder before what is in it. Links are followed. Raises OSError when a part of the game can't be reached, its drive may not be connected."""
    source = Path(source).resolve(strict=True)
    rows, room = [(source, Path("."), None)], [ROOM]
    for name in _names(source):
        kind = os.path.splitext(name)[1].lower()
        ours = name.lower() in ("data", "pack")
        try:
            place, info = _at(source / name)
        except OSError:
            if ours or kind in PACKS or name.lower() == TITLE:
                raise
            continue
        if info is not None:
            if kind == ".exe" and name.lower() != TITLE and info[0] != SIZE:
                continue                                # a launcher or a tool right beside the game
            if kind in GAME or kind in NOTES or kind == ".png":
                rows.append((place, Path(name), info))
        elif name.lower() == "pack":
            rows += _all(place, Path(name), (source, place))
        elif name.lower() == "data":
            rows.append((place, Path(name), None))
            for part in _names(place):
                if part.lower() == "ttdb":
                    below, about = _at(place / part)
                    rows += [(below, Path(name, part), about)] if about is not None else _all(below, Path(name, part), (source, place, below))
                else:
                    rows += _packs(place / part, Path(name, part), (source, place), room)
        elif source.parent != source:                   # on top of a drive the other folders have nothing to do with the game
            rows += _packs(source / name, Path(name), (source,), room)
    return rows


def everything(folder, rel=Path(".")):
    """The same rows for any other folder, with all that is in it. Like package_storage.scan, but links are followed."""
    place, _ = _at(Path(folder))
    return _all(place, Path(rel), (place,))


def _names(folder):
    return sorted(os.listdir(folder), key=str.lower)


def _at(path):
    """(where it really lies, (size, date) or None for a folder)"""
    try:
        place = path.resolve(strict=True) if leads_away(path) else path
    except FileNotFoundError as exc:                    # the link is there, what it leads to is not: that is the name to tell
        raise FileNotFoundError(exc.errno, exc.strerror, os.readlink(path).removeprefix("\\\\?\\")) from exc
    info = place.stat()
    return place, None if stat.S_ISDIR(info.st_mode) else (info.st_size, info.st_mtime_ns)


def _all(place, rel, above):
    """One of the game's own folders with everything in it."""
    rows = [(place, rel, None)]
    for name in _names(place):
        there, info = _at(place / name)
        if info is not None:
            rows.append((there, rel / name, info))
        elif there not in above:                        # a link that leads back up would never end
            rows += _all(there, rel / name, (*above, there))
    return rows


def _packs(path, rel, above, room, deep=3):
    """A folder that is none of the game's own. Somebody may have put packs there for the launcher to find, so those count, and the folder only when it has some.
    What a launcher keeps there does not: it writes its saves and settings while the game runs."""
    low = path.name.lower()
    if low in OURS or low.startswith(("vehicleforge", "$")) or re.fullmatch("[0-9a-f]{8}", low):          # the last one: saves, by the number of the game
        return []
    try:
        place, info = _at(path)
        if info is not None:
            return [(place, rel, info)] if path.suffix.lower() in PACKS else []
        names = _names(place) if place not in above else []
        room[0] -= len(names)
        if room[0] < 0 or any(n.lower() in LAUNCHER or families.PROGRAM.fullmatch(n) for n in names):
            return []
        rows = []
        for name in names:
            if deep > 1 or name.lower().endswith(PACKS):
                rows += _packs(place / name, rel / name, (*above, place), room, deep - 1)
        return [(place, rel, None), *rows] if rows else []
    except OSError:
        return []
