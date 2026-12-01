"""Seccomp sandbox for untrusted child processes (spec §7.7).

Why it is built this way:

* **What it protects.** The code under test is untrusted: the user's MATLAB, and Python written
  by a model that a MATLAB comment could try to manipulate. On a public Space the dangerous
  things are the network (exfiltrating data, attacking others), other processes (killing the
  server, reading its memory), and spawning programs. A seccomp filter removes those system
  calls from the child. It needs no root and no container features, which matters on Hugging
  Face Spaces, where the app runs as an ordinary user without namespaces.
* **What it does not protect, and what covers it instead.** Seccomp cannot filter file reads by
  path. The secret that matters (the API key) lives in the server's environment; the server
  makes itself non-dumpable (``make_parent_private``), which makes ``/proc/<pid>/environ`` and
  its memory unreadable to other processes of the same user. Children get a minimal
  environment without the key. Files on disk are the container's code only (no ``.env`` there).
* **Deny-list, not allow-list.** NumPy, SciPy and Octave use a long and version-dependent list of
  system calls; an allow-list would break them in ways the tests can't foresee. The deny-list
  targets the capabilities above and is checked by tests that try each attack.
* **Self-contained.** The child receives this file's source on its command line (``python -c``)
  and installs the filter itself: the Python runner before any user code, the Octave launcher
  before it ``exec``s Octave. It is never written into the run directory, which other runs of the
  same user could overwrite. Installing the filter from ``preexec_fn`` would call into
  libseccomp after ``fork`` in a multi-threaded server, which can deadlock, so it uses only
  ``ctypes`` and ``os``.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import errno
import os
import sys

SCMP_ACT_ALLOW = 0x7FFF0000
_CMP_NE, _CMP_MASKED_EQ = 1, 7
CLONE_THREAD = 0x00010000
PR_SET_DUMPABLE = 4


class SandboxError(RuntimeError):
    pass


class _ArgCmp(ctypes.Structure):
    _fields_ = [("arg", ctypes.c_uint), ("op", ctypes.c_int),
                ("datum_a", ctypes.c_uint64), ("datum_b", ctypes.c_uint64)]


def _errno_action(code: int) -> int:
    return 0x00050000 | (code & 0xFFFF)


_lib = None


def _load():
    global _lib
    if _lib is None:
        name = ctypes.util.find_library("seccomp") or "libseccomp.so.2"
        try:
            lib = ctypes.CDLL(name, use_errno=True)
        except OSError:
            _lib = False
            return None
        lib.seccomp_init.restype = ctypes.c_void_p
        lib.seccomp_init.argtypes = [ctypes.c_uint32]
        lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
        lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
        lib.seccomp_rule_add_array.restype = ctypes.c_int
        lib.seccomp_rule_add_array.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int,
                                               ctypes.c_uint, ctypes.POINTER(_ArgCmp)]
        lib.seccomp_load.argtypes = [ctypes.c_void_p]
        lib.seccomp_release.argtypes = [ctypes.c_void_p]
        _lib = lib
    return _lib or None


def available() -> bool:
    return sys.platform.startswith("linux") and _load() is not None


def apply(no_exec: bool) -> None:
    """Install the filter in the calling process (inherited by its threads and children).

    New processes are always forbidden (threads are allowed). no_exec=True also forbids
    replacing the program (the Python child); Octave is started through
    ``python _mm_sandbox.py exec ...``, which needs that one exec, so it gets no_exec=False. An
    exec'd program still runs under every other rule, alone, and dies with the run.
    """
    lib = _load()
    if lib is None:
        raise SandboxError("libseccomp is not available")
    ctx = lib.seccomp_init(SCMP_ACT_ALLOW)
    if not ctx:
        raise SandboxError("seccomp_init failed")
    deny = _errno_action(errno.EPERM)
    me = os.getpid()

    def rule(name: str, action: int = deny, *cmps: tuple[int, int, int, int]) -> None:
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        if nr < 0:            # syscall does not exist on this architecture
            return
        arr = (_ArgCmp * len(cmps))(*[_ArgCmp(*c) for c in cmps]) if cmps else None
        if lib.seccomp_rule_add_array(ctx, action, nr, len(cmps), arr) != 0:
            raise SandboxError(f"could not add a seccomp rule for {name}")

    try:
        rule("socket")                       # no network (and no local service sockets)
        for name in ("ptrace", "process_vm_readv", "process_vm_writev", "pidfd_send_signal",
                     "pidfd_getfd", "tkill", "unshare", "setns", "mount", "keyctl", "add_key",
                     "request_key", "bpf", "perf_event_open", "userfaultfd",
                     # io_uring can create sockets without socket() (review finding)
                     "io_uring_setup", "io_uring_enter", "io_uring_register",
                     # acting on other processes: priority, I/O class, memory advice, comparison
                     "setpriority", "ioprio_set", "process_madvise", "kcmp",
                     # no new session or group: the timeout kills the child's process group
                     "setsid", "setpgid"):
            rule(name)
        # Signals only to itself: no killing the server, no kill(-1) on every process of the user.
        # sigqueue goes through rt_sigqueueinfo, which the first version missed (review finding).
        for name in ("kill", "tgkill", "rt_sigqueueinfo", "rt_tgsigqueueinfo"):
            rule(name, deny, (0, _CMP_NE, me, 0))
        # Calls that take a pid act on the caller only with pid 0 (its own limits, scheduling).
        for name in ("prlimit64", "sched_setaffinity", "sched_setscheduler", "sched_setparam",
                     "sched_setattr", "move_pages", "migrate_pages"):
            rule(name, deny, (0, _CMP_NE, 0, 0))
        # No new processes, for Octave too: without fork, system() and popen() fail, and nothing
        # can outlive the run (review finding: builtin('system', ...) gave a shell).
        for name in ("fork", "vfork"):
            rule(name)
        rule("clone", deny, (0, _CMP_MASKED_EQ, CLONE_THREAD, 0))   # threads only
        rule("clone3", _errno_action(errno.ENOSYS))                 # glibc falls back to clone
        if no_exec:
            for name in ("execve", "execveat"):
                rule(name)
        if lib.seccomp_load(ctx) != 0:      # also sets PR_SET_NO_NEW_PRIVS
            raise SandboxError("seccomp_load failed")
    finally:
        lib.seccomp_release(ctx)


def make_parent_private() -> None:
    """Make this process non-dumpable: other processes of the same user can no longer read its
    /proc/<pid>/environ or memory (where the API key lives)."""
    if not sys.platform.startswith("linux"):
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        raise SandboxError("prctl(PR_SET_DUMPABLE) failed")


if __name__ == "__main__":   # launcher: python _mm_sandbox.py exec <program> <args...>
    if len(sys.argv) < 3 or sys.argv[1] != "exec":
        sys.exit("usage: _mm_sandbox.py exec <program> [args...]")
    try:
        apply(no_exec=False)
    except SandboxError as e:
        sys.stderr.write(f"Sandbox unavailable: {e}\n")
        sys.exit(97)
    os.execv(sys.argv[2], sys.argv[2:])
