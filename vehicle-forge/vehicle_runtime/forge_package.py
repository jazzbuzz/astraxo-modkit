"""What brings cars into the game: files of Vise Forge by zexrox, and of VISE by letilav0 (Astra XO Modkit).

Since 0.99.9 they come with the modkit, in tools/ingame/ingame-parts.zip (tools/make_ingame_parts.py of the modkit makes it; both are MIT, their notices lie in it).
So the setup needs no internet for them. Only when that file is gone or damaged, both packages are fetched from their makers' pages, as before.

From player.py of Vehicle Forge b1e9ac99, shortened to its own package. zexrox names the exact file with its size and
fingerprint. Nothing else is ever taken, and nothing of it is run here.

Since 0.98.3 only the part that puts cars on the game's list comes from Vise Forge (vise-vfs.asi). It is made from VISE 0.9.10, and the core and the menu
of that version stopped the game for up to a second. VISE 1.0 to 1.2 took these pauses out. Its own vise-vfs.asi can't read the game's list of
vehicles yet (read_stock_base in fidevice_hook.cpp, zexrox repaired that in his). The core hands over to that part in exactly the same way in both.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import ssl
import stat
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile

from .runner_selection import executable_architecture

VERSION = "0.9.10-forge.1"
SOURCE = "e239b233e3d7f0d85e5419199649432b4f04841a"
UPSTREAM = "331c34c436040ece900668ce9da5e3d89cd6210f"
ASSET = f"Vise-Forge-{VERSION}-windows-x64.zip"
URL = f"https://github.com/zexrox/vise-forge/releases/download/v{VERSION}/{ASSET}"
PAGE = f"https://github.com/zexrox/vise-forge/releases/tag/v{VERSION}"
PIN = "308d34d4ec398ffc3c9f7e6329fa7c4f1ac0998806594c7229296a4258e23680"
SIZE = 4747669
FORGE = {
    "plugins/vise-menu.asi": "3de0d73f2ad719492d2231ea414b5fae8f878810403d35077d6e6662f0247ef1",
    "plugins/vise-vfs.asi": "9184affdf4bd2584243f56e93aaedf4dea9746460cf06468f4c7e8de4d9eaa8a",
    "profiles/1.0.2.1.json": "4716aff968e8541f5920d983673c901961a6a1db96353110e928ff70d6bdfa22",
    "profiles/natives.1.0.2.1.json": "2ae5631f14f1c71ba3309ec6371226841128af288c10c6068c3819b2e24e15fd",
    "vise_core.dll": "7c41d341c95614daae4b85c40b3d7fb64c19e9fa7baa7e34300c80b0018e26ce",
    "xinput1_4.dll": "df1a2b45d6f24e0ad941d335ce9285f0763f9a6d9220a19fcdab23f2463183c4",
}
NOTICES = ("licenses/VISE.txt", "licenses/vicehook.txt", "licenses/Kerosene.txt",
           "licenses/ViseForge.txt", "licenses/DearImGui.txt", "licenses/NativePreview.txt",
           "licenses/OpenRage.txt", "licenses/ProggyClean.txt", "licenses/Runtime.txt",
           "licenses/MicrosoftSTL.txt")
VISE = "1.2.0"
VISE_ASSET = f"VISE-Runner-Bundle-{VISE}-windows-x64.zip"
VISE_URL = f"https://github.com/letilav0/VISE/releases/download/v{VISE}/{VISE_ASSET}"
VISE_PIN = "52838d2a19b1d103f64c2664189b682c08ffa82b38c23d4b4d8aa0f9e6d97ee6"
VISE_SIZE = 19201880
NEWER = {
    "plugins/vise-menu.asi": "26b18a5b927102213e28ec044816856e6d1a951aa2f92fcde96198ab1d495f3c",
    "profiles/1.0.2.1.json": "4f13109f83f8010214a173d26952297ba84e72fde2ea01d2e1ecb859873f2be4",
    "vise_core.dll": "bbb8b306ed886cd30922f2fbd83bc285bdf7997b7f33a95a947345b541e2b18e",
    "xinput1_4.dll": "becf31bd59b90ee0764557aaa37fadec53ccfe14efe8cea48cc243e7b7837d23",
    "plugins/locales/de.json": "713efb08ff039b54e177d136fb170e0e902d06c2eb1da429f889fcd8485c7f74",
    "plugins/locales/es.json": "2c74f3d44f264c105e75ca031be5257588d1826401a603da1bd6bdf0b2cb19a5",
    "plugins/locales/fr.json": "6a51088d39a5ed02d51fd2bce2de5612ba34846f3f2419361e73fd5283a1380b",
    "plugins/locales/ko-KR.json": "f1fcf4f1f645699759b65ff2b1e241f3e13b9ff852c1976f7b7c155ba5728c38",
    "plugins/locales/pt-BR.json": "84b9a11de8f146f9fdca51e776c5bf9e9d732aa093ff53de6019e0480f30a5f6",
    "plugins/locales/ru.json": "841ad2d97385af01c42a49c7ffaf82aebcedaada4058ca5f43553c0e21c47a97",
    "plugins/locales/tr.json": "41523d312c94a3b706306fab565dc0957707e35d6b6cb8e6b6cfccc48f960c4b",
    "plugins/locales/vi.json": "d5d45c5f32d2ef5f8e116582d044fdd82de46645c357e10e7d3bef220b8b0cbb",
    "plugins/locales/zh-CN.json": "33e0b5506b59f00ece71622fc23c8eed210385d837ffdc3d16569d35d56cb1fe",
    "plugins/locales/zh-TW.json": "c3541fd09e24452ab89f187eae707cdefeaea3bd628f450c6ec3a6445bfe7476",
}
COMPONENTS = {**FORGE, **NEWER}
PARTS = Path(__file__).resolve().parents[1] / "tools" / "ingame" / "ingame-parts.zip"          # exactly COMPONENTS and NOTICES
PARTS_PIN = "252a7e4226cef35127489446254501e383702eb05994084410dcf2364e33a075"
STOPPED = "Setup cancelled. Your profile is unchanged."


def set_of(listed):
    """The complete set a copy was made with: the one of today, or the one from before 0.99.0. That one drives, too, until the next start makes a new copy."""
    return next((s for s in (COMPONENTS, FORGE) if s.items() <= listed.items()), COMPONENTS)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def regular(path):
    if path.resolve() != path or path.is_symlink() or path.is_junction():
        raise ValueError("Select an ordinary local folder without links.")
    if path.exists() and not path.is_dir() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("A linked or special file cannot be used.")


def exact(path, expected):
    regular(path)
    return (path.is_file() and digest(path) == expected
            and (path.suffix.lower() not in (".dll", ".asi", ".exe") or executable_architecture(path) == "x64"))


def check_entries(z, root):
    seen = set()
    for entry in z.infolist():
        name = entry.orig_filename
        parts = name.rstrip("/").split("/")
        reserved = getattr(os.path, "isreserved", lambda p: PureWindowsPath(p).is_reserved())
        if (name != entry.filename or "\\" in name or ":" in name or parts[0] != root
                or any(p in ("", ".", "..") or p.endswith((" ", ".")) or reserved(p) for p in parts)
                or PurePosixPath(name).is_absolute() or name.casefold().rstrip("/") in seen
                or stat.S_ISLNK(entry.external_attr >> 16) or entry.external_attr & 0x400 or entry.flag_bits & 1):
            raise ValueError("Unsafe or duplicate path in the archive.")
        seen.add(name.casefold().rstrip("/"))


def _save(response, file, cancelled, limit, told=lambda done: None):
    with file.open("xb") as out:
        while chunk := response.read(256 * 1024):
            if cancelled():
                raise InterruptedError(STOPPED)
            if out.tell() + len(chunk) > limit:
                raise ValueError("Unexpected download size.")
            out.write(chunk)
            told(out.tell())


def _with_windows(file, cancelled, url, limit, told):
    """Windows knows more certificates than Python. Only this address and only https."""
    exe = Path(os.environ["SystemRoot"]) / "System32/curl.exe"
    if not exe.is_file():
        raise ValueError("Windows could not verify the download. Check date and time of this PC.")
    args = [str(exe), "-q", "--proto", "=https", "--proto-redir", "=https", "--location", "--max-redirs", "5", "--fail", "--silent",
            "--connect-timeout", "15", "--max-time", "1800", "--max-filesize", str(limit), url]
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            _save(proc.stdout, file, cancelled, limit, told)
            if proc.wait(timeout=10):
                raise ValueError("Windows could not download " + file.name + " securely. Check the connection and try again.")
        finally:
            if proc.poll() is None:
                proc.kill()


def download(url, size, pin, target, cancelled=lambda: False, told=lambda done: None):
    """One file from GitHub, whole and with exactly this fingerprint, or none."""
    regular(target.parent)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size == size and digest(target) == pin:
        return target
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        file = Path(tmp) / target.name
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                if not response.url.startswith("https://"):
                    raise ValueError("Secure download unavailable.")
                _save(response, file, cancelled, size, told)
        except (InterruptedError, urllib.error.HTTPError):
            raise                       # stopped by the person, or the page itself says no
        except (OSError, http.client.HTTPException) as exc:
            if os.name != "nt":
                raise
            file.unlink(missing_ok=True)
            try:                        # a proxy, a certificate, a filter in the network: Windows often gets through where Python doesn't
                _with_windows(file, cancelled, url, size, told)
            except ValueError:
                if isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):
                    raise
                raise exc from None     # the first one says better what is wrong
        if cancelled():
            raise InterruptedError(STOPPED)
        if file.stat().st_size != size or digest(file) != pin:
            raise ValueError("The download arrived damaged. Try again.")
        os.replace(file, target)
    return target


def fetch(cache, progress=lambda text: None, cancelled=lambda: False):
    """[the file that came with the modkit]. Without it both packages, from here if they were fetched before."""
    if PARTS.is_file() and digest(PARTS) == PARTS_PIN:
        return [PARTS]
    found = []
    for part, (url, size, pin, asset) in enumerate(((URL, SIZE, PIN, ASSET), (VISE_URL, VISE_SIZE, VISE_PIN, VISE_ASSET)), 1):
        target = cache / pin[:16] / asset
        if not (target.is_file() and target.stat().st_size == size):
            progress(f"Downloading the part that loads cars, {part} of 2 ({size / 1024**2:.1f} MB)…")
        found.append(download(url, size, pin, target, cancelled))
    return found


def extract(sources, stage):
    """What came with the modkit. Or all of Vise Forge, and then the newer parts of VISE over it."""
    if len(sources) == 1:
        return _parts(sources[0], stage)
    forge, vise = sources
    _forge(forge, stage)
    if not exact(vise, VISE_PIN):
        raise ValueError("The second package of the part that loads cars is damaged. Try again.")
    root = VISE_ASSET[:-4]
    with zipfile.ZipFile(vise) as z:
        check_entries(z, root)
        for key, expected in NEWER.items():
            item = z.getinfo(root + "/" + key)
            if item.file_size > 16 * 1024 * 1024:
                raise ValueError("Unexpected component size.")
            dest = stage / key
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.unlink(missing_ok=True)
            with z.open(item) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if not exact(dest, expected):
                raise ValueError("The second package of the part that loads cars is incompatible.")


def _parts(source, stage):
    if digest(source) != PARTS_PIN:
        raise ValueError("The part that loads cars is damaged. Install Astra XO Modkit again.")
    with zipfile.ZipFile(source) as z:
        if set(z.namelist()) != {*COMPONENTS, *NOTICES}:
            raise ValueError("The part that loads cars is damaged. Install Astra XO Modkit again.")
        for key in (*COMPONENTS, *NOTICES):
            dest = stage / key
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.unlink(missing_ok=True)
            with z.open(key) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if key in COMPONENTS and not exact(dest, COMPONENTS[key]):
                raise ValueError("The part that loads cars did not arrive whole. A virus scanner may have taken a file away.")


def _forge(source, stage):
    if not exact(source, PIN):
        raise ValueError("The first package of the part that loads cars is damaged. Try again.")
    root = ASSET[:-4]
    with zipfile.ZipFile(source) as z:
        check_entries(z, root)
        if set(z.namelist()) != {root + "/" + name for name in (*FORGE, *NOTICES, "manifest.json")}:
            raise ValueError("Unexpected contents in the first package of the part that loads cars.")
        manifest = z.getinfo(root + "/manifest.json")
        if manifest.file_size > 32768 or json.loads(z.read(manifest)) != dict(schema=1, version=VERSION, source=SOURCE, upstream=UPSTREAM, components=FORGE):
            raise ValueError("The first package of the part that loads cars has another list of files.")
        for key in (*FORGE, *NOTICES):
            item = z.getinfo(root + "/" + key)
            if item.file_size > 16 * 1024 * 1024:
                raise ValueError("Unexpected component size.")
            dest = stage / key
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.unlink(missing_ok=True)
            with z.open(item) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if key in FORGE and not exact(dest, FORGE[key]):
                raise ValueError("The first package of the part that loads cars is incompatible.")
