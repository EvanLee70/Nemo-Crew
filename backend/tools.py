from __future__ import annotations

import ctypes
import ntpath
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import BinaryIO

from crewai.tools import tool


DEFAULT_TIMEOUT_SECONDS = 30
MAX_OUTPUT_BYTES = 64 * 1024

# These are deliberately small. Commands are resolved from the trusted server PATH,
# and command tokens containing a path are not accepted as executable names.
_ALLOWED_EXECUTABLES = frozenset(
    {
        "echo",
        "exit",
        "python",
        "python.exe",
        "python3",
        "python3.exe",
        "py",
        "py.exe",
        "pytest",
        "pytest.exe",
        "py.test",
        "py.test.exe",
        "where",
        "where.exe",
        "findstr",
        "findstr.exe",
    }
)
_PYTHON_EXECUTABLES = frozenset(
    {"python", "python.exe", "python3", "python3.exe", "py", "py.exe"}
)
_PYTEST_EXECUTABLES = frozenset(
    {"pytest", "pytest.exe", "py.test", "py.test.exe"}
)
_ALLOWED_PYTHON_MODULES = frozenset({"pytest", "unittest"})

_DANGEROUS_EXECUTABLES = frozenset(
    {
        "bash",
        "cmd",
        "cmd.exe",
        "chmod",
        "chown",
        "del",
        "diskpart",
        "doas",
        "erase",
        "fdisk",
        "format",
        "mkfs",
        "net",
        "netsh",
        "poweroff",
        "powershell",
        "powershell.exe",
        "reboot",
        "reg",
        "regedit",
        "rm",
        "rmdir",
        "runas",
        "sc",
        "shutdown",
        "sh",
        "sudo",
        "su",
        "takeown",
        "taskkill",
        "zsh",
    }
)
_NETWORK_EXECUTABLES = frozenset(
    {
        "curl",
        "ftp",
        "git",
        "nc",
        "ncat",
        "netcat",
        "npm",
        "npx",
        "pip",
        "ping",
        "scp",
        "sftp",
        "ssh",
        "telnet",
        "tracert",
        "ufw",
        "uv",
        "uvicorn",
        "wget",
    }
)
_SHELL_METACHARACTERS = frozenset("|&;<>()$`")
_PATH_SUFFIXES = frozenset(
    {
        ".cfg",
        ".css",
        ".csv",
        ".html",
        ".ini",
        ".js",
        ".json",
        ".md",
        ".py",
        ".pyc",
        ".sql",
        ".toml",
        ".ts",
        ".tsx",
        ".txt",
        ".yaml",
        ".yml",
    }
)


class _CommandRejected(ValueError):
    """사용자 명령이 안전한 실행 정책을 벗어난 경우."""


def _command_name(command: str) -> str:
    return ntpath.basename(command).lower()


def _fixed_root(cwd: str) -> Path:
    try:
        root = Path(cwd).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, TypeError) as exc:
        raise _CommandRejected("고정 작업 디렉터리를 확인할 수 없습니다.") from exc
    if not root.is_dir():
        raise _CommandRejected("고정 작업 디렉터리는 폴더여야 합니다.")
    return root


def _split_command(command: str) -> list[str]:
    if not isinstance(command, str) or not command.strip():
        raise _CommandRejected("실행할 명령이 비어 있습니다.")
    if "\x00" in command or "\n" in command or "\r" in command:
        raise _CommandRejected("널 문자와 여러 줄 명령은 허용되지 않습니다.")
    if any(character in command for character in _SHELL_METACHARACTERS):
        raise _CommandRejected(
            "셸 메타문자(|, &, ;, <, >, (, ), $, `)와 리다이렉션은 허용되지 않습니다."
        )

    lexer = shlex.shlex(command, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    # Keep Windows backslashes in paths while still honoring quoted arguments.
    lexer.escape = ""
    try:
        argv = list(lexer)
    except ValueError as exc:
        raise _CommandRejected(f"명령 인용부호를 해석할 수 없습니다: {exc}") from exc
    if not argv:
        raise _CommandRejected("실행할 명령이 비어 있습니다.")
    return argv


def _is_absolute_path(value: str) -> bool:
    return (
        Path(value).is_absolute()
        or ntpath.isabs(value)
        or bool(ntpath.splitdrive(value)[0])
    )


def _looks_like_path(value: str) -> bool:
    if value in {".", ".."} or value.startswith(("./", ".\\", "../", "..\\")):
        return True
    if _is_absolute_path(value) or "/" in value or "\\" in value:
        return True
    return Path(value).suffix.lower() in _PATH_SUFFIXES


def _ensure_inside_root(value: str, root: Path, *, force: bool = False) -> None:
    if ".." in value:
        raise _CommandRejected(f"경로 이탈 문자가 포함된 경로는 허용되지 않습니다: {value}")
    if not force and not _looks_like_path(value):
        return

    try:
        candidate = Path(value)
        resolved = (
            candidate.resolve(strict=False)
            if candidate.is_absolute()
            else (root / candidate).resolve(strict=False)
        )
    except (OSError, RuntimeError, ValueError) as exc:
        raise _CommandRejected(f"경로를 확인할 수 없습니다: {value}") from exc

    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise _CommandRejected(f"고정 작업 디렉터리 밖의 경로는 허용되지 않습니다: {value}") from exc


def _path_arguments(argv: list[str]) -> list[str]:
    executable = _command_name(argv[0])
    values: list[str] = []

    if executable in _PYTHON_EXECUTABLES:
        index = 1
        while index < len(argv):
            argument = argv[index]
            if argument == "-c" or argument.startswith("-c"):
                index += 2
                continue
            if argument in {"-m", "-W", "-X", "-Q"}:
                index += 2
                continue
            if argument.startswith("-"):
                index += 1
                continue
            values.append(argument)
            break
    elif executable in _PYTEST_EXECUTABLES:
        options_with_values = {
            "-k",
            "-m",
            "-o",
            "--basetemp",
            "--color",
            "--confcutdir",
            "--junitxml",
            "--maxfail",
            "--override-ini",
            "--rootdir",
            "--tb",
        }
        index = 1
        while index < len(argv):
            argument = argv[index]
            option_name = argument.split("=", 1)[0]
            if option_name in options_with_values and "=" not in argument:
                index += 2
                continue
            if argument.startswith("-"):
                index += 1
                continue
            values.append(argument)
            index += 1

    return values


def _validate_arguments(argv: list[str], root: Path) -> None:
    executable = _command_name(argv[0])
    for argument in argv[1:]:
        value = (
            argument.split("=", 1)[1]
            if argument.startswith("--") and "=" in argument
            else argument
        )
        _ensure_inside_root(value, root)
    for argument in _path_arguments(argv):
        _ensure_inside_root(argument, root, force=True)

    if executable in _PYTHON_EXECUTABLES:
        if any(argument == "-c" or argument.startswith("-c") for argument in argv[1:]):
            raise _CommandRejected("python -c 형태의 임의 인라인 코드는 허용되지 않습니다.")
        if "-m" in argv:
            module_index = argv.index("-m") + 1
            module = argv[module_index] if module_index < len(argv) else ""
            if module not in _ALLOWED_PYTHON_MODULES:
                raise _CommandRejected(f"python 모듈 '{module}'은 허용되지 않습니다.")
        if "-" in argv[1:]:
            raise _CommandRejected("표준입력에서 코드를 읽는 실행은 허용되지 않습니다.")


def _check_allow_list(argv: list[str]) -> str:
    executable = _command_name(argv[0])
    if "/" in argv[0] or "\\" in argv[0] or ntpath.splitdrive(argv[0])[0]:
        raise _CommandRejected(
            "실행 파일 경로를 직접 지정할 수 없습니다. 허용된 명령 이름만 사용하세요."
        )
    if executable in _DANGEROUS_EXECUTABLES:
        raise _CommandRejected(f"위험한 명령 '{executable}'은 차단되었습니다.")
    if executable in _NETWORK_EXECUTABLES:
        raise _CommandRejected(f"네트워크 명령 '{executable}'은 차단되었습니다.")
    if executable not in _ALLOWED_EXECUTABLES:
        raise _CommandRejected(f"허용 목록에 없는 실행 파일입니다: {executable}")
    return executable


def _prepare_argv(argv: list[str], executable: str) -> list[str]:
    if executable == "echo":
        return [
            sys.executable,
            "-c",
            "import sys; sys.stdout.write(' '.join(sys.argv[1:]) + '\\n')",
            *argv[1:],
        ]
    if executable == "exit":
        if len(argv) != 2 or not argv[1].isdigit() or not 0 <= int(argv[1]) <= 255:
            raise _CommandRejected("exit 별칭은 0에서 255 사이의 숫자 하나만 받습니다.")
        return [sys.executable, "-c", "import sys; sys.exit(int(sys.argv[1]))", argv[1]]
    if executable in _PYTHON_EXECUTABLES:
        return [sys.executable, *argv[1:]]
    if executable in _PYTEST_EXECUTABLES:
        return [sys.executable, "-m", "pytest", *argv[1:]]

    resolved = shutil.which(argv[0])
    if not resolved:
        raise _CommandRejected(f"허용된 실행 파일을 PATH에서 찾을 수 없습니다: {argv[0]}")
    return [resolved, *argv[1:]]


def _restricted_environment() -> dict[str, str]:
    environment = os.environ.copy()
    # Windows has no unprivileged per-process network namespace in the standard
    # library. Denied network tools plus a dead proxy stop common HTTP clients;
    # direct socket access by an allowed interpreter remains a documented limit.
    for variable in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        environment[variable] = "http://127.0.0.1:9"
    environment["NO_PROXY"] = ""
    environment["no_proxy"] = ""
    environment["PYTHONNOUSERSITE"] = "1"
    environment.pop("PYTHONPATH", None)
    return environment


class _WindowsJob:
    """윈도우에서 자식 프로세스와 그 자손을 함께 종료하기 위한 작업 개체."""

    def __init__(self) -> None:
        self._handle = None
        if os.name != "nt":
            return

        import ctypes.wintypes as wintypes

        class _LargeInteger(ctypes.Structure):
            _fields_ = [("QuadPart", ctypes.c_longlong)]

        class _IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class _BasicLimitInformation(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", _LargeInteger),
                ("PerJobUserTimeLimit", _LargeInteger),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class _ExtendedLimitInformation(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _BasicLimitInformation),
                ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        self._kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self._kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        self._kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            wintypes.INT,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        self._kernel32.SetInformationJobObject.restype = wintypes.BOOL
        self._kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self._kernel32.TerminateJobObject.restype = wintypes.BOOL
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.restype = wintypes.BOOL

        handle = self._kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._handle = handle
        limits = _ExtendedLimitInformation()
        # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: do not leave descendants behind.
        limits.BasicLimitInformation.LimitFlags = 0x2000
        if not self._kernel32.SetInformationJobObject(
            self._handle,
            9,  # JobObjectExtendedLimitInformation
            ctypes.byref(limits),
            ctypes.sizeof(limits),
        ):
            self.close()
            raise ctypes.WinError(ctypes.get_last_error())

    def assign(self, process_handle: int) -> None:
        if self._handle is None:
            return
        if not self._kernel32.AssignProcessToJobObject(self._handle, process_handle):
            raise ctypes.WinError(ctypes.get_last_error())

    def terminate(self) -> None:
        if self._handle is not None:
            self._kernel32.TerminateJobObject(self._handle, 1)

    def close(self) -> None:
        if self._handle is not None:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


class _CapturedStream:
    def __init__(self) -> None:
        self.data = bytearray()
        self.overflowed = False


def _terminate_process(process: subprocess.Popen[bytes], job: _WindowsJob | None) -> None:
    try:
        if job is not None and os.name == "nt":
            job.terminate()
        elif os.name == "nt":
            process.kill()
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass


def _drain_stream(
    stream: BinaryIO,
    captured: _CapturedStream,
    process: subprocess.Popen[bytes],
    job: _WindowsJob | None,
    stop_requested: threading.Event,
) -> None:
    try:
        while True:
            chunk = stream.read(4096)
            if not chunk:
                return
            remaining = MAX_OUTPUT_BYTES - len(captured.data)
            if remaining > 0:
                captured.data.extend(chunk[:remaining])
            if len(chunk) > max(remaining, 0):
                captured.overflowed = True
                if not stop_requested.is_set():
                    stop_requested.set()
                    _terminate_process(process, job)
    except (OSError, ValueError):
        return


def _run_process(argv: list[str], root: Path) -> str:
    creation_options: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "cwd": str(root),
        "env": _restricted_environment(),
        "shell": False,
        "close_fds": True,
        "bufsize": 0,
    }
    if os.name == "nt":
        creation_options["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        creation_options["start_new_session"] = True

    try:
        process = subprocess.Popen(argv, **creation_options)
    except (FileNotFoundError, OSError) as exc:
        return f"error=허용된 명령을 실행하지 못했습니다: {exc}"

    job: _WindowsJob | None = None
    if os.name == "nt":
        try:
            job = _WindowsJob()
            job.assign(process._handle)  # type: ignore[attr-defined]
        except (OSError, AttributeError):
            if job is not None:
                job.close()
            job = None

    stdout = _CapturedStream()
    stderr = _CapturedStream()
    stop_requested = threading.Event()
    readers = [
        threading.Thread(
            target=_drain_stream,
            args=(stream, captured, process, job, stop_requested),
            daemon=True,
        )
        for stream, captured in ((process.stdout, stdout), (process.stderr, stderr))
        if stream is not None
    ]
    for reader in readers:
        reader.start()

    timed_out = False
    try:
        try:
            process.wait(timeout=DEFAULT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_process(process, job)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    finally:
        for reader in readers:
            reader.join(timeout=5)
        if job is not None:
            job.close()

    if timed_out:
        return f"exit=timeout ({DEFAULT_TIMEOUT_SECONDS}초 초과)"

    stdout_text = bytes(stdout.data).decode("utf-8", errors="replace")
    stderr_text = bytes(stderr.data).decode("utf-8", errors="replace")
    if stdout.overflowed or stderr.overflowed:
        return (
            f"exit=output-limit (표준출력/에러가 각각 {MAX_OUTPUT_BYTES}바이트를 초과해 중단됨)\n"
            f"{stdout_text}\n{stderr_text}"
        )
    return f"exit={process.returncode}\n{stdout_text}\n{stderr_text}"


def _shell_exec(command: str, cwd: str) -> str:
    """고정 폴더 안에서 제한된 명령을 직접 실행한다."""
    try:
        root = _fixed_root(cwd)
        argv = _split_command(command)
        executable = _check_allow_list(argv)
        _validate_arguments(argv, root)
        return _run_process(_prepare_argv(argv, executable), root)
    except _CommandRejected as exc:
        return f"error=command rejected: {exc}"


def make_shell_exec_tool(cwd: str):
    """서버가 고정한 작업 폴더에 묶인 제한적 셸 실행 도구를 만든다."""
    root = _fixed_root(cwd)

    @tool("shell_exec")
    def _bound(command: str) -> str:
        """허용 목록 명령을 고정 작업 폴더에서 실행한다. 경로 이탈과 네트워크 명령은 거부한다."""
        return _shell_exec(command, str(root))

    return _bound
