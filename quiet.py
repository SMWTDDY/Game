"""Low-impact, foreground-aware worker supervision for Windows."""
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import psutil


class YieldNow(Exception):
    """The foreground user or resource guard takes priority."""


def idle_seconds():
    if os.name != "nt":
        return 0
    class LastInput(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("stamp", ctypes.c_uint32)]
    info = LastInput()
    info.size = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0
    return ((ctypes.windll.kernel32.GetTickCount() - info.stamp) & 0xffffffff) / 1000


def low_priority():
    if os.name == "nt":
        proc = psutil.Process()
        proc.nice(psutil.IDLE_PRIORITY_CLASS)
        try:
            allowed = proc.cpu_affinity()
            if len(allowed) > 2:
                proc.cpu_affinity(allowed[-2:])
        except (psutil.Error, OSError):
            pass


def guard(data, output, *, check_load=True):
    if (data / "paused").exists():
        raise YieldNow("已手动暂停")
    if idle_seconds() < 180:
        raise YieldNow("等待键鼠空闲满 3 分钟")
    if os.name == "nt":
        state = ctypes.c_int()
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
            if state.value in (2,3,4):
                raise YieldNow("全屏或演示中，等待电脑空闲")
    battery = psutil.sensors_battery()
    if battery and not battery.power_plugged:
        raise YieldNow("电池供电中，等待接通电源")
    if check_load:
        if psutil.cpu_percent(interval=.24) >= 50:
            raise YieldNow("电脑繁忙，等待 CPU 降到 50% 以下")
        if psutil.virtual_memory().available < 3 * 1024**3:
            raise YieldNow("等待可用内存达到 3 GiB")
        if min(shutil.disk_usage(p).free for p in (data, output)) < 5 * 1024**3:
            raise YieldNow("磁盘剩余不足 5 GiB")


def stop_tree(proc):
    if proc.poll() is not None:
        return
    try:
        root = psutil.Process(proc.pid)
        children = root.children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for p in [root, *children]:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs([root, *children], timeout=2)


def run_child(args, data, output, seconds):
    guard(data, output)
    env = os.environ.copy()
    cache = Path.home()/".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
    if cache.is_dir():
        env.setdefault("NODE_PATH", str(cache))
    env.update(PYTHONUTF8="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    flags = subprocess.CREATE_NO_WINDOW | subprocess.IDLE_PRIORITY_CLASS if os.name == "nt" else 0
    # Truncate on every invocation. No unbounded child-process logs.
    with (data/"worker.log").open("wb") as log:
        proc = subprocess.Popen([str(a) for a in args], env=env, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log, creationflags=flags)
        deadline = time.monotonic()+seconds
        next_check = time.monotonic()+3
        try:
            while proc.poll() is None:
                now = time.monotonic()
                if now >= deadline:
                    raise TimeoutError("worker timed out")
                guard(data, output, check_load=now >= next_check)
                if now >= next_check:
                    next_check = now + 3
                time.sleep(.30)
            if proc.returncode:
                raise RuntimeError("Worker failed, see worker.log")
        finally:
            stop_tree(proc)


def python():
    # Child scripts can emit diagnostics even if the supervisor uses pythonw.
    exe = Path(sys.executable)
    return exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
