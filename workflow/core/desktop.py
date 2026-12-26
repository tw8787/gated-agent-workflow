"""What differs between Windows, macOS and Linux: staying awake, notifying, processes, windows.

Every function here is a courtesy except process_name: when the system cannot
do it, the work carries on. WORKFLOW_QUIET=1 turns notifications and the status
window off (the tests, a server).
"""

import ctypes
import os
import re
import shutil
import subprocess
import sys
from xml.sax.saxutils import escape

from workflow import REPOSITORY
from workflow.core.files import read_text
from workflow.core.paths import WINDOW

QUIET = os.environ.get("WORKFLOW_QUIET") == "1"
WINDOWS = os.name == "nt"
STATUS_WINDOW = os.path.join(REPOSITORY, "status-window", "status_window.py")

_TOAST = """
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($env:WORKFLOW_TOAST)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show($toast)
"""


def keep_awake() -> None:
    """Keeps the computer awake until this process ends, however it ends."""
    if QUIET:
        return
    if WINDOWS:
        es_continuous, es_system_required = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | es_system_required)
    elif sys.platform == "darwin" and shutil.which("caffeinate"):
        subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    elif shutil.which("systemd-inhibit") and shutil.which("tail"):
        subprocess.Popen(
            [
                "systemd-inhibit",
                "--what=idle:sleep",
                "--why=unattended work",
                "tail",
                f"--pid={os.getpid()}",
                "-f",
                "/dev/null",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def notify(title: str, message: str) -> None:
    """Shows a desktop notification. Never fails the caller."""
    if QUIET:
        return
    try:
        if WINDOWS:
            toast = (
                '<toast><visual><binding template="ToastGeneric">'
                f"<text>{escape(title)}</text><text>{escape(message)}</text></binding></visual></toast>"
            )
            command = ["powershell.exe", "-NoProfile", "-Command", _TOAST]
            environment = dict(os.environ, WORKFLOW_TOAST=toast)
        elif sys.platform == "darwin":
            script = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"
            command, environment = ["osascript", "-e", script, title, message], None
        else:
            command, environment = ["notify-send", "--", title, message], None
        subprocess.run(command, env=environment, capture_output=True, timeout=20, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Notification not shown ({type(error).__name__}): {title} - {message}")


def process_name(pid: int) -> str:
    """The program a process runs, in lower case, or "" when no such process runs."""
    if pid <= 0:
        return ""
    if not WINDOWS:
        result = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True, check=False)
        return os.path.basename(result.stdout.strip()).lower()
    query_limited, still_active = 0x1000, 259
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(query_limited, False, pid)
    if not handle:
        access_denied = 5  # it runs, as another user: never one of ours
        return "(protected)" if ctypes.get_last_error() == access_denied else ""
    handle = ctypes.c_void_p(handle)
    try:
        code = ctypes.c_ulong()
        if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != still_active:
            return ""
        size = ctypes.c_ulong(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
        return os.path.basename(buffer.value).lower() or "(unknown)"
    finally:
        kernel.CloseHandle(handle)


def memory_mb() -> tuple[int, int] | None:
    """The computer's memory in MB, all of it and what is free, or None when the system does not say."""
    try:
        if WINDOWS:
            status = (ctypes.c_ulonglong * 8)()  # MEMORYSTATUSEX: two 32-bit numbers, then seven 64-bit ones
            ctypes.cast(status, ctypes.POINTER(ctypes.c_ulong))[0] = ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return status[1] >> 20, status[2] >> 20
        if sys.platform == "darwin":
            total = int(
                subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, check=True).stdout
            )
            text = subprocess.run(["vm_stat"], capture_output=True, text=True, check=True).stdout
            page = int(re.search(r"page size of (\d+)", text)[1])
            free = sum(int(re.search(rf"Pages {kind}:\s+(\d+)", text)[1]) for kind in ("free", "inactive"))
            return total >> 20, free * page >> 20
        found = dict(re.findall(r"^(MemTotal|MemAvailable):\s+(\d+) kB", read_text("/proc/meminfo"), re.MULTILINE))
        return int(found["MemTotal"]) >> 10, int(found["MemAvailable"]) >> 10
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        return None


def open_window(root: str) -> None:
    """Opens the status window, a program of its own that may be missing. One that is open is used again."""
    if QUIET or not os.path.isfile(STATUS_WINDOW):
        return
    command = [sys.executable, STATUS_WINDOW, "--root", root]
    if not WINDOWS:
        print(f"Watch it live: {' '.join(command)}")
        return
    owner = read_text(os.path.join(root, WINDOW)).strip()
    if owner.isdigit() and "py" in process_name(int(owner)):
        return
    try:
        subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE)
    except OSError as error:
        print(f"The status window did not open: {error}")
