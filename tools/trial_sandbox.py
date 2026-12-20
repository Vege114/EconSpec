"""Run a single offline trial program on an audited macOS worker.

The trusted coordinator decides the arm, engine digest, deadline and input.
No shell, submitted paths, host Python fallback or answers on the command line.
See docs/trial-sandbox.md for the deployment boundary and remaining risks.
"""

import ctypes
import hashlib
import json
import math
import os
import re
import selectors
import stat
import subprocess
import sys
import time
from pathlib import Path

MAX_SOURCE = 128 * 1024
MAX_OUTPUT = 1024 * 1024
MAX_MEMORY = 512 * 1024 * 1024
SAMPLE_SECONDS = 0.02
SANDBOX = "/usr/bin/sandbox-exec"
PREFIX = "/Library/Frameworks/Python.framework/Versions/3.14"
PYTHON = PREFIX + "/Resources/Python.app/Contents/MacOS/Python"
STDLIB = PREFIX + "/lib/python3.14"
DYLD = "/System/Library/Sandbox/Profiles/dyld-support.sb"
BUILD = b"26A434"
PINS = {
    SANDBOX: "58839ef01b4eef8aac0d2aa8f9d1c074ae45aafe3533965b030672450064acc8",
    DYLD: "bdfc2354c683c8fb95a39e63fbc8610e9739b0256c89ab880564edefbe73a5ce",
    PYTHON: "2c8c10480733f0f21078f0de32c1db49b62107b47b2890adde929f019e821a32",
    PREFIX + "/Python": "34463f1b2fc9b5507f493af35080960ba3e86b94c0832c83ea771f8f252b5a55",
}
ENGINE_ROOT = re.compile(r"/(?:private/tmp/econspec-trial-|opt/econspec-trial/)[a-zA-Z0-9_-]{8,64}")
READY = b"econspec-worker-ready-v1\n"


class SandboxUnavailable(RuntimeError):
    """Reject the run. Nobody may score or retry it as a successful isolation."""


def _require(condition, reason):
    if not condition:
        raise SandboxUnavailable(reason)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _check_host():
    _require(sys.platform == "darwin", "Only an audited macOS trial worker is supported")
    _require(os.getuid() == os.geteuid() != 0, "Use an unprivileged, dedicated account")
    _require(os.uname().machine == "arm64", "Unexpected architecture")
    name = ctypes.create_string_buffer(64)
    size = ctypes.c_size_t(len(name))
    ret = ctypes.CDLL(None).sysctlbyname(b"kern.osversion", name, ctypes.byref(size), None, 0)
    _require(ret == 0 and name.value == BUILD, "Unreviewed operating system build")
    for filename, expected in PINS.items():
        path = Path(filename)
        _require(path.is_file() and _file_digest(path) == expected, "Unreviewed worker runtime")


def _safe_root(root):
    if not isinstance(root, (str, Path)) or not ENGINE_ROOT.fullmatch(str(root)):
        raise ValueError("Use a dedicated, absolute trial installation directory")
    return Path(root)


def _check_entry(path, directory):
    info = path.lstat()
    kind_ok = (
        stat.S_ISDIR(info.st_mode)
        if directory
        else (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    )
    _require(kind_ok, "Expected ordinary package entries without links")
    _require(
        info.st_uid in (0, os.geteuid()) and not info.st_mode & 0o022,
        "Unsafe package owner or mode",
    )
    return info.st_size


def engine_digest(engine_root):
    """Hash only the dedicated econspec/ tree. Confirm the wheel separately."""
    root = _safe_root(engine_root)
    try:
        _require(root.resolve(strict=True) == root, "Do not use a linked installation")
        _check_entry(root, True)
        package = root / "econspec"
        pending = [package]
        manifest = []
        total = 0
        seen = 0
        while pending:
            directory = pending.pop()
            _check_entry(directory, True)
            for path in directory.iterdir():
                seen += 1
                relative = path.relative_to(package).as_posix()
                _require(seen <= 4096 and len(relative) <= 256, "Oversized package tree")
                _require(
                    not path.name.startswith(".") and path.name != "__pycache__",
                    "Unexpected package cache or hidden path",
                )
                if stat.S_ISDIR(path.lstat().st_mode):
                    manifest.append((relative + "/", None))
                    pending.append(path)
                else:
                    total += _check_entry(path, False)
                    _require(total <= 64 * 1024 * 1024, "Oversized package contents")
                    _require(
                        path.suffix in {".py", ".json", ".lean", ".css", ".js", ".html", ".svg"}
                        or relative in {"formal/README.md", "formal/lean-toolchain"},
                        "Unexpected engine file",
                    )
                    manifest.append((relative, _file_digest(path)))
        _require(any(name == "__init__.py" for name, _ in manifest), "Missing econspec package")
        return _sha(json.dumps(sorted(manifest), separators=(",", ":")).encode())
    except OSError as exc:
        raise SandboxUnavailable("Could not inspect the frozen engine") from exc


def _profile(root):
    # The pinned dyld profile grants only system loader operations. Never import
    # system.sb, which additionally grants unrelated IPC and filesystem access.
    package = ""
    if root is not None:
        base = _safe_root(root) / "econspec"
        package = f'(allow file-read* (subpath "{base}"))'
        for subdir in ("examples", "static", "formal"):
            package += f'\n(deny file-read* (subpath "{base}/{subdir}"))'
        package += f'\n(deny file-read* (literal "{base}/trial_data.json"))'
    return f"""(version 1)
(deny default)
(import "dyld-support.sb")
(allow process-exec (literal "{PYTHON}"))
(allow file-read* file-map-executable
    (subpath "/System/Library/Frameworks")
    (subpath "/System/Library/PrivateFrameworks")
    (subpath "/usr/lib")
    (literal "{PYTHON}")
    (literal "{PREFIX}/Python")
    (subpath "{STDLIB}/lib-dynload")
    (literal "{PREFIX}/lib/libcrypto.3.dylib")
    (literal "{PREFIX}/lib/libssl.3.dylib")
    (literal "{PREFIX}/lib/libzstd.1.5.7.dylib"))
(allow file-read-metadata (path-ancestors "{PYTHON}"))
(allow file-read* (subpath "{STDLIB}") (literal "/dev/random") (literal "/dev/urandom"))
(deny file-read* file-map-executable (subpath "{STDLIB}/site-packages"))
(allow sysctl-read
    (sysctl-name "hw.ncpu" "hw.activecpu" "hw.pagesize" "hw.machine"
        "kern.osrelease" "kern.osversion" "kern.ostype" "kern.version" "kern.hostname"))
{package}
(deny network* process-fork file-write*)
"""


# The parent withholds source until the trusted bootstrap confirms isolation.
# Inspect permissions without attempting network access, writes or child creation.
_BOOTSTRAP = r"""
import ctypes, importlib.util, os, resource, sys, types

def require(ok):
    if not ok:
        raise RuntimeError("Worker failed isolation checks")

_, root, cpu = sys.argv
require(sys.version_info[:3] == (3, 14, 5))
require(sys.base_prefix == "/Library/Frameworks/Python.framework/Versions/3.14")
require(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
require(os.getcwd() == "/" and dict(os.environ) == {"LANG": "C"})
require(os.getuid() == os.geteuid() != 0)
lib = ctypes.CDLL("/usr/lib/libsandbox.dylib")
check = lib.sandbox_check
check.restype = ctypes.c_int
check.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int)
for op in (None, b"process-fork", b"network-inbound", b"network-outbound"):
    require(check(os.getpid(), op, 0) == 1)
for op in (b"file-read-data", b"file-write-data"):
    require(check(os.getpid(), op, 1, b"/__trial_no_file__") == 1)
for kind, limit in (
    (resource.RLIMIT_CPU, int(cpu)), (resource.RLIMIT_CORE, 0),
    (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_NPROC, 0), (resource.RLIMIT_NOFILE, 48)
):
    resource.setrlimit(kind, (limit, limit))
    require(resource.getrlimit(kind) == (limit, limit))
stdlib = sys.base_prefix + "/lib/python3.14"
sys.path[:] = [stdlib, stdlib + "/lib-dynload"]
if root:
    spec = importlib.util.spec_from_file_location("econspec", root + "/econspec/__init__.py")
    package = importlib.util.module_from_spec(spec)
    sys.modules["econspec"] = package
    spec.loader.exec_module(package)
sys.argv = ["answer.py"]
main = sys.modules["__main__"] = types.ModuleType("__main__")
main.__file__ = "answer.py"
sys.stdout.buffer.write(b"econspec-worker-ready-v1\n")
sys.stdout.buffer.flush()
source = sys.stdin.buffer.read().decode("utf-8")
exec(compile(source, "answer.py", "exec", dont_inherit=True), main.__dict__)
"""


def _memory_reader():
    # Darwin sys/resource.h: rusage_info_v0, two words of UUID then ten uint64.
    # Parent observation, independent of the Python code inside the worker.
    read = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pid_rusage
    read.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
    read.restype = ctypes.c_int
    data = (ctypes.c_uint64 * 12)()

    def memory(pid):
        _require(read(pid, 0, ctypes.byref(data)) == 0, "Worker memory observation failed")
        return max(data[8], data[9])  # ri_resident_size, ri_phys_footprint

    return memory


def _supervise(proc, program, deadline, memory):
    ready = False
    pending = memoryview(program)
    output = {"stdout": bytearray(), "stderr": bytearray()}
    peak = 0
    with selectors.DefaultSelector() as sel:
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            os.set_blocking(pipe.fileno(), False)
        sel.register(proc.stdout, selectors.EVENT_READ, "stdout")
        sel.register(proc.stderr, selectors.EVENT_READ, "stderr")
        while True:
            peak = max(peak, memory(proc.pid))
            remaining = deadline - time.monotonic()
            if remaining <= 0 or peak > MAX_MEMORY:
                _require(ready, "Worker startup exceeded resource limits")
                return ("timeout" if remaining <= 0 else "memory_limit"), output, peak
            interval = min(remaining, SAMPLE_SECONDS)
            if not sel.get_map():
                try:
                    code = proc.wait(timeout=interval)
                except subprocess.TimeoutExpired:
                    continue
                _require(
                    ready and not pending, "Worker did not confirm isolation and receive source"
                )
                return ("ok" if code == 0 else "error"), output, peak
            for key, _ in sel.select(interval):
                pipe = key.fileobj
                try:
                    if key.data == "input":
                        sent = os.write(key.fd, pending[:4096])
                        pending = pending[sent:]
                        if not pending:
                            sel.unregister(pipe)
                            pipe.close()
                        continue
                    chunk = os.read(key.fd, 4096)
                except BlockingIOError:
                    continue
                if not chunk:
                    sel.unregister(pipe)
                    _require(ready, "Worker refused isolation or failed startup")
                    continue
                if not ready:
                    output[key.data].extend(chunk)
                    _require(
                        key.data == "stdout" and READY.startswith(output["stdout"]),
                        "Unexpected worker startup output",
                    )
                    if output["stdout"] == READY:
                        ready = True
                        output["stdout"].clear()
                        sel.register(proc.stdin, selectors.EVENT_WRITE, "input")
                    continue
                available = MAX_OUTPUT - len(output["stdout"]) - len(output["stderr"])
                output[key.data].extend(chunk[:available])
                if len(chunk) > available:
                    return "output_limit", output, peak


def run_python(
    source: str,
    *,
    arm: str,
    engine_root: Path | None = None,
    engine_sha256: str | None = None,
    timeout: float = 10.0,
) -> dict:
    """Run one independent program. Never evaluate it in the coordinator process."""
    if arm not in ("A", "B", "C") or type(source) is not str or not source.strip():
        raise ValueError("Expected A, B or C and one nonempty source string")
    if type(timeout) not in (float, int) or not 0 < timeout <= 60:
        raise ValueError("Expected a wall deadline in (0, 60] seconds")
    if len(source) > MAX_SOURCE:
        raise ValueError("Source too large")
    program = source.encode("utf-8")
    if len(program) > MAX_SOURCE or b"\0" in program:
        raise ValueError("Source too large or contains NUL")
    if arm == "A":
        if engine_root is not None or engine_sha256 is not None:
            raise ValueError("A may not receive an engine")
    else:
        engine_root = _safe_root(engine_root)
        if not isinstance(engine_sha256, str) or not re.fullmatch("[0-9a-f]{64}", engine_sha256):
            raise ValueError("Expected the independently registered engine tree digest")
    started = time.monotonic()
    profile = _profile(engine_root)
    args = [
        SANDBOX,
        "-p",
        profile,
        PYTHON,
        "-I",
        "-S",
        "-B",
        "-u",
        "-X",
        "utf8",
        "-X",
        "pycache_prefix=/__trial_no_cache__",
        "-c",
        _BOOTSTRAP,
        str(engine_root or ""),
        str(math.ceil(timeout)),
    ]
    try:
        _check_host()
        if engine_root is not None:
            _require(engine_digest(engine_root) == engine_sha256, "Frozen engine digest mismatch")
        memory = _memory_reader()
        _require(time.monotonic() < started + timeout, "Preflight exceeded deadline")
        with subprocess.Popen(
            args,
            cwd="/",
            env={"LANG": "C"},
            close_fds=True,
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        ) as proc:
            try:
                status, output, peak = _supervise(proc, program, started + timeout, memory)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if engine_root is not None:
            _require(engine_digest(engine_root) == engine_sha256, "Engine changed during run")
    except (AttributeError, OSError, subprocess.SubprocessError) as exc:
        raise SandboxUnavailable("Worker startup, accounting or transport failed") from exc
    try:
        streams = {name: data.decode("utf-8") for name, data in output.items()}
    except UnicodeDecodeError:
        streams = {name: data.decode("utf-8", errors="ignore") for name, data in output.items()}
        if status == "ok":
            status = "error"
    return {
        "status": status,
        "arm": arm,
        "source_sha256": _sha(program),
        "engine_sha256": engine_sha256,
        "profile_sha256": _sha(profile.encode()),
        "bootstrap_sha256": _sha(_BOOTSTRAP.encode()),
        "python": "3.14.5",
        "macos_build": BUILD.decode(),
        "returncode": proc.returncode,
        "seconds": time.monotonic() - started,
        "timeout": timeout,
        "sampled_peak_bytes": peak,
        **streams,
    }


if __name__ == "__main__":
    # No CLI for arbitrary files. Only this fixed, harmless preflight example.
    try:
        print(
            json.dumps(run_python("from fractions import Fraction\nprint(Fraction(3, 4))", arm="A"))
        )
    except SandboxUnavailable as exc:
        raise SystemExit(f"Isolation unavailable: {exc}") from exc
