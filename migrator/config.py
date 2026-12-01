"""Where to find external tools. Values come from the environment or a local .env file."""
import os
import shutil

from dotenv import find_dotenv, load_dotenv


def octave_bin() -> str:
    """Path to the Octave executable: $OCTAVE_BIN, else `octave` on PATH."""
    load_dotenv(find_dotenv(usecwd=True))
    path = os.environ.get("OCTAVE_BIN") or shutil.which("octave")
    if not path:
        raise RuntimeError("Octave not found: set OCTAVE_BIN")
    return path
