"""Read local mod containers. Never extract archive paths to the filesystem."""
from pathlib import Path, PurePosixPath
import io
import struct
import subprocess
import tempfile
import zipfile
import zlib

LIMIT = 512 << 20
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KINDS = {".rpf", ".yft", ".ytd", ".meta", ".rar", ".zip", ".lua", ".gxt2"}      # .lua, .gxt2: mods name their liveries and tuning parts there (Astra XO Modkit)



class Unreadable(ValueError):
    """An archive, or one piece of it, that cannot be read here. locked: its maker closed it, else it is damaged."""
    def __init__(self, text, locked=False):
        super().__init__(text)
        self.locked = locked


class Files(dict):
    """The files of a mod by their path. skipped: what could not be read, [(path, why, locked)]. One such piece never stops the others: the dlc.rpf of a car had a damaged language
    file in it, which nobody needs, and the whole car was refused (Astra XO Modkit, 31 December 2026)."""
    def __init__(self):
        super().__init__()
        self.skipped = []

    def skip(self, path, exc):
        self.skipped.append((path, str(exc) or type(exc).__name__, bool(getattr(exc, "locked", False))))


def safe(name):
    name = name.replace("\\", "/")
    if name.startswith(("/", "-")) or ":" in name or ".." in name.split("/") or "\0" in name:
        raise ValueError(f"Unsafe archive path: {name!r}")
    return str(PurePosixPath(name))


def rar(path, name=None):
    cmd = ["tar", "-tf" if name is None else "-xOf", str(path.resolve())]
    if name is not None:
        if any(c in name for c in "*?[]"):
            raise ValueError("Wildcard in RAR member name")
        cmd += ["--", name]
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          creationflags=FLAGS) as proc:
        data = proc.stdout.read((LIMIT if name else 4 << 20) + 1)
        if len(data) > (LIMIT if name else 4 << 20):
            proc.kill()
            raise ValueError("RAR exceeds import limits")
        if proc.wait():
            raise Unreadable("Cannot read RAR. Extract the mod locally and select its folder.")
        return data


def rpf(data, broken=None):
    """Every file of an open archive: (path, bytes). broken(path, why) hears of each piece that cannot be read, and the others come all the same. Without it the first one ends the reading."""
    if len(data) < 16:
        raise Unreadable("Invalid RPF: too short")
    magic, count, size, mode = struct.unpack_from("<4sII4s", data)
    if magic != b"7FPR":
        raise Unreadable("Invalid RPF: no GTA V archive, or damaged")
    if mode not in (b"OPEN", bytes(4)):
        raise Unreadable("Expected a readable OPEN GTA V RPF7 mod archive", locked=True)
    start = 16 + 16 * count
    if count > 100000 or start + size > len(data):
        raise Unreadable("Invalid RPF directory")
    names = data[start:start+size]
    seen = set()

    def visit(i, prefix):
        if i >= count or i in seen or prefix.count("/") > 64:
            raise Unreadable("Invalid RPF tree")
        seen.add(i)
        at = 16 + i * 16
        offset, flags, a, b = struct.unpack_from("<4I", data, at)
        name = safe(names[offset & 65535:].split(b"\0", 1)[0].decode("utf8"))
        path = prefix + name
        if flags == 0x7fffff00:
            for j in range(a, a+b):
                yield from visit(j, path + "/" if i else "")
            return
        if Path(path).suffix.lower() not in KINDS:
            return
        try:
            payload = member(path, at, flags, a, b)
        except (ValueError, IndexError, zlib.error) as exc:
            if broken is None:
                raise
            broken(path, exc)
            return
        yield path, payload

    def member(path, at, flags, a, b):
        length = int.from_bytes(data[at+2:at+5], "little")
        pos = ((flags >> 8) & 0x7fffff) * 512
        resource = flags >> 31
        if resource and length == 0xffffff:
            length = int.from_bytes(bytes(data[pos+x] for x in (7,14,5,2)), "little")
        end = pos + (length or a)
        if end > len(data) or pos < start + size or end-pos > LIMIT:
            raise Unreadable(f"Invalid RPF member: {path}")
        payload = data[pos:end]
        if resource:
            version = (a >> 28) * 16 + (b >> 28)
            payload = struct.pack("<4sIII", b"RSC7", version, a, b) + payload[16:]
        elif b:
            raise Unreadable(f"Protected entry requires a readable mod export: {path}", locked=True)
        elif length:
            dec = zlib.decompressobj(-15)
            payload = dec.decompress(payload, min(a,LIMIT)+1)
            if not dec.eof or len(payload) != a or a > LIMIT:
                raise Unreadable(f"Invalid compressed entry: {path}")
        return payload

    yield from visit(0, "")


def discover(source):
    """Every file of a mod that matters for a car, from folders, ZIP, RAR and RPF archives inside each other: Files. An archive or a piece that is locked or damaged is left out and named in skipped.
    Only when nothing at all could be read the reason comes as an error."""
    files = Files()
    remaining = 2 << 30

    def add(name, data, depth=0):
        nonlocal remaining
        remaining -= len(data)
        if remaining < 0 or len(data) > LIMIT or depth > 8:
            raise ValueError("Mod exceeds import limits. Select a single DLC.")
        suffix = Path(name).suffix.lower()
        prefix = name + "/"
        try:
            inside(name, data, suffix, prefix, depth)
        except (Unreadable, struct.error, UnicodeDecodeError, zipfile.BadZipFile, NotImplementedError, zlib.error, EOFError) as exc:
            files.skip(name, exc)

    def inside(name, data, suffix, prefix, depth):
        if suffix == ".rpf":
            for entry, payload in rpf(data, lambda path, exc: files.skip(prefix+path, exc)):
                add(prefix+entry, payload, depth+1)
        elif suffix == ".zip":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for item in archive.infolist():
                    if Path(item.filename).suffix.lower() in KINDS:
                        if item.flag_bits & 1:
                            raise Unreadable("This ZIP asks for a password", locked=True)
                        if item.file_size > LIMIT:
                            raise ValueError("ZIP entry too large")
                        add(prefix+safe(item.filename), archive.read(item), depth+1)
        elif suffix == ".rar":
            from project import HOME, workspace_paths
            jobs = workspace_paths.root(HOME)/"Jobs"
            jobs.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=jobs) as folder:
                path = Path(folder)/"input.rar"
                path.write_bytes(data)
                for entry in rar(path).decode("utf8").splitlines():
                    if Path(entry).suffix.lower() in KINDS:
                        add(prefix+safe(entry), rar(path, entry), depth+1)
        else:
            if name.lower() in files:          # the same path twice in one archive: the first one counts, as in the game
                files.skip(name, ValueError("Duplicate resource: "+name))
            else:
                files[name.lower()] = data

    source = Path(source).resolve(strict=True)
    for path in source.rglob("*") if source.is_dir() else [source]:
        if path.suffix.lower() not in KINDS or not path.is_file():
            continue
        if not path.resolve().is_relative_to(source) or path.stat().st_size > LIMIT:
            raise ValueError("External or oversized input: "+path.name)
        add(path.relative_to(source).as_posix() if source.is_dir() else path.name, path.read_bytes())
    if not files and files.skipped:
        raise Unreadable(files.skipped[0][1], files.skipped[0][2])
    return files
