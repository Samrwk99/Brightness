"""Hardware brightness over DDC/CI, via the ddcutil command.

Everything here is defensive: ddcutil missing, too old, no /dev/i2c access,
monitors that don't answer, odd output -- all end up as "DDC unavailable" with a
short reason for the tooltip, never as an exception in the GUI.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from brightness_controller_linux.util.sysenv import system_env

MIN_VERSION = (1, 2, 0)
MIN_VERSION_TEXT = "1.2"
PACKAGE = "ddcutil"
TIMEOUT = 15  # seconds for one ddcutil call


@dataclass
class DdcMonitor:
    bus: int                 # /dev/i2c-<bus>
    connector: str = ""      # DRM connector without "cardN-", e.g. "DP-1"
    vendor: str = ""
    model: str = ""
    serial: str = ""
    current: int = 0
    maximum: int = 100

    @property
    def percent(self) -> int:
        return round(self.current * 100 / self.maximum) if self.maximum else 0


@dataclass
class DdcStatus:
    available: bool
    reason: str              # tooltip text when not available
    monitors: list[DdcMonitor]
    code: str = ""           # missing | old | noi2c | noperm | nomon | ok


def _run(args: list[str]) -> str:
    return subprocess.run(env=system_env(), args=["ddcutil", *args], capture_output=True, text=True,
                          timeout=TIMEOUT).stdout


def _version() -> tuple[int, ...] | None:
    try:
        m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", _run(["--version"]))
    except (OSError, subprocess.SubprocessError):
        return None
    return tuple(int(p or 0) for p in m.groups()) if m else None


def parse_detect(text: str) -> list[DdcMonitor]:
    """Parse `ddcutil detect --terse` (1.x and 2.x). Skips 'Invalid display'."""
    found = []
    for block in re.split(r"\n(?=\S)", text.strip()):
        lines = block.splitlines()
        if not lines or not lines[0].startswith("Display"):
            continue
        info = {}
        for line in lines[1:]:
            k, _, v = line.strip().partition(":")
            info[k.strip()] = v.strip()
        bus = re.search(r"i2c-(\d+)", info.get("I2C bus", ""))
        if not bus:
            continue
        mon = DdcMonitor(bus=int(bus[1]))
        conn = info.get("DRM connector", "")
        mon.connector = re.sub(r"^card\d+-", "", conn)
        parts = info.get("Monitor", "").split(":")
        if len(parts) >= 3:
            mon.vendor, mon.model, mon.serial = (p.strip() for p in parts[:3])
        found.append(mon)
    return found


def parse_getvcp(text: str) -> tuple[int, int] | None:
    """`getvcp 10 --terse` -> 'VCP 10 C <current> <max>'."""
    m = re.search(r"VCP\s+10\s+C\s+(\d+)\s+(\d+)", text)
    return (int(m[1]), int(m[2])) if m else None


def _accessible(device: str) -> bool:
    return os.access(device, os.R_OK | os.W_OK)


def probe() -> DdcStatus:
    """Check everything DDC needs. Slow (seconds): call from a worker thread."""
    if not shutil.which("ddcutil"):
        return DdcStatus(False, f"Install the '{PACKAGE}' package "
                         f"(version {MIN_VERSION_TEXT} or newer) to control "
                         "monitor hardware brightness.", [], "missing")
    ver = _version()
    if ver is None or ver < MIN_VERSION:
        found = ".".join(map(str, ver)) if ver else "unknown version"
        return DdcStatus(False, f"ddcutil {found} is too old: update the "
                         f"'{PACKAGE}' package to {MIN_VERSION_TEXT} or newer.", [], "old")
    devices = glob.glob("/dev/i2c-*")
    if not devices:
        return DdcStatus(False, "Load the i2c-dev kernel module "
                         "(sudo modprobe i2c-dev) to use DDC.", [], "noi2c")
    if not any(_accessible(d) for d in devices):
        return DdcStatus(False, "No permission to use /dev/i2c-*: add your user "
                         "to the 'i2c' group and log in again.", [], "noperm")
    try:
        monitors = parse_detect(_run(["detect", "--terse"]))
    except (OSError, subprocess.SubprocessError):
        monitors = []
    usable = []
    for mon in monitors:
        try:
            vcp = parse_getvcp(_run(["--bus", str(mon.bus), "getvcp", "10",
                                     "--terse"]))
        except (OSError, subprocess.SubprocessError):
            vcp = None
        if vcp and vcp[1] > 0:
            mon.current, mon.maximum = vcp
            usable.append(mon)
    if not usable:
        return DdcStatus(False, "None of your monitors answer DDC/CI brightness "
                         "requests (laptop screens don't support it; on some "
                         "monitors DDC/CI must be enabled in their menu).", [],
                         "nomon")
    return DdcStatus(True, "", usable, "ok")


def match(monitors: list[DdcMonitor], outputs) -> dict[str, DdcMonitor]:
    """Map xrandr output name -> DDC monitor (connector name, then EDID ids)."""
    result: dict[str, DdcMonitor] = {}
    left = list(monitors)
    for key in (lambda o, m: m.connector and m.connector == o.name,
                lambda o, m: (o.serial and m.serial == o.serial
                              and m.model == o.model),
                lambda o, m: o.model and m.model == o.model
                and m.vendor == o.vendor):
        for out in outputs:
            if out.name in result:
                continue
            hits = [m for m in left if key(out, m)]
            if len(hits) == 1:
                result[out.name] = hits[0]
                left.remove(hits[0])
    return result


class DdcWriter:
    """Applies brightness in the background, newest value per monitor wins."""

    def __init__(self, on_error=None):
        self._pending: dict[int, int] = {}
        self._cv = threading.Condition()
        self._busy = False
        self._on_error = on_error
        threading.Thread(target=self._loop, daemon=True).start()

    def set(self, mon: DdcMonitor, percent: int):
        value = round(percent * mon.maximum / 100)
        mon.current = value
        with self._cv:
            self._pending[mon.bus] = value
            self._cv.notify()

    def _loop(self):
        while True:
            with self._cv:
                while not self._pending:
                    self._busy = False
                    self._cv.notify_all()
                    self._cv.wait()
                self._busy = True
                bus, value = self._pending.popitem()
            try:
                res = subprocess.run(env=system_env(), args=["ddcutil", "--bus", str(bus), "--noverify",
                                      "setvcp", "10", str(value)],
                                     capture_output=True, text=True,
                                     timeout=TIMEOUT)
                if res.returncode != 0 and self._on_error:
                    self._on_error(f"DDC: monitor on i2c-{bus} didn't accept "
                                   "the brightness change")
            except (OSError, subprocess.SubprocessError):
                if self._on_error:
                    self._on_error("DDC: ddcutil failed")

    def flush(self, timeout=5.0):
        with self._cv:
            self._cv.wait_for(lambda: not self._pending and not self._busy,
                              timeout)
