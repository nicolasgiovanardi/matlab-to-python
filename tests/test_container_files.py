"""The container and Space configuration (spec §5: HF Spaces, Docker Space, Octave via apt)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(name):
    return (ROOT / name).read_text()


def test_dockerfile_installs_octave_and_seccomp():
    d = read("Dockerfile")
    assert re.search(r"apt-get install[^\n]*\boctave\b", d) and "libseccomp2" in d


def test_dockerfile_runs_sandboxed_as_uid_1000_on_port_7860():
    d = read("Dockerfile")
    assert "MM_REQUIRE_SANDBOX=1" in d and "MM_HOST=0.0.0.0" in d and "MM_PORT=7860" in d
    assert re.search(r"useradd[^\n]*-u 1000", d) and re.search(r"^USER user", d, re.M)


def test_dockerfile_starts_the_app_directly():
    # Exec form: Python is PID 1, so no shell process holds the environment (with the API key)
    # in a readable /proc/<pid>/environ.
    cmd = [l for l in read("Dockerfile").splitlines() if l.startswith("CMD")]
    assert cmd and cmd[-1].startswith('CMD ["python", "-m", "app"') and "app/recordings" in cmd[-1]


def test_dockerignore_keeps_secrets_and_local_state_out():
    ignored = set(read(".dockerignore").split())
    assert {".env*", ".venv", "results", ".octave-tracking", ".superpowers", "__pycache__"} <= ignored
