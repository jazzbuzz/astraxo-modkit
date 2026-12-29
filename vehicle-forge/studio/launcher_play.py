"""Isolated, headless Play command for a reviewed Vehicle Forge launcher link."""
import base64
import ctypes
from pathlib import Path
import sys

if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Native runner operations require Windows.")
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import project
        from vehicle_runtime.launcher_link import play
        options = [base64.b64decode(arg[1:], validate=True).decode("utf8") for arg in sys.argv[3:]]
        raise SystemExit(play(*sys.argv[1:3], *options))
    except Exception as exc:
        text, title = str(exc) + "\nCheck the workspace and runner in Studio.", "Vehicle Forge"
        try:        # Astra XO Modkit says it in plain words, as a program of its own beside this one
            import subprocess
            root = Path(__file__).resolve().parents[2]
            if (root / "modkit").is_dir():
                said = subprocess.run([sys.executable, "-X", "utf8", "-m", "modkit.words", str(exc)], cwd=str(root), capture_output=True, text=True, encoding="utf-8",
                                      timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if not said.returncode and said.stdout.strip():
                    text, title = said.stdout.strip(), "Astra XO Modkit"
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        ctypes.windll.user32.MessageBoxW(None, text, title, 16)
        raise SystemExit(1)
