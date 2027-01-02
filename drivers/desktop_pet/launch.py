"""Entry point for the checked runtime. The embedded Python ignores PYTHONPATH."""
from pathlib import Path
import os
import runpy
import sys


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root))
    if "--login" in sys.argv:
        sys.argv.remove("--login")
        control = Path(sys.argv[sys.argv.index("--studio-control") + 1])
        if not control.is_dir() or not (control / 'options.json').is_file():
            raise SystemExit("Missing pet profile")
        os.environ["LIVE2D_DATA_DIR"] = str(control)
        # At logon no Studio process is required. Never consume old actions.
        for name in ("stop", "action.json", "mouth.json", "watch"):
            (control / name).unlink(missing_ok=True)
    runpy.run_module("drivers.desktop_pet.native_window", run_name="__main__")
