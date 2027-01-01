# Vehicle Forge's setup window in the colours of Astra XO Modkit.
# Copyright (C) 2026 JazzBuzz. Part of the separate Vehicle Forge program.
# SPDX-License-Identifier: GPL-3.0-only
"""Vehicle Forge's own setup, opened on its own and in the modkit's colours.

    python run.py setup

Everything that checks, builds or writes is the engine's unchanged code, and this window around it is part of Vehicle Forge.
What only Astra XO Modkit knows (its words, its search for the game and the launchers, its repair of a step that failed) it
asks the modkit, a program of its own: python -m modkit.setup_help, one line of JSON each way (see Helper).
Exit code 0: finished, ready for the game. 3: closed before the end. Anything else: an error, printed last.
"""
import itertools
import json
import os
import queue
import subprocess
import sys
import threading
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE if (HERE / "studio").is_dir() else HERE.parents[1] / "engine"
ROOT = ENGINE.parent                    # the modkit's folder, beside Vehicle Forge's
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOST = "The part of the setup that comes from Astra XO Modkit stopped. Press “Try again”. If it comes back, close the setup and open it again from the modkit."


class HelperLostError(ValueError):
    """The modkit's helper is gone, or did not answer in time."""


class Helper:
    """The modkit's side of the setup, in its own process. Questions may be asked from several threads at once; each waits for its own answer.
    A helper that died is started again once for the next question. The window learns of one that can't come back (lost)."""

    command = None              # [program, arguments]: python -m modkit.setup_help, unless a test sets another
    quick = 30                  # seconds for a question the window waits for itself

    def __init__(self):
        self.lock, self.proc, self.numbers, self.waiting, self.lost = threading.Lock(), None, itertools.count(1), {}, None

    def _start(self):
        python = Path(sys.executable)
        python = python.with_name("python.exe") if python.name.lower() == "pythonw.exe" and python.with_name("python.exe").is_file() else python
        command = self.command or [str(python), "-X", "utf8", "-m", "modkit.setup_help"]
        self.proc = subprocess.Popen(command, cwd=str(ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None, creationflags=NO_WINDOW,
                                     text=True, encoding="utf-8", bufsize=1)
        threading.Thread(target=self._read, args=(self.proc,), name="modkit helper", daemon=True).start()

    def _read(self, proc):
        for line in proc.stdout:
            try:
                answer = json.loads(line)
            except ValueError:
                continue
            box = self.waiting.get(answer.get("id"))
            if box:
                if "say" in answer:
                    if box["say"]:
                        box["say"](answer["say"])
                else:
                    box["queue"].put(answer)
        for box in list(self.waiting.values()):          # it is gone: nobody waits for ever
            if box["proc"] is proc:
                box["queue"].put(None)

    def ask(self, what, *args, say=None, wait=None):
        """One question. say: a function that hears the helper's progress. wait: seconds at most (None for searches that take what they take)."""
        for chance in (0, 1):
            with self.lock:
                if self.proc is None or self.proc.poll() is not None:
                    self.close()
                    try:
                        self._start()
                    except OSError as exc:
                        raise HelperLostError(LOST) from exc
                number, proc = next(self.numbers), self.proc
                box = self.waiting[number] = {"queue": queue.Queue(), "say": say, "proc": proc}
                try:
                    proc.stdin.write(json.dumps({"id": number, "ask": what, "args": _plain(list(args)), "say": bool(say)}, ensure_ascii=False) + "\n")
                    proc.stdin.flush()
                except OSError:
                    box["queue"].put(None)
            try:
                answer = box["queue"].get(timeout=wait)
            except queue.Empty:
                self.close()            # stuck: a fresh one for the next question, and the window says so now
                raise HelperLostError(LOST) from None
            finally:
                self.waiting.pop(number, None)
            if answer is not None:
                break
            with self.lock:             # it was gone: once more with a fresh one, then the window says so
                if self.proc is proc:
                    self.close()
        else:
            answer = None
        if answer is None:
            raise HelperLostError(LOST)
        if "error" in answer:
            raise _error(answer)
        return _back(answer["result"])

    def close(self):
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            try:
                proc.stdin.close()
                proc.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
        if proc:
            try:
                proc.stdout.close()
            except OSError:
                pass


def _plain(value):
    if isinstance(value, Path):
        return {"__path__": str(value)}
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(v) for v in value]
    return value


def _back(value):
    if isinstance(value, dict):
        return Path(value["__path__"]) if set(value) == {"__path__"} else {k: _back(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_back(v) for v in value]
    return value


def _error(answer):
    import builtins
    kind = next((k for name in answer.get("kinds", ()) if isinstance(k := getattr(builtins, name, None), type) and issubclass(k, Exception)), ValueError)
    try:
        exc = kind(answer["error"])
    except Exception:
        exc = ValueError(answer["error"])
    for name in ("errno", "winerror"):
        if answer.get(name) is not None:
            try:
                setattr(exc, name, answer[name])
            except (AttributeError, TypeError):
                pass
    return exc


modkit = Helper()
_said = {}


def plain(text):
    """The engine's words as the modkit says them. Remembered, and the words as they are when the modkit can't be asked."""
    text = str(text)
    if text not in _said:
        try:
            _said[text] = modkit.ask("plain", text, wait=modkit.quick)
        except HelperLostError:
            lost()
            return text
    return _said[text]


def lost():
    """Tell the window, once at a time, that the modkit's side stopped. It offers to try again."""
    if modkit.lost:
        modkit.lost()


def facts():
    if not hasattr(facts, "known"):
        facts.known = modkit.ask("facts", wait=modkit.quick)
    return facts.known


def error_info(exc):
    """What the modkit's repair needs to know about an error of this window."""
    return {"type": type(exc).__name__, "kinds": [k.__name__ for k in type(exc).__mro__], "text": str(exc), "trace": "".join(traceback.format_exception(exc)),
            "errno": getattr(exc, "errno", None), "winerror": getattr(exc, "winerror", None)}


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json(path, value):
    import tempfile
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump(value, f, indent=2, ensure_ascii=False)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.remove(name)


LOOK = """
QWidget{background:#0D0820;color:#FFF5FA;font:10pt 'Segoe UI'}
QDialog,QMessageBox{background:#120A28}
QLabel,QCheckBox,QRadioButton{background:transparent}
QLabel#hero{font:700 19pt 'Segoe UI';color:#FFE7DA}
QLabel#head{font:600 12pt 'Segoe UI'}
QLabel#muted{color:#C9BCE6;font-size:10pt}
QLabel#maker{color:#A08FCB;font-size:9pt}
QLabel#hint{color:#FFC857}
QPushButton{background:#241643;border:1px solid #3E2C6A;border-radius:9px;padding:8px 14px;color:#FFF5FA}
QPushButton:hover{background:#311F5C;border-color:#6A4FA8}
QPushButton:pressed{background:#3D2873}
QPushButton:focus{border:1px solid #2BE4F0}
QPushButton:disabled{background:#1A1032;border-color:#281B48;color:#8576AC}
QPushButton#primary{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #FF4D94,stop:.6 #FF8551,stop:1 #FFB95F);color:#1B0714;font-weight:700;border:1px solid #FF8551;padding:9px 20px}
QPushButton#primary:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #FF6BA6,stop:.6 #FF9A6C,stop:1 #FFC87E)}
QPushButton#primary:focus{border:1px solid #2BE4F0}
QPushButton#primary:disabled{background:#2A1B45;border-color:#33234F;color:#9384B8}
QPushButton#more{background:transparent;border:0;color:#B79BFF;text-align:left;padding-left:0}
QPushButton#more:hover{color:#D7C7FF}
QFrame#summary{background:#1A1036;border:1px solid #33235C;border-radius:12px}
QFrame#summary QLabel{background:transparent}
QComboBox,QLineEdit,QSpinBox,QPlainTextEdit,QTextEdit,QTextBrowser{background:#0B061B;border:1px solid #3A2A63;border-radius:8px;padding:7px;selection-background-color:#7A2E6E}
QComboBox:focus,QLineEdit:focus{border:1px solid #2BE4F0}
QComboBox QAbstractItemView{background:#170C30;border:1px solid #3A2A63;selection-background-color:#4A2A68}
QProgressBar{border:0;border-radius:9px;background:#1C1138;text-align:center;color:#FFF5FA;min-height:18px}
QProgressBar::chunk{border-radius:9px;background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #D8246F,stop:1 #E8703F)}
QScrollArea{border:0;background:transparent}
QScrollBar:vertical{width:10px;background:transparent}
QScrollBar::handle:vertical{background:#43307A;min-height:28px;border-radius:5px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QToolTip{background:#170C30;color:#FFF5FA;border:1px solid #3A2A63;padding:6px}
"""
STEP = "border-radius:9px;padding:8px 0;font-weight:600;"
STEPS = (STEP + "background:#FF7A5C;color:#1B0714", STEP + "background:#20344A;color:#8AF4FB", STEP + "background:#1A1036;color:#A08FCB")     # now, done, later


READ = ("To add cars, the setup has to read a few protected files of your GTA VI: the list of its vehicles and their parts. It only reads them, and nothing leaves this PC.\n\n"
        "Choose Yes only if you have the right to do that with this copy of the game. With No the setup usually can't go on.")
BY_ITSELF = "This runs by itself and closes when it is done. It asks you one question."
WAITS = "Your turn: this step needs you. After it the setup runs on by itself."
BY_HAND = "“Runner” means a launcher like Vodka, and “Studio” means this program. Your original game files stay as they are."
GUIDE = """# How the setup works

It runs by itself, once for this PC. It asks one question: may it read your game? Press Yes, and the rest goes on alone. Your own launcher, your saves and your game stay as they are.

1. **Launcher.** It finds the program that starts your GTA VI with mods: Vodka, Tequila, LARP More Better, Jaxe, Suspect, Coroq, Kelvaroq or another one of that kind.
2. **Game files.** It finds the folder with your GTA VI, version 1.0.2.1. It is only read.
3. **Prepare.** It makes a private copy of your launcher that can load cars. That takes about half a minute and needs about 4.8 GB on the drive.
4. **Ready.** The window closes, and Astra XO Modkit goes on.

Only when it can't find your launcher or your game it waits for you: then choose the folder.

In the game press **F4** and choose Vehicle Menu, Vehicle Spawner. Your car is on the list. If you added Kerosene, F4 opens that one: Spawner, Vehicle Spawner, My Modkit Cars.

If a step fails twice, press **Copy a report** and paste it in the Astra XO Discord.
"""
TITLES = {
    "Runner not found": "No launcher here",
    "Cannot scan runner folder": "This folder can't be used",
    "Cannot add profile": "This launcher can't be used",
    "Source preparation needs attention": "The source code is missing",
    "Preparation could not finish": "The launcher could not be built",
}


def closed_pages():
    """The launchers whose source page is gone. The setup can't make a copy of them any more, unless their source is on this PC."""
    return set(modkit.ask("closed_pages"))


def terms(home):
    """(Microsoft's terms, the note that says they were accepted, what stands in it)."""
    import hashlib
    text = (ENGINE / "docs/MICROSOFT-RUNTIME.txt").read_text(encoding="utf-8-sig").strip()
    return text, home / "microsoft-runtime.json", {"sha256": hashlib.sha256(text.encode()).hexdigest(), "accepted": True}


def may_read(parent, home):
    """The only question of the whole setup. Two things that only a person can say yes to stand in it together: their game may be read, and Microsoft's terms count."""
    from PySide6.QtWidgets import QMessageBox
    text, note, accepted = terms(home)
    known = read_json(note) == accepted
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle("One question, then it runs by itself")
    box.setText(READ if known else READ + "\n\nWith Yes you also accept Microsoft's terms for the small pieces of its runtime in the in-game part. Read them under “Show Details”.")
    if not known:
        box.setDetailedText(text)
    yes = box.addButton("Yes, go on" if known else "Yes, and I accept Microsoft's terms", QMessageBox.YesRole)
    box.addButton("No", QMessageBox.NoRole)
    box.setDefaultButton(yes)
    box.exec()
    if box.clickedButton() is not yes:
        return False
    if not known:
        write_json(note, accepted)
    return True


def agreed(parent, home):
    """The files that bring cars into the game contain small parts of Microsoft's runtime. They are passed on with Microsoft's terms: once, and only a person can say yes."""
    from PySide6.QtWidgets import QMessageBox
    text, note, accepted = terms(home)
    if (read_json(note) or {}).get("sha256") == accepted["sha256"]:
        return True
    box = QMessageBox(parent)
    box.setWindowTitle("Before the first time")
    box.setText("The part that brings your cars into the game contains small pieces of Microsoft's runtime, and for those Microsoft's terms count. "
                "Read them under “Show Details”.")
    box.setDetailedText(text)
    yes = box.addButton("Accept and continue", QMessageBox.AcceptRole)
    box.addButton("Cancel", QMessageBox.RejectRole)
    box.exec()
    if box.clickedButton() is not yes:
        return False
    write_json(note, accepted)
    return True


def trouble(parent, title, text):
    """The last word about a step that failed twice. Whoever wants help gets a report to send along."""
    from PySide6.QtWidgets import QApplication, QMessageBox
    box = QMessageBox(QMessageBox.Warning, title, text, QMessageBox.Ok, parent)
    box.setInformativeText("If it comes back, press “Copy a report” and paste it in the Astra XO Discord. It says what happened. Your name is not in it.")
    copy = box.addButton("Copy a report", QMessageBox.ActionRole)
    box.exec()
    if box.clickedButton() is copy:
        try:
            QApplication.clipboard().setText(modkit.ask("report", wait=modkit.quick))
        except HelperLostError:
            QApplication.clipboard().setText(f"{title}\n{text}")
        if sys.platform == "win32":             # it has to stay there after this window is gone
            import ctypes
            ctypes.windll.ole32.OleFlushClipboard()


def build(home):
    """The window class. Made inside a function because Qt may only be loaded in this process."""
    from PySide6.QtCore import QEvent, QSignalBlocker, QTimer
    from PySide6.QtWidgets import QApplication, QComboBox, QFileDialog, QLabel, QMessageBox, QPushButton
    import resource_dialog
    import runner_setup
    import workspace_paths
    from runner_setup import RunnerSetup

    from vehicle_runtime import direct, game_environment

    def called(row):
        try:
            return tuple(modkit.ask("called", row, wait=modkit.quick))
        except HelperLostError:
            lost()
            return (Path(row["path"]).stem, "")

    def family(key):
        try:
            return modkit.ask("family", key, wait=modkit.quick)
        except HelperLostError:
            lost()
            return ""

    class Box(QMessageBox):
        """The engine's messages in plain words. Details stay as they are."""
        def setText(self, text):
            super().setText(plain(text))

        def setWindowTitle(self, title):
            super().setWindowTitle(TITLES.get(title, title))

        @staticmethod
        def warning(parent, title, text, *more):
            try:
                failed = modkit.ask("last_error", wait=modkit.quick)
            except HelperLostError:
                failed = None
            if failed and str(text).startswith(failed) and not more:           # a step that failed. The engine adds its own advice behind it, and ours says it already
                return trouble(parent, TITLES.get(title, title), failed)
            return QMessageBox.warning(parent, TITLES.get(title, title), plain(text), *more)

        @staticmethod
        def information(parent, title, text, *more):
            return QMessageBox.information(parent, TITLES.get(title, title), plain(text), *more)

        @staticmethod
        def question(parent, title, text, *more):
            if title == "Prepare modded game environment" and getattr(parent, "told", False):
                return QMessageBox.Yes          # the page has said it all, and Prepare was the answer
            if title == "Authorize local game resource processing":         # a matter of rights, so only a person can answer it
                return QMessageBox.Yes if may_read(parent, home) else QMessageBox.No
            return QMessageBox.question(parent, TITLES.get(title, title), plain(text), *more)

    class Work(resource_dialog.Work):
        """A step in the background. One that fails for a reason that often passes is cleared up after and done once more, as if somebody had pressed the button again."""

        def run(self):
            for again in (True, False):
                try:
                    self.result, self.error, self.diagnostics = self.task(), None, ""
                    return
                except Exception as exc:
                    info = error_info(exc)
                    self.diagnostics = info["trace"]
                    print(info["trace"], flush=True)
                    try:
                        if isinstance(exc, HelperLostError):
                            raise exc
                        self.error = modkit.ask("note", info)
                        if not again or not modkit.ask("passes", info):
                            return
                    except HelperLostError as gone:          # the step failed, and the modkit can't say why in its words: the engine's words and ours
                        self.error = str(gone) if exc is gone else f"{exc} {gone}"
                        return
                tell = getattr(self.parent(), "preparation_progress", None)
                if tell:
                    tell.emit(facts()["AGAIN"])
                try:
                    modkit.ask("clear")
                except HelperLostError:
                    pass

    runner_setup.QMessageBox = resource_dialog.QMessageBox = Box
    runner_setup.Work = resource_dialog.Work = Work

    def right(folder):
        try:
            return modkit.ask("right", folder, wait=modkit.quick)
        except HelperLostError:
            lost()
            return None

    def have_source(profile):
        """The source code of this launcher is on this PC from an earlier time, so a closed page is no trouble."""
        try:
            return (workspace_paths.root(home) / "RunnerSources" / profile).is_dir()
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def search(folder):
        """The launchers in a folder somebody chose: (known ones, others). The engine reads every program in there and knows only some of them by name.
        A look at the names is enough. LARP More Better can hold many thousand files, and the newest one has no larp.exe at first."""
        ask = modkit.ask
        places = [ask("program", p) for p in (folder, folder.parent) if ask("is_home", p)][:1] or ask("inside", folder, [p.name for p in folder.iterdir()])
        found, others = ([], []) if places else runner_setup.folder_candidates(folder)
        if not places and not found:
            places = list(dict.fromkeys(ask("program", p) for p in (ask("home", o) for o in others) if p)) or ([] if others else ask("below", [folder]))
        for place in places:
            ask("add", place)
        return found, places or others

    lines = {"host": "Your launcher is ready", "environment": "The game files are ready"}

    class Window(RunnerSetup):
        """The usual way: the person's own launcher gets a private copy that takes cars (vehicle_runtime/direct.py). Nothing is built, no tool is needed.
        Who can't go that way gets LARP More Better 0.8.1. Building a launcher from its source is still there: for games on a drive
        without hard links, and for whoever picks a version by hand under Advanced options."""
        closed = frozenset()        # launchers whose source page is gone
        ours = own = False          # the version was chosen by us, or by hand
        saves = None                # the folder of a newer LARP More Better, whose saves the fetched one uses
        looking = None              # the search for GTA VI while it runs
        games = ()                  # what it found, the best guess first
        chosen = wrong = ""         # the folder somebody pointed at, and one that had no game in it
        found = told = False        # the folder of the game was found by itself. The page says what gets copied, so nobody is asked a second time
        asking = False              # somebody is choosing a folder right now
        alone = None                # the clock that presses the buttons while the setup runs by itself
        tried = False               # it began to prepare once. When that ends without success, a person has to look

        def __init__(self, host):
            super().__init__(host, home)
            self.setWindowTitle(facts()["NAME"] + ", game setup")
            self.setStyleSheet("")
            self.maker = QLabel(BY_HAND)
            self.maker.setWordWrap(True)
            self.maker.setObjectName("maker")
            self.layout().insertWidget(1, self.maker)
            self.storage = QPushButton("Keep the big files on another drive…")
            self.storage.setObjectName("more")
            self.storage.setAutoDefault(False)
            self.storage.clicked.connect(self.choose_storage)
            body = self.scroll.widget().layout()
            body.insertWidget(body.indexOf(self.more), self.storage)
            self.larp = QPushButton(f"Get {facts()['LAUNCHER']} 0.8.1 for me ({facts()['SIZE'] // 1_000_000} MB)")
            self.larp.setAutoDefault(False)
            self.larp.clicked.connect(self.get_larp)
            body.insertWidget(body.indexOf(self.storage), self.larp)
            self.version_row = [self.picker.layout().itemAtPosition(1, 0).widget(), self.version]
            self.resize(720, 460)
            self.render()
            self.fit()
            self.pages = resource_dialog.Work(self, closed_pages)
            self.pages.finished.connect(self.heard)
            self.pages.start()
            if self.data_error:
                self.look_for_game()

        # ---- by itself

        def exec(self):
            """The setup runs by itself. Where only a person can go on it says so and waits, and then it runs on. Who takes another way goes on by hand."""
            if self.page != runner_setup.READY:         # somebody who opens a finished setup wants to look or to change something
                self.maker.setText(BY_ITSELF)
                self.alone = QTimer(self)
                self.alone.setInterval(350)
                self.alone.timeout.connect(self.go_on)
                self.alone.start()
                QApplication.instance().installEventFilter(self)
            return super().exec()

        def by_hand(self):
            """From here on a person goes on."""
            if self.alone:
                self.alone.stop()
                self.alone = None
                self.maker.setText(BY_HAND)
                QApplication.instance().removeEventFilter(self)

        def eventFilter(self, thing, event):
            if self.alone and event.type() in (QEvent.MouseButtonPress, QEvent.KeyPress) and isinstance(thing, (QPushButton, QComboBox)) and thing.window() is self:
                if thing not in (self.next, self.finish, self.larp, self.browse, self.resource_choose) and (isinstance(thing, QComboBox) or thing.text() not in ("Quick Start Guide", "Rescan")):
                    self.by_hand()
            return False

        def go_on(self):
            """Press the next button, unless something is still running or somebody is asked something."""
            if not self.alone or self.worker is not None or self.asking or not self.pages.isFinished() or QApplication.activeModalWidget() not in (None, self) or getattr(self, "watch", None) and self.watch.isActive():
                return
            row, waits = self.rows.get(self.key), False
            if self.page == runner_setup.SELECT:
                if row and (row["abi"] or self.easy()):
                    self.advance()
                else:
                    waits = True                # no launcher, or one that can't take cars: what to take instead is for the person to say
            elif self.page == runner_setup.DATA:
                if self.looking is None:
                    before = self.requested_folder
                    self.pass_by()
                    waits = self.page == runner_setup.DATA and self.worker is None and self.requested_folder == before      # not found, its drive is not there, or the answer was No
            elif self.page == runner_setup.PREPARE:
                if self.environment_error or self.tried and not self.preparation_chain:
                    waits = True                # it failed, and the window says why
                elif not self.preparation_chain:
                    self.tried = True
                    self.advance()
            else:
                self.by_hand()
                self.manage("finish")
                return
            self.maker.setText(WAITS if waits else BY_ITSELF)

        def heard(self):
            """Which source pages are closed is known a moment after the window opened."""
            self.closed = self.closed if self.pages.error else self.pages.result
            with QSignalBlocker(self.version):
                for i in range(self.version.count()):
                    key = self.version.itemData(i)
                    if family(key) in self.closed and not have_source(key):
                        self.version.setItemText(i, self.version.itemText(i) + " · source page closed")
            if self.page == runner_setup.SELECT and self.worker is None:
                self.render()

        # ---- which way

        def stock(self):
            """The launcher on the page, if it can take cars as it is."""
            row = self.rows.get(self.key)
            return Path(row["path"]) if row and not row["abi"] and direct.suits(row["path"]) else None

        def links(self):
            """Can the game's drive hold the private view of the game? It needs hard links, so exFAT can't."""
            return not self.folder or not runner_setup.deployment_error(self.folder)

        def easy(self):
            return not self.own and self.links() and self.stock() is not None

        def newer(self):
            """The folder of the LARP More Better on the page, when it is one that can't take cars itself. 0.8.1 plays with its saves then."""
            row = self.rows.get(self.key)
            folder = modkit.ask("home", row["path"], wait=modkit.quick) if row and not row["abi"] and self.stock() is None else None
            return folder

        def suggest(self):
            """The version to begin with when a launcher has to be built from its source after all. Only LARP More Better's page is still open."""
            if self.page != runner_setup.SELECT or self.own:
                return
            if self.ours:
                self.ours, self.manual = False, None
            row = self.rows.get(self.key)
            if self.manual or not row or row["abi"] or self.easy() or facts()['LAUNCHER'] in self.closed:
                return
            self.ours, self.manual = True, facts()['FIT']

        def says(self):
            """What happens with the launcher that is chosen, in one or two sentences."""
            row = self.rows.get(self.key)
            if not row:
                return f"No launcher was found. Choose the folder of yours, or take {facts()['LAUNCHER']} 0.8.1 from its makers' page. It has saves of its own."
            name = " ".join(filter(None, (called(row)))) or "This launcher"
            if self.easy():
                tried = "" if row["sha256"] in direct.DRIVEN else f" Nobody has told me yet how cars drive with this version. If the game doesn't start, come back here and take {facts()['LAUNCHER']} 0.8.1."
                return f"{name} can take your cars. The setup makes a private copy of it and adds the in-game menu. You need no other tools, your saves go on, and your own launcher stays as it is.{tried}"
            if not self.links():
                return f"Your game lies on a drive that isn't NTFS. There the cars need a launcher built from its source, and that takes a few free tools. The setup chooses {facts()['LAUNCHER']} 0.8.1 for it."
            if self.newer():
                return f"{name} isn't prepared yet. Open it and press Prepare to Play, then open this setup again: your cars go right into it. You don't want to wait? Press Continue: the setup gets version 0.8.1 of it ({facts()['SIZE'] // 1_000_000} MB, from its makers' page), and your cars drive in that one, with your own saves. Yours stays as it is."
            return f"{name} can't take cars yet. Press Continue: the setup gets {facts()['LAUNCHER']} 0.8.1 for them ({facts()['SIZE'] // 1_000_000} MB, from its makers' page), with saves of its own. Yours stays as it is."

        # ---- LARP More Better, for whoever needs it

        def get_larp(self):
            self.set_busy(f"Getting {facts()['LAUNCHER']} 0.8.1…")
            self.saves = self.newer()
            self.worker = resource_dialog.Work(self, lambda: modkit.ask("get", workspace_paths.root(home), say=self.preparation_progress.emit))
            self.worker.finished.connect(self.larp_there)
            self.worker.start()

        def larp_there(self):
            work, self.worker = self.worker, None
            work.deleteLater()
            self.set_busy("")
            if work.error:
                Box.warning(self, f"{facts()['LAUNCHER']} could not be loaded", work.error)
                return
            self.manual, self.own, self.ours = None, False, False
            self.select(modkit.ask("add", modkit.ask("program", work.result)))
            self.goto(runner_setup.DATA)
            self.pass_by()

        def advance(self):
            row = self.rows.get(self.key)
            if self.page == runner_setup.SELECT and row and not row["abi"] and not self.own and self.links() and self.stock() is None:
                self.get_larp()
                return
            if self.page == runner_setup.DATA and self.no_game():
                self.choose_original()          # to try the same folder once more would not help
                return
            before = self.page
            super().advance()
            if before == runner_setup.SELECT and self.page == runner_setup.DATA:
                self.pass_by()

        # ---- the folder of the game

        def look_for_game(self):
            """Nobody should have to search for a folder. The launchers know it, and otherwise the drives are looked through."""
            row = self.rows.get(self.key)
            first = [Path(row.get("original") or row["path"])] if row else []
            self.looking = resource_dialog.Work(self, lambda: modkit.ask("find", first))
            self.looking.finished.connect(self.looked)
            self.looking.start()

        def looked(self):
            work, self.looking = self.looking, None
            self.games = () if work.error else tuple(work.result)
            if self.worker is None:
                self.render()
                if self.page == runner_setup.DATA:
                    self.pass_by()

        def away(self):
            """The drive with the game is not connected. Then no other copy of it is taken without a word."""
            return bool(self.folder) and not Path(Path(self.folder).anchor).exists()

        def no_game(self):
            """Somebody chose a folder without a whole GTA VI in it, and the setup knows no better one."""
            return bool(self.data_error and self.requested_folder) and right(self.requested_folder) != 0

        def goto(self, page):
            super().goto(page)
            if page == runner_setup.PREPARE and self.worker is None:
                self.show_operation("Ready to prepare.")
            if page == runner_setup.DATA:
                self.pass_by(on=False)

        def pass_by(self, on=True):
            """On the page about the game: take the folder that was found. on: go on by itself when there is nothing to do here."""
            if self.page != runner_setup.DATA or self.worker is not None or self.asking:
                return
            if self.data_error and self.games and not self.requested_folder and not self.away():
                self.found = True
                self.prepare_original(str(self.games[0]))
            elif on and not self.data_error and not self.environment_error and self.links():
                self.goto(runner_setup.PREPARE)

        def choose_original(self):
            self.asking = True
            try:
                folder = QFileDialog.getExistingDirectory(self, "Choose the folder of GTA VI", self.requested_folder or self.folder or str(Path.home()))
            finally:
                self.asking = False
            if folder:
                self.found, self.wrong = False, ""
                self.prepare_original(folder)
            else:
                self.pass_by()          # the search may have found it meanwhile

        def prepare_original(self, folder, *, manual=None):
            """Any folder will do that has the game in it, or that lies in the game. The engine gets the right one."""
            if manual or right(folder) == 0:
                super().prepare_original(folder, manual=manual)
                return
            self.chosen = folder
            self.set_busy("Looking for GTA VI in this folder…")
            self.worker = resource_dialog.Work(self, lambda: modkit.ask("within", folder))
            self.worker.finished.connect(self.place_known)
            self.worker.start()

        def place_known(self):
            work, self.worker = self.worker, None
            work.deleteLater()
            self.set_busy("")
            place = None if work.error else work.result
            if place or self.data_error and not (self.games or self.looking) or self.away():
                super().prepare_original(str(place or self.chosen))
                return
            self.requested_folder, self.wrong = "", self.chosen          # nothing in there, but the setup knows a better one, or will in a moment
            self.render()
            self.pass_by(on=False)

        def original_prepared(self):
            super().original_prepared()
            if self.page == runner_setup.DATA and not self.data_error:
                self.pass_by(on=self.found)

        def game_page(self):
            place = self.requested_folder or self.folder
            self.summary([("GTA VI", place or ("Looking for it…" if self.looking else "Not found yet")),
                          ("A copy of one file", "Is made in the next step" if not self.rows.get(self.key) or self.task != "ready" else "Ready")])
            wrong_place = self.no_game()
            self.resource_manual.setVisible(bool(self.requested_folder and self.data_error) and not wrong_place)
            self.resource_details.setVisible(bool(self.resource_notes) and not wrong_place)
            self.resource_choose.setVisible(bool(place) and not wrong_place)
            self.resource_choose.setText("Take another folder…")
            wrong = f"There is no GTA VI in {self.wrong}. " if self.wrong else ""
            if not self.data_error:
                self.hint.setText(wrong + ("The setup found this one, and it is ready. " if wrong else "Your GTA VI is ready. ") + "Your own files stay as they are.")
                return
            if self.away():
                self.hint.setText(f"The drive {Path(self.folder).drive} with your GTA VI is not connected. Connect it and open the setup again, or choose another folder.")
            elif self.looking and not place:
                self.hint.setText(wrong + "The setup looks for your GTA VI on all drives. That takes a few seconds." + ("" if wrong else " You can also choose the folder yourself."))
            elif not place:
                self.hint.setText("Your GTA VI was not found by itself. Choose its folder, the one with game_scarlett_master.exe and levels.rpf in it. A folder above it will do, too.")
            elif wrong_place:
                self.hint.setText("Choose the folder with game_scarlett_master.exe and levels.rpf in it. A folder above it will do, too.")
            else:
                self.hint.setText("The setup reads a few files of your GTA VI. Your own files stay as they are.")
            if not self.requested_folder or wrong_place:
                self.next.setText("Choose the folder of GTA VI…")
            if not place or wrong_place:
                self.resource_status.setText("")

        # ---- making the copy

        def prepare_source(self):
            stock = self.stock()
            if not self.easy():
                super().prepare_source()
            elif agreed(self, home):
                self.set_busy("Making a private copy of your launcher…")
                name, version = called(self.rows[self.key])
                saves = self.saves if self.saves and modkit.ask("home", stock, wait=modkit.quick) == modkit.ask("fetched", workspace_paths.root(home), wait=modkit.quick) else None

                def make():
                    if saves:
                        modkit.ask("save_copy", saves, say=self.preparation_progress.emit)
                    key = direct.use(direct.current(stock, saves) or direct.prepare(stock, self.preparation_progress.emit, name=name, version=version, saves=saves))
                    runner_setup.runners.rename(key, f"{name} {version}".strip())
                    return key
                self.worker = resource_dialog.Work(self, make)
                self.worker.finished.connect(self.copy_made)
                self.worker.start()

        def copy_made(self):
            work, self.worker = self.worker, None
            work.deleteLater()
            self.set_busy("")
            if work.error:
                self.preparation_chain = False
                Box.warning(self, "Your launcher could not be prepared", work.error)
                self.render()
                return
            self.complete("sources", "tools", "components", "host", "pair")
            self.manual, self.own, self.ours = None, False, False
            self.select(work.result)
            self.goto(runner_setup.PREPARE if not self.ready else runner_setup.READY)
            self.continue_preparation("source")

        def update_progress(self):
            super().update_progress()
            self.completed.setText(" · ".join(text for key, text in lines.items() if key in self.completed_tasks))

        # ---- choosing by hand

        def select(self, key, prefer=False):
            for known in runner_setup.runners.profiles():           # a view that is gone, or one of a folder the game has left, is made again like a new one
                if not game_environment.mend(known):
                    game_environment.release(home, known)
            super().select(key, prefer)
            for i in range(self.combo.count()):
                row = self.rows.get(self.combo.itemData(i))
                if row:
                    self.combo.setItemText(i, " ".join(filter(None, called(row))) + (", ready for cars" if row["abi"] else ""))

        def choose_version(self):
            self.own, self.ours = True, False
            super().choose_version()

        def accept_detected(self):
            self.own, self.ours, self.manual = False, False, None
            self.render()

        def rescan(self):
            self.set_busy("Searching for existing runner installations…")
            self.worker = resource_dialog.Work(self, lambda: (runner_setup.runners.detect(auto_select=False), modkit.ask("join", True)))
            self.worker.finished.connect(self.rescan_finished)
            self.worker.start()

        def browse_folder(self):
            self.asking = True
            try:
                folder = QFileDialog.getExistingDirectory(self, "Choose the folder of your launcher")
            finally:
                self.asking = False
            if folder:
                self.set_busy("Searching the selected folder for compatible runners…")
                self.worker = resource_dialog.Work(self, lambda: search(Path(folder)))
                self.worker.finished.connect(lambda: self.folder_scanned(folder))
                self.worker.start()

        def offer(self):
            """LARP City works only where it was prepared long ago. The engine offers it to everybody, and then always says no."""
            at, there = self.version.findData("larp-city"), any(r["profile_id"] == "larp-city" for r in self.rows.values())
            with QSignalBlocker(self.version):
                if at >= 0 and not there:
                    self.version.removeItem(at)
                    if self.manual == "larp-city":
                        self.manual = None          # chosen once, in here or in Vehicle Forge. The version that was recognised counts again
                elif there and at < 0:
                    self.version.addItem("LARP City", "larp-city")

        def render(self, *_):
            self.offer()
            self.suggest()
            super().render()
            for i, label in enumerate(self.steps):
                label.setStyleSheet(STEPS[0 if i == self.page else 1 if i < self.page else 2])
            for label in (self.warning, self.resource_status):
                label.setText(plain(label.text()))
            if not hasattr(self, "version_row"):
                return                                       # still inside the engine's own beginning
            row = self.rows.get(self.key)
            select, prepare = self.page == runner_setup.SELECT, self.page == runner_setup.PREPARE
            self.told = False
            if self.page == runner_setup.DATA:
                self.game_page()
            if row and row.get("direct") and self.task == "source":
                # The engine wants another kind of copy when the game lies on another drive. This one has its view of the game right beside the game.
                self.environment_error, self.needs_overlay, self.task = runner_setup.deployment_error(self.folder), False, "bind"
                if prepare:
                    self.warning.setText(plain(self.environment_error))
                    self.next.setEnabled(not self.environment_error)
            for part in self.version_row:
                part.setVisible(select and (self.own or not self.advanced.isHidden()))
            self.storage.setVisible(self.page in (runner_setup.DATA, runner_setup.PREPARE))
            self.larp.setVisible(select and not (row and (row["abi"] or row["profile_id"] == facts()['FIT'] or self.stock() is None)))
            if select and not self.own and not (row and row["abi"]):
                self.warning.setText(self.says())
                self.warning.show()
                self.accept_version.hide()
            if prepare and (self.easy() or row and row.get("direct")):
                made = bool(row["abi"])
                self.summary([("Your launcher", " ".join(filter(None, called(row)))), ("Its private copy", "Ready" if made else "Not made yet"),
                              ("The copy of the game file", "Ready" if self.task == "ready" else "Not made yet")])
                if made and self.task == "bind" and not self.environment_error:
                    self.warning.setText("One more step: a private copy of one game file, about 4.8 GB. Your game folder stays as it is.")
                    self.warning.show()
                self.told = not self.environment_error
            if prepare and self.task == "source" and not self.environment_error:
                if self.easy():
                    self.warning.setText(f"This makes a private copy of {' '.join(filter(None, called(row)))} with the in-game menu, and one of a single game file, about 4.8 GB. It takes a minute or two. Your own launcher and your game stay as they are.")
                else:
                    _, _, number = runner_setup.RUNNER_PROFILES[self.version.currentData()]
                    self.warning.setText(f"This makes {family(self.version.currentData())} {number.split(' ')[0]} for your cars, from its source code. The first time takes a while.")
                self.warning.show()

        def choose_storage(self):
            """The engine needs about 4.5 GB for its private copy and a few more to build. Any drive will do."""
            import workspace_paths
            import workspace_storage
            from workspace import workspace_choice
            now = workspace_paths.location(home)
            picked = QFileDialog.getExistingDirectory(self, "Choose where cars, builds and the game copy are kept", str(now))
            if not picked:
                return
            target = Path(picked).resolve()             # where it really lies, when it is a link or a drive somebody made with subst
            try:
                if target == Path(target.anchor) or target.is_dir() and any(target.iterdir()) and not (target / "Builds").is_dir():
                    target = target / "VehicleForge"
                if target == now:
                    return
                kind, _ = workspace_storage.destination(home, target, workspace_paths.state(home))
                mode = workspace_choice(self, target, kind == "open")
                if mode:
                    workspace_storage.activate(home, target, action=mode)
                    self.refresh_status()
            except (OSError, ValueError, KeyError, TypeError) as exc:
                QMessageBox.warning(self, "This folder can't be used", workspace_storage.message(exc))

    return Window


def host_for(home):
    """The three things the setup asks its parent window for."""
    from PySide6.QtWidgets import QWidget
    from vehicle_runtime import runners

    class Host(QWidget):
        def __init__(self):
            super().__init__()
            try:
                runners.detect()
            except (OSError, ValueError, KeyError):
                pass
            asked = os.environ.get("ASTRAXO_LAUNCHER", "")          # "Set up" beside one launcher on the page
            self.runner_key = asked if asked in runners.profiles() else runners.active()

        def guide(self):
            from PySide6.QtWidgets import QDialog, QPushButton, QTextBrowser, QVBoxLayout
            box, page, close = QDialog(self), QTextBrowser(), QPushButton("Close")
            box.setWindowTitle("How the setup works")
            page.setMarkdown(GUIDE)
            close.clicked.connect(box.accept)
            layout = QVBoxLayout(box)
            layout.addWidget(page)
            layout.addWidget(close)
            box.resize(640, 520)
            box.exec()

    return Host()


def ask_again(window):
    """The person's answer: True to try again, False to close the setup."""
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(QMessageBox.Warning, "The setup lost a part", LOST, QMessageBox.NoButton, window)
    again = box.addButton("Try again", QMessageBox.AcceptRole)
    box.addButton("Close the setup", QMessageBox.RejectRole)
    box.exec()
    return box.clickedButton() is again


def offer_again(window):
    """The modkit's side stopped: say so in plain words, and try again or close. Never two of these at once, never waiting for ever."""
    from PySide6.QtCore import QTimer
    if getattr(offer_again, "open", False):
        return
    offer_again.open = True
    try:
        if not ask_again(window):
            window.reject()
            return
        modkit.close()
        _said.clear()
        try:
            modkit.ask("facts", wait=modkit.quick)
        except HelperLostError:
            QTimer.singleShot(0, lambda: offer_again(window))           # still gone: say it once more
            return
        window.render()
    finally:
        offer_again.open = False


def main():
    # Everything downloaded here is public. For a closed page Git would ask people to sign in, which can't help.
    os.environ.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    import project
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AstraXO.Modkit.Setup")
    app = QApplication(sys.argv[:1])
    app.setApplicationName(facts()["NAME"])
    app.setStyle("Fusion")
    app.setStyleSheet(LOOK)
    app.setWindowIcon(QIcon(facts()["ICON"]))
    home = project.HOME
    home.mkdir(parents=True, exist_ok=True)
    modkit.ask("patience", 15, wait=modkit.quick)          # somebody pressed Rescan and sees that it searches
    window = build(home)(host_for(home))
    modkit.lost = lambda: QTimer.singleShot(0, lambda: offer_again(window))
    # Lifted through Windows, because changing Qt's own "stay on top" would hide the window, and that ends it.
    modkit.ask("dark_bar", int(window.winId()), wait=modkit.quick)
    handle = int(window.winId())

    def lift():
        """Beside the window, never in it: Windows tells the window before the helper gets its answer. Asked from here the two waited for each other, and for 30 seconds nobody could click."""
        try:
            modkit.ask("bring_up", handle, True, wait=modkit.quick)
        except ValueError:
            pass                # it opens all the same
    QTimer.singleShot(0, lambda: threading.Thread(target=lift, name="to the front", daemon=True).start())
    if window.exec() and window.key:
        project.save(home / "active-runner.json", dict(profile=window.key, target=window.manual))
        return 0 if window.result() == 2 else 3
    return 3


def run():
    """run.py setup comes here, with the engine's search path set."""
    try:
        done = main()
    except BaseException:
        traceback.print_exc()
        done = 1
    modkit.close()
    for stream in (sys.stdout, sys.stderr):
        if stream:
            stream.flush()
    os._exit(done)        # Qt and Python can trip over each other while both tidy up, so leave at once
