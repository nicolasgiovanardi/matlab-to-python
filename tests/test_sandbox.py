"""The sandbox around untrusted child processes (spec §7.7).

Every test runs real children through run_python / run_octave: the point is what a hostile
program can and cannot do, not how the filter is built.
"""
import os
import subprocess
import sys
import textwrap

import pytest

from migrator import run, sandbox
from migrator.run import run_octave, run_python

needs_sandbox = pytest.mark.skipif(not sandbox.available(), reason="libseccomp not available")


def failed_with(res, *words):
    text = f"{res.error}\n{res.traceback}".lower()
    return not res.ok and all(w.lower() in text for w in words)


@needs_sandbox
def test_python_child_cannot_open_network_socket():
    res = run_python("import socket\ns = socket.socket()\n")
    assert failed_with(res, "permission")


@needs_sandbox
def test_python_child_cannot_spawn_processes():
    res = run_python("import subprocess\nsubprocess.run(['true'])\n")
    assert not res.ok
    res = run_python("import os\nrc = os.system('true')\n")
    assert not res.ok or res.variables["rc"] != 0


@needs_sandbox
def test_python_child_cannot_signal_other_processes():
    res = run_python("import os\nos.kill(os.getppid(), 0)\n")
    assert failed_with(res, "permission")
    assert run_python("import os, signal\nos.kill(os.getpid(), 0)\nok = 1\n").ok   # itself is fine


@needs_sandbox
def test_child_cannot_read_non_dumpable_parent_environ():
    helper = textwrap.dedent("""
        import sys
        from migrator import sandbox
        from migrator.run import run_python
        sandbox.make_parent_private()
        code = "import os\\ntry:\\n    data = open(f'/proc/{os.getppid()}/environ', 'rb').read().decode('latin1')\\nexcept OSError as e:\\n    data = 'denied'\\n"
        res = run_python(code)
        print("LEAK" if res.ok and "sk-fake-secret" in res.variables["data"] else "SAFE", res.ok)
    """)
    env = dict(os.environ, MISTRAL_API_KEY="sk-fake-secret", PYTHONPATH=os.getcwd())
    out = subprocess.run([sys.executable, "-c", helper], env=env, capture_output=True, text=True, timeout=60)
    assert "SAFE" in out.stdout, out.stdout + out.stderr


@needs_sandbox
def test_cpu_limit_kills_busy_loop():
    res = run_python("while True:\n    pass\n", timeout=30)
    assert not res.ok and res.elapsed < 20 and "cpu" in (res.error or "").lower()


@needs_sandbox
def test_numpy_scipy_still_work_under_sandbox():
    src = ("import numpy as np\nimport scipy.signal\nimport threading\n"
           "y = scipy.signal.lfilter([1.0], [1.0, -0.5], np.ones(4))\n"
           "t = threading.Thread(target=lambda: None)\nt.start()\nt.join()\n")
    res = run_python(src)
    assert res.ok, res.traceback
    assert res.variables["y"][-1] == pytest.approx(1.875)


@needs_sandbox
@pytest.mark.octave
def test_octave_still_runs_under_sandbox():
    res = run_octave("y = filter(1, [1 -0.5], ones(1,4));\nF = abs(fft([1 2 3 4]));")
    assert res.ok, res.error
    assert res.variables["y"][-1] == pytest.approx(1.875)


@needs_sandbox
@pytest.mark.octave
def test_octave_child_is_filtered_too():
    # Octave's own process gets the same no-signals rule: it cannot signal its parent.
    res = run_octave("[err, msg] = kill(getppid(), 0);\nr = err;")
    assert not res.ok or res.variables["r"] != 0


def test_required_sandbox_fails_closed(monkeypatch):
    monkeypatch.setattr(sandbox, "available", lambda: False)
    monkeypatch.setenv("MM_REQUIRE_SANDBOX", "1")
    res = run_python("x = 1\n")
    assert not res.ok and "sandbox" in res.error.lower()
    res = run_octave("x = 1;")
    assert not res.ok and "sandbox" in res.error.lower()


# --- Final review (phases 3-4): attacks the first filter missed --------------------------------

LIBC = "import ctypes, os\nlibc = ctypes.CDLL(None, use_errno=True)\n"


@needs_sandbox
@pytest.mark.octave
def test_review_octave_cannot_run_shell_commands():
    # Seen in review: builtin('system', ...) and popen gave a shell inside the container.
    res = run_octave("[s, o] = system('echo hi');\nr = s;")
    assert not res.ok or res.variables["r"] != 0
    res = run_octave("[s, o] = builtin('system', 'echo hi');\nr = s;")
    assert not res.ok or res.variables["r"] != 0


@needs_sandbox
def test_review_python_child_cannot_sigqueue_other_processes():
    res = run_python(LIBC + "rc = libc.sigqueue(os.getppid(), 0, 0)\n")
    assert res.ok and res.variables["rc"] == -1


@needs_sandbox
def test_review_python_child_cannot_change_other_processes_limits_or_priority():
    src = LIBC + ("old = (ctypes.c_uint64 * 2)()\n"
                  "rc1 = libc.prlimit(os.getppid(), 7, None, old)\n"
                  "rc2 = libc.setpriority(0, os.getppid(), 10)\n"
                  "rc3 = libc.prlimit(0, 7, None, old)\n")   # its own limits stay readable
    res = run_python(src)
    assert res.ok and res.variables["rc1"] == -1 and res.variables["rc2"] == -1
    assert res.variables["rc3"] == 0


@needs_sandbox
def test_review_io_uring_and_new_sessions_are_denied():
    res = run_python(LIBC + "rc1 = libc.syscall(425, 4, ctypes.create_string_buffer(120))\n"
                            "rc2 = libc.setsid()\nrc3 = libc.setpgid(0, 0)\n")
    assert res.ok and res.variables["rc1"] == -1 and res.variables["rc2"] == -1
    assert res.variables["rc3"] == -1
