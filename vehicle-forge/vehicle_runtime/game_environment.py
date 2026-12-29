"""Prepare an independent startup archive; preserve legacy shared title bindings."""
from pathlib import Path
import os
import hashlib
import shutil
import tempfile
import stat

import workspace_paths
from project import digest, load
from . import runners, library
from .filesystem import SURROGATE, can_link, join_folder, leads_away, unname
from .game_files import GAME, NOTES, pieces
from .package_storage import check_folder, copy_verified
from .reference_host import idle
from .platform_support import require_windows_runner
from .startup import original


def source_title(home):
    archive = Path(runners.environment(home)["archive"])
    from reference_data import settings
    title = Path(load(settings(home))["title"]) if settings(home).is_file() else archive.parent/"game_scarlett_master.exe"
    if title.parent.resolve()!=archive.parent.resolve():
        raise ValueError("The prepared title and archive are in different folders. Rescan the original game files.")
    if digest(title) != runners.TITLE:
        raise ValueError("Select the compatible game installation in Original game files & resources.")
    for name in ("packs.rpf","levels.rpf"):
        if not (title.parent/name).is_file():
            raise ValueError("Missing game resource: "+name)
    return title


def destination_for(home,key,source,*,overlay=False):
    root=workspace_paths.root(home)
    if own_view(source):
        raise ValueError("This folder is only the modkit's own view of the game. Choose the folder with your own GTA VI.")
    if overlay:
        destination=root/"GameEnvironments"/(key+"-overlay")
        if destination.is_relative_to(source) or source.is_relative_to(destination):
            raise ValueError("Choose a workspace outside the game installation.")
        return destination
    if _drive(root)==_drive(source):
        return root/"GameEnvironments"/(key+"-shared")
    # Windows hardlinks require one volume. Keep the private view next to GameData.
    # When nothing can be written there it goes to the top of that drive, or into the folder of the game itself: pieces() leaves it alone (Astra XO Modkit).
    token=hashlib.sha256(str(home).casefold().encode()).hexdigest()[:16]
    top=next((p for p in (source,*source.parents) if os.path.ismount(p)),source)
    places=[p/BESIDE/(token+"-"+key) for p in dict.fromkeys((source.parent,top,source)) if _drive(p)==_drive(source)]
    return (next((p for p in places if p.is_dir()),None) or next((p for p in places if _writable(p.parent.parent)),places[0]))


BESIDE="VehicleForge-GameEnvironments"


def own_view(folder):
    """Is this one of the views made here, and not somebody's folder? Only in those anything is ever taken away."""
    return Path(folder).parent.name in (BESIDE,"GameEnvironments")


def _drive(path):
    """The number of the drive a file or folder really lies on. A second name for a file works only on the same one."""
    return Path(path).stat().st_dev


def _writable(folder):
    try:
        os.rmdir(tempfile.mkdtemp(prefix=".try-",dir=folder))
        return True
    except OSError:
        return False


def plan(home,key,*,replace=False):
    title=source_title(home)
    runners.directory(key)
    if not replace:
        release(home,key)
    info=runners.inspect(key,display=True)
    overlay=info.get("startup_archive_overlay",False)
    destination=destination_for(home,key,title.parent,overlay=overlay)
    if key==runners.REFERENCE or info["abi"]!=1 or info["pairing_status"]!="verified":
        raise ValueError("Prepare a verified ABI-1 runner and Vise Forge components first.")
    if info["dependency_status"] not in ("available","no-profile"):
        raise ValueError("Restore the runner runtime dependencies first.")
    if (runners.directory(key)/"multi-host.json").exists() and not replace:
        runners.require(key)
        return title,destination,0
    if not overlay:
        from .filesystem import require_shared_game_volume
        require_shared_game_volume(title.parent)
    original({"archive":str(title.parent/"packs.rpf")})
    return title,destination,_room(title.parent,destination,overlay)


BIG=1<<30                       # a file from another drive is linked from this size on, and copied below it


def _room(source,destination,overlay):
    """So much is copied: packs.rpf, and what lies on another drive where Windows allows no link to it."""
    rows=pieces(source)                         # a part that can't be reached is told about here, before anything is made
    required=0 if (destination/"packs.rpf").is_file() else (source/"packs.rpf").stat().st_size
    if not overlay:
        here,joined,away=_drive(source),[],[]
        for src,rel,info in rows:
            if any(rel.is_relative_to(j) for j in joined) or _drive(src)==here:
                continue
            if info is None:
                joined.append(rel)
            elif rel!=Path("packs.rpf") and not os.path.lexists(destination/rel):
                away.append(info[0])
        links=not any(size>=BIG for size in away) or can_link(next(p for p in destination.parents if p.is_dir()))
        required+=sum(size for size in away if size<BIG or not links)
    return required


def ensure_idle(key):
    from .processes import games
    for process in {*games(),runners.executable(key).name}:
        idle({"process":process})


def of_the_game(rel,info,view):
    """Does the view need this? A file that is only new counts when the game could read it: a pack of an update, but not a screenshot."""
    kind=rel.suffix.lower()
    there=os.path.lexists(view/rel)
    return there if info is None else kind not in NOTES and (there or kind in GAME)


def _inner(path):
    """A real folder of the view itself. Never a link, and never a drive somebody has connected here: nothing in such a place is ours to look at or to take away."""
    info=path.lstat()
    return stat.S_ISDIR(info.st_mode) and not getattr(info,"st_reparse_tag",0)&SURROGATE


def _joined(view,place):
    """Does the link in the view lead to this folder? One whose folder is gone does not."""
    try:
        return leads_away(view) and view.samefile(place)
    except OSError:
        return False


def _inside(view,rel=Path(".")):
    """(path, name below the view) of everything in it, a folder after its content. Links are not followed."""
    for entry in list((view/rel).iterdir()):
        if _inner(entry):
            yield from _inside(view,rel/entry.name)
        yield entry,rel/entry.name


def _same(view,place):
    """The same file, or our copy of one that lies on another drive."""
    if view.samefile(place):
        return True
    ours,theirs=view.stat(),place.stat()
    return _drive(view)!=_drive(place) and ours.st_nlink==1 and (ours.st_size,ours.st_mtime_ns)==(theirs.st_size,theirs.st_mtime_ns)


def bring_notes(source,view):
    """The launchers' own files as the person has them now. One that was changed while playing with the cars is newer and stays."""
    for path,rel,info in pieces(source):
        if info is None or rel.suffix.lower() not in NOTES or info[0]>1<<20 or not (view/rel).parent.is_dir():
            continue
        target=view/rel
        if target.is_file() and target.stat().st_nlink==1 and target.stat().st_mtime_ns>=info[1]:
            continue
        fresh=target.with_name(target.name+".new")
        try:                                    # never a reason not to play
            shutil.copy2(path,fresh)
            os.replace(fresh,target)            # a view made up to 0.98.0 has a link here, and the person's own file stays as it is
        except OSError:
            fresh.unlink(missing_ok=True)


def validate_view(source,view):
    """Check all shared files and private archive on every launch."""
    source=Path(source)
    view=Path(view)
    library.ordinary_path(view)
    expected=[row for row in pieces(source) if of_the_game(row[1],row[2],view)]
    for src,rel,info in expected:
        dst=view/rel
        if not os.path.lexists(dst):
            raise ValueError("Original game files changed. Restore the modded game environment: "+str(rel))
        if info is None:
            if not dst.is_dir() or leads_away(dst) and not _joined(dst,src):
                raise ValueError("Missing game view directory: "+str(rel))
        elif rel==Path("packs.rpf"):
            runners.isolated_archive(dst,source/rel)
        elif not dst.is_file() or not _same(dst,src):
            raise ValueError("Original game files changed. Restore the modded game environment: "+str(rel))
    known={rel for _,rel,_ in expected}
    for path,rel in _inside(view):
        if rel not in known and (leads_away(path) or path.is_file() and rel.suffix.lower() not in NOTES and path.stat().st_nlink!=1):
            raise ValueError("Unexpected shared file in game view: "+str(rel))
    return [src for src,rel,info in expected if info is not None]


# ------------------------------------------------------------------ the view follows the game (Astra XO Modkit)

def _clear(path):
    """Take away what stands at this place of the view, name by name. The files behind the names belong to the game and are not touched."""
    if not os.path.lexists(path):
        return
    if not any(own_view(p) for p in path.parents):
        raise ValueError("Not a view of the game: "+str(path))
    if _inner(path):
        for entry in list(path.iterdir()):
            _clear(entry)
    _take(path)


def _take(path):
    """One name in a view: of a link only the link itself, also when the place it led to is gone."""
    if path.lstat().st_file_attributes&stat.FILE_ATTRIBUTE_DIRECTORY:
        path.rmdir()
    else:
        unname(path)


def _bring(src,dst):
    """One file of the game for the view: a second name for it. From another drive a link, or a copy when it is small or Windows allows no link."""
    if _drive(src)==_drive(dst.parent):
        os.link(src,dst)
        return
    if src.stat().st_size>=BIG:
        try:
            os.symlink(src,dst)
            return
        except OSError:
            pass
    copy_verified(src,dst)


def lay(source,view,progress=lambda message: None):
    """Make the view show the game as it is today. What is right already stays, so later on this takes only a moment."""
    source,view=Path(source),Path(view)
    here,kept,joined=_drive(view),set(),[]
    for src,rel,info in pieces(source):
        dst=view/rel
        kept.add(rel)
        if rel==Path(".") or any(rel.is_relative_to(j) for j in joined):
            continue
        if info is None:
            if _drive(src)!=here:
                joined.append(rel)              # a whole folder on another drive
                if not _joined(dst,src):
                    _clear(dst)
                    join_folder(src,dst)
            elif not dst.is_dir() or not _inner(dst):
                _clear(dst)
                dst.mkdir()
        elif rel==Path("packs.rpf"):
            if not dst.is_file() or dst.stat().st_nlink!=1 or dst.stat().st_size!=info[0]:
                _clear(dst)
                progress("Copying and verifying the private startup archive")
                copy_verified(src,dst)
        elif rel.suffix.lower() in NOTES:
            if not dst.exists() and info[0]<=1<<20:
                shutil.copy2(src,dst)
        elif not (dst.is_file() and _same(dst,src)):
            progress("Referencing "+str(rel))
            _clear(dst)
            _bring(src,dst)
    for path,rel in _inside(view):              # a file that left the game, or one an earlier version took along although it never belonged to it
        if rel in kept:
            continue
        if leads_away(path):
            _clear(path)
        elif path.is_dir():
            try:
                path.rmdir()
            except OSError:
                pass                            # something in it was made while playing
        elif rel.suffix.lower() not in NOTES and path.stat().st_nlink!=1:
            _clear(path)


def _bound(key):
    """(notes, folder of the game, view) of a launcher whose view was made here, or None."""
    path=runners.directory(key)/"multi-host.json"
    if key==runners.REFERENCE or not path.is_file():
        return None
    cfg=load(path)
    if not cfg.get("sharedGameSource") or cfg.get("archiveOverlay"):
        return None
    view=Path(cfg["arguments"][1]).parent
    return (cfg,Path(cfg["sharedGameSource"]),view) if own_view(view) else None


def mend(key):
    """Before a start, and before the page says how things stand: files of the game that were replaced get their place in the view again. A backup that was brought back
    was enough to lock the cars out, and so was a launcher in the folder of the game that got an update. Returns True when something was put right."""
    from .processes import games
    try:
        bound=_bound(key)
        if not bound or not bound[1].is_dir() or not bound[2].is_dir():
            return False
        _,source,view=bound
        try:
            validate_view(source,view)
            return False
        except ValueError:
            pass
        runners.isolated_archive(view/"packs.rpf",source/"packs.rpf")          # the list with the cars is in there, so only the setup makes a new one
        if digest(source/Path(bound[0]["arguments"][1]).name)!=runners.TITLE or games():
            return False                        # another version of the game, or it runs right now
        with library.locked():
            lay(source,view)
            validate_view(source,view)
        print("The view of the game follows your folder again.",flush=True)
        return True
    except (OSError,ValueError,KeyError,TypeError,IndexError):
        return False                            # whoever asks next gets the reason


def lost(home,key):
    """Why the view has to be made again: "gone" when somebody deleted it, "moved" when the game lies in another folder now, "changed" when packs.rpf is another one.
    "" when it is fine, when there is none yet, or when only its drive is not connected."""
    try:
        bound=_bound(key)
        if not bound:
            return ""
        cfg,source,view=bound
        if not Path(view.anchor).exists():
            return ""
        if not (view/"packs.rpf").is_file() or not Path(cfg["arguments"][1]).is_file():
            return "gone"
        now=Path(runners.environment(home)["archive"])
        if not now.is_file():
            return ""
        if not source.is_dir() or not source.samefile(now.parent):
            return "moved"
        return "changed" if now.stat().st_size!=(view/"packs.rpf").stat().st_size else ""
    except (OSError,ValueError,KeyError,TypeError,IndexError):
        return ""


def release(home,key):
    """Let go of a view that is of no use any more, so that the setup makes a new one. Its note is kept beside, as with every other change of it."""
    from .processes import games
    if not lost(home,key) or games():
        return False
    import uuid
    path=runners.directory(key)/"multi-host.json"
    path.replace(path.with_name("multi-host.before-shared-"+uuid.uuid4().hex+".json"))
    return True


def sweep(key):
    """Take away the views of folders the game has left. Their names alone kept the old game on that drive, all 200 GB of it, after somebody had moved it."""
    bound=_bound(key)
    if not bound:
        return
    for note in runners.directory(key).glob("multi-host.before-shared-*.json"):
        try:
            view=Path(load(note)["arguments"][1]).parent
            if own_view(view) and view.is_dir() and not view.samefile(bound[2]) and key in view.name:
                for entry in list(view.iterdir()):
                    _clear(entry)
                view.rmdir()
        except (OSError,ValueError,KeyError,TypeError,IndexError):
            continue


def validate_overlay(source,view):
    """Guard all original inputs and validate the single private startup archive."""
    source,view=Path(source),Path(view)
    library.ordinary_path(view)
    if source.is_relative_to(view) or view.is_relative_to(source):
        raise ValueError("The private startup directory must be outside original GameData")
    runners.isolated_archive(view/"packs.rpf",source/"packs.rpf")
    if any(path.name!="packs.rpf" for path in view.iterdir()):
        raise ValueError("Unexpected files in the private startup directory")
    return [path for path,rel,info in pieces(source) if info is not None and rel.suffix.lower() not in NOTES]


def prepare(home,key,progress=lambda message: None, *, replace=False):
    require_windows_runner()
    with library.locked():
        title,destination,required=plan(home,key,replace=replace)
        overlay=runners.inspect(key,display=True).get("startup_archive_overlay",False)
        validate=validate_overlay if overlay else validate_view
        ensure_idle(key)
        config=runners.directory(key)/"multi-host.json"
        if config.exists() and not replace:
            return
        if config.exists() and replace:
            if load(config).get("sharedGameSource") and not (overlay and not load(config).get("archiveOverlay")):
                raise ValueError("This runner already uses the compact modded game environment.")
        library.ordinary_path(destination.parent,missing=True)
        destination.parent.mkdir(exist_ok=True)
        check_folder(destination.parent,write=True,required=required)
        for left in destination.parent.glob(".prepare-*"):      # of a setup that was cut off. Nobody else makes one right now
            _undo(left)
        _explain(destination.parent)
        if not destination.exists():
            stage=Path(tempfile.mkdtemp(prefix=".prepare-",dir=destination.parent))
            made=stage/destination.name         # so that it is one of our own views from the beginning
            try:
                made.mkdir()
                if overlay:
                    progress("Copying and verifying the private startup archive")
                    copy_verified(title.parent/"packs.rpf",made/"packs.rpf")
                else:
                    lay(title.parent,made,progress)
                validate(title.parent,made)
                ensure_idle(key)
                made.rename(destination)
            except BaseException:
                # Do not chmod shared files or recurse through user paths on cleanup.
                _undo(made)
                raise
            finally:
                try:
                    stage.rmdir()
                except OSError:
                    pass
        elif not overlay:
            lay(title.parent,destination,progress)
        validate(title.parent,destination)
        archive=destination/"packs.rpf"
        archive.chmod(archive.stat().st_mode | stat.S_IWRITE)
        _stock_again(title.parent/"packs.rpf",archive)
        original({"archive":str(archive)})
        previous=None
        session=None
        if config.exists():
            if overlay:
                try:
                    runners.require(key)
                    session=Path(load(config)["root"])
                except (OSError,ValueError,KeyError):
                    pass  # The old binding cannot prove a reusable session.
            import uuid
            previous=config.with_name("multi-host.before-shared-"+uuid.uuid4().hex+".json")
            config.rename(previous)
        try:
            if overlay:
                runners.configure(key,title,shared_game_source=title.parent,overlay_archive=archive,session=session)
            else:
                runners.configure(key,destination/title.name,shared_game_source=title.parent)
        except BaseException:
            if previous is not None:
                previous.replace(config)
            raise
        if not overlay:
            sweep(key)


def _explain(folder):
    """Beside somebody's game this folder looks like a second one of 200 GB, and people delete it."""
    if folder.name!=BESIDE:
        return
    try:
        (folder/"READ ME.txt").write_text("This folder belongs to the Astra XO Modkit. Your cars need it.\n\nIt looks like a second GTA VI, but it only shows the files of yours a second time. "
            "It takes about 4.8 GB, whatever Windows says.\n\nYou can delete it when you don't use the modkit any more. Your game and your saves are not in here.\n",encoding="utf-8")
    except OSError:
        pass


def _undo(folder):
    """What was made of a view before something stopped it. Only its names go, whatever the files behind them allow."""
    if not folder.is_dir():
        return
    for path,rel in _inside(folder):
        try:
            _take(path)
        except OSError:
            pass
    try:
        folder.rmdir()
    except OSError:
        pass


def _stock_again(source,archive):
    """A view that was there before may still have the list with the cars in its packs.rpf. The new note begins with the game's own list."""
    from metadata_control import ENTRY,STORED
    try:
        original({"archive":str(archive)})
        return
    except ValueError:
        pass
    _,stored=original({"archive":str(source)})
    with archive.open("r+b") as file:
        file.seek(ENTRY)
        file.write(stored)
        file.flush()
        os.fsync(file.fileno())
