import os
import tempfile
from pathlib import Path


def configure_temp_dir():
    """Force Python temp files into a workspace-local directory.

    The machine this project runs on may inherit a broken TMPDIR that points to
    an inaccessible Wondershare temp folder. Streamlit uploads and pytest both
    rely on tempfile, so we normalize the temp location early.
    """
    preferred = os.environ.get("TEMP") or os.environ.get("TMP")
    base = Path(preferred) if preferred else (Path(__file__).resolve().parent / ".tmp")
    base.mkdir(exist_ok=True)

    temp_dir = str(base)
    for key in ("TMPDIR", "TEMP", "TMP"):
        os.environ[key] = temp_dir

    tempfile.tempdir = temp_dir
    return temp_dir
