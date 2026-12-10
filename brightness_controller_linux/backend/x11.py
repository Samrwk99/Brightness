"""Read and set monitor brightness/colour through X11 RandR gamma ramps.

Talks to the X server directly through libXrandr (installed with xrandr), so a
change is a single fast request: no xrandr process per slider step, and no
output re-probing (a plain ``xrandr`` call re-probes every connector, which
can blank some monitors for a moment).

Ramps use the same formula as ``xrandr --brightness B --gamma R:G:B``:
    value(x) = min(x ** (1 / gamma) * brightness, 1)        for x in [0, 1]
so settings made here and with the xrandr command are interchangeable.

If libX11/libXrandr can't be loaded, ``XrandrCli`` does the same through the
``xrandr --current`` command instead (slower, but works).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import math
import re
import subprocess
import threading
from ctypes import (CFUNCTYPE, POINTER, Structure, byref, c_char_p, c_int,
                    c_long, c_ubyte, c_uint, c_ulong, c_ushort, c_void_p)
from dataclasses import dataclass, field
from brightness_controller_linux.util.sysenv import system_env

DEFAULT = (1.0, 1.0, 1.0, 1.0)  # brightness, red gamma, green gamma, blue gamma


@dataclass
class Output:
    """One monitor that is in use (has a CRTC)."""
    name: str                  # connector name, e.g. "HDMI-1"
    primary: bool
    x: int
    y: int
    width: int
    height: int
    model: str = ""            # monitor model from EDID, e.g. "DELL U2415"
    vendor: str = ""           # 3-letter EDID manufacturer id, e.g. "DEL"
    serial: str = ""           # EDID serial string (may be empty)
    gamma_ok: bool = True      # False if the output has no adjustable gamma
    crtc: int = 0
    extra: dict = field(default_factory=dict, repr=False)

    @property
    def label(self) -> str:
        return f"{self.model} ({self.name})" if self.model else self.name


def parse_edid(data: bytes) -> tuple[str, str, str]:
    """Return (vendor, model name, serial string) from an EDID block."""
    if len(data) < 128 or data[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return "", "", ""
    w = (data[8] << 8) | data[9]
    vendor = "".join(chr(((w >> s) & 31) + 64) for s in (10, 5, 0))
    model = serial = ""
    for off in (54, 72, 90, 108):
        d = data[off:off + 18]
        if d[0] == 0 and d[1] == 0 and d[3] in (0xFC, 0xFF):
            text = d[5:18].decode("cp437", "replace").split("\n")[0].strip()
            if d[3] == 0xFC:
                model = text
            else:
                serial = text
    return vendor, model, serial


def ramp(size: int, gamma: float, brightness: float) -> list[int]:
    """Gamma ramp exactly as xrandr builds it."""
    if size < 2:
        return [65535] * size
    last = size - 1
    if gamma == 1.0 and brightness == 1.0:
        return [int(i / last * 65535.0) for i in range(size)]
    exp = 1.0 / max(gamma, 0.01)
    return [int(min((i / last) ** exp * brightness, 1.0) * 65535.0)
            for i in range(size)]


def read_ramps(red, green, blue, size: int) -> tuple[float, float, float, float]:
    """Estimate (brightness, r, g, b gamma) from ramps built by ramp()."""
    if size < 2:
        return DEFAULT
    last = size - 1
    b = max(red[last], green[last], blue[last]) / 65535.0
    if b < 0.0001:
        return (0.0, 1.0, 1.0, 1.0)

    def channel(arr) -> float:
        # Highest unclamped point gives the best resolution; use the middle of it.
        top = last
        while top > 1 and arr[top] >= 65535:
            top -= 1
        i = max(1, top // 2)
        v = arr[i] / 65535.0
        if v <= 0:
            return 0.01
        e = math.log(v / b) / math.log(i / last)
        return 1.0 / e if e > 0 else 1.0

    return (b, channel(red), channel(green), channel(blue))


# ---------------------------------------------------------------- ctypes RandR
class _ScreenResources(Structure):
    _fields_ = [("timestamp", c_ulong), ("configTimestamp", c_ulong),
                ("ncrtc", c_int), ("crtcs", POINTER(c_ulong)),
                ("noutput", c_int), ("outputs", POINTER(c_ulong)),
                ("nmode", c_int), ("modes", c_void_p)]


class _OutputInfo(Structure):
    _fields_ = [("timestamp", c_ulong), ("crtc", c_ulong),
                ("name", c_char_p), ("nameLen", c_int),
                ("mm_width", c_ulong), ("mm_height", c_ulong),
                ("connection", c_ushort), ("subpixel_order", c_ushort),
                ("ncrtc", c_int), ("crtcs", POINTER(c_ulong)),
                ("nclone", c_int), ("clones", POINTER(c_ulong)),
                ("nmode", c_int), ("npreferred", c_int),
                ("modes", POINTER(c_ulong))]


class _CrtcInfo(Structure):
    _fields_ = [("timestamp", c_ulong), ("x", c_int), ("y", c_int),
                ("width", c_uint), ("height", c_uint), ("mode", c_ulong),
                ("rotation", c_ushort), ("noutput", c_int),
                ("outputs", POINTER(c_ulong)), ("rotations", c_ushort),
                ("npossible", c_int), ("possible", POINTER(c_ulong))]


class _CrtcGamma(Structure):
    _fields_ = [("size", c_int), ("red", POINTER(c_ushort)),
                ("green", POINTER(c_ushort)), ("blue", POINTER(c_ushort))]


_ERROR_HANDLER = CFUNCTYPE(c_int, c_void_p, c_void_p)


class XRandR:
    """In-process RandR access. Use from the GUI thread only."""

    def __init__(self):
        x11 = ctypes.util.find_library("X11")
        xrr = ctypes.util.find_library("Xrandr")
        if not x11 or not xrr:
            raise OSError("libX11/libXrandr not found")
        self.x = x = ctypes.CDLL(x11)
        self.r = r = ctypes.CDLL(xrr)

        x.XOpenDisplay.restype = c_void_p
        x.XOpenDisplay.argtypes = [c_char_p]
        x.XDefaultRootWindow.restype = c_ulong
        x.XDefaultRootWindow.argtypes = [c_void_p]
        x.XCloseDisplay.argtypes = [c_void_p]
        x.XFlush.argtypes = [c_void_p]
        x.XSync.argtypes = [c_void_p, c_int]
        x.XFree.argtypes = [c_void_p]
        x.XInternAtom.restype = c_ulong
        x.XInternAtom.argtypes = [c_void_p, c_char_p, c_int]
        x.XSetErrorHandler.restype = c_void_p
        x.XSetErrorHandler.argtypes = [_ERROR_HANDLER]
        x.XConnectionNumber.restype = c_int
        x.XConnectionNumber.argtypes = [c_void_p]
        x.XPending.restype = c_int
        x.XPending.argtypes = [c_void_p]
        x.XNextEvent.argtypes = [c_void_p, c_void_p]

        r.XRRQueryExtension.argtypes = [c_void_p, POINTER(c_int), POINTER(c_int)]
        r.XRRQueryVersion.argtypes = [c_void_p, POINTER(c_int), POINTER(c_int)]
        r.XRRGetScreenResourcesCurrent.restype = POINTER(_ScreenResources)
        r.XRRGetScreenResourcesCurrent.argtypes = [c_void_p, c_ulong]
        r.XRRFreeScreenResources.argtypes = [POINTER(_ScreenResources)]
        r.XRRGetOutputInfo.restype = POINTER(_OutputInfo)
        r.XRRGetOutputInfo.argtypes = [c_void_p, POINTER(_ScreenResources), c_ulong]
        r.XRRFreeOutputInfo.argtypes = [POINTER(_OutputInfo)]
        r.XRRGetCrtcInfo.restype = POINTER(_CrtcInfo)
        r.XRRGetCrtcInfo.argtypes = [c_void_p, POINTER(_ScreenResources), c_ulong]
        r.XRRFreeCrtcInfo.argtypes = [POINTER(_CrtcInfo)]
        r.XRRGetOutputPrimary.restype = c_ulong
        r.XRRGetOutputPrimary.argtypes = [c_void_p, c_ulong]
        r.XRRGetCrtcGammaSize.restype = c_int
        r.XRRGetCrtcGammaSize.argtypes = [c_void_p, c_ulong]
        r.XRRGetCrtcGamma.restype = POINTER(_CrtcGamma)
        r.XRRGetCrtcGamma.argtypes = [c_void_p, c_ulong]
        r.XRRAllocGamma.restype = POINTER(_CrtcGamma)
        r.XRRAllocGamma.argtypes = [c_int]
        r.XRRSetCrtcGamma.argtypes = [c_void_p, c_ulong, POINTER(_CrtcGamma)]
        r.XRRFreeGamma.argtypes = [POINTER(_CrtcGamma)]
        r.XRRSelectInput.argtypes = [c_void_p, c_ulong, c_int]
        r.XRRGetOutputProperty.restype = c_int
        r.XRRGetOutputProperty.argtypes = [
            c_void_p, c_ulong, c_ulong, c_long, c_long, c_int, c_int, c_ulong,
            POINTER(c_ulong), POINTER(c_int), POINTER(c_ulong),
            POINTER(c_ulong), POINTER(POINTER(c_ubyte))]

        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            raise OSError("cannot open X display (is this an X11 session?)")
        ev, er = c_int(), c_int()
        if not r.XRRQueryExtension(self.dpy, byref(ev), byref(er)):
            raise OSError("X server has no RandR extension")
        major, minor = c_int(), c_int()
        r.XRRQueryVersion(self.dpy, byref(major), byref(minor))
        if (major.value, minor.value) < (1, 3):
            raise OSError("RandR 1.3 or newer is needed")

        # A monitor can vanish between two requests; X errors must not kill us
        # (Xlib's default handler exits the process).
        self._errors = 0

        def _on_error(_dpy, _event):
            self._errors += 1
            return 0
        self._handler = _ERROR_HANDLER(_on_error)
        x.XSetErrorHandler(self._handler)

        self.root = x.XDefaultRootWindow(self.dpy)
        self.edid_atoms = [a for a in (x.XInternAtom(self.dpy, b"EDID", 1),
                                       x.XInternAtom(self.dpy, b"EdidData", 1)) if a]
        self._outputs: dict[str, Output] = {}
        self._gamma_buf: dict[int, ctypes._Pointer] = {}

    # ---- change notifications
    def watch(self) -> int:
        """Ask the X server for monitor change events (added, removed,
        switched on/off, moved, primary changed). Returns a file descriptor
        that becomes readable when one arrives; then call drain_events()."""
        screen_change, crtc_change, output_change = 1, 2, 4
        self.r.XRRSelectInput(self.dpy, self.root,
                              screen_change | crtc_change | output_change)
        self.x.XFlush(self.dpy)
        self._event = ctypes.create_string_buffer(256)   # XEvent is 192 bytes
        return self.x.XConnectionNumber(self.dpy)

    def drain_events(self) -> int:
        n = 0
        while self.x.XPending(self.dpy):
            self.x.XNextEvent(self.dpy, self._event)
            n += 1
        return n

    # ---- queries
    def outputs(self) -> list[Output]:
        """Active outputs (in use, with a CRTC), primary first, then left to right."""
        x, r, dpy = self.x, self.r, self.dpy
        res = r.XRRGetScreenResourcesCurrent(dpy, self.root)
        if not res:
            return []
        found: list[Output] = []
        try:
            primary = r.XRRGetOutputPrimary(dpy, self.root)
            for i in range(res.contents.noutput):
                oid = res.contents.outputs[i]
                oi = r.XRRGetOutputInfo(dpy, res, oid)
                if not oi:
                    continue
                try:
                    crtc = oi.contents.crtc
                    if not crtc:
                        continue  # connected but switched off / not in use
                    name = oi.contents.name.decode(errors="replace")
                finally:
                    r.XRRFreeOutputInfo(oi)
                ci = r.XRRGetCrtcInfo(dpy, res, crtc)
                if not ci:
                    continue
                try:
                    c = ci.contents
                    if not c.mode or c.width == 0:
                        continue
                    out = Output(name=name, primary=(oid == primary), x=c.x,
                                 y=c.y, width=c.width, height=c.height,
                                 crtc=crtc)
                finally:
                    r.XRRFreeCrtcInfo(ci)
                out.vendor, out.model, out.serial = parse_edid(self._edid(oid))
                out.gamma_ok = r.XRRGetCrtcGammaSize(dpy, crtc) >= 2
                found.append(out)
        finally:
            r.XRRFreeScreenResources(res)
        found.sort(key=lambda o: (not o.primary, o.x, o.y, o.name))
        self._outputs = {o.name: o for o in found}
        return found

    def _edid(self, oid: int) -> bytes:
        r = self.r
        for atom in self.edid_atoms:
            actual_type, actual_format = c_ulong(), c_int()
            nitems, after = c_ulong(), c_ulong()
            data = POINTER(c_ubyte)()
            ok = r.XRRGetOutputProperty(
                self.dpy, oid, atom, 0, 128, 0, 0, 0, byref(actual_type),
                byref(actual_format), byref(nitems), byref(after), byref(data))
            if ok == 0 and data:
                try:
                    if actual_format.value == 8 and nitems.value:
                        return bytes(data[:nitems.value])
                finally:
                    self.x.XFree(data)
        return b""

    def get(self, name: str) -> tuple[float, float, float, float]:
        """Current (brightness, red, green, blue gamma) of an output."""
        out = self._outputs.get(name)
        if not out or not out.gamma_ok:
            return DEFAULT
        g = self.r.XRRGetCrtcGamma(self.dpy, out.crtc)
        if not g:
            return DEFAULT
        try:
            n = g.contents.size
            red = g.contents.red[:n]
            green = g.contents.green[:n]
            blue = g.contents.blue[:n]
        finally:
            self.r.XRRFreeGamma(g)
        return read_ramps(red, green, blue, n)

    # ---- changes
    def set(self, name: str, brightness: float, red: float, green: float,
            blue: float) -> bool:
        out = self._outputs.get(name)
        if not out or not out.gamma_ok:
            return False
        r = self.r
        buf = self._gamma_buf.get(out.crtc)
        if buf is None:
            size = r.XRRGetCrtcGammaSize(self.dpy, out.crtc)
            if size < 2:
                return False
            buf = r.XRRAllocGamma(size)
            if not buf:
                return False
            self._gamma_buf[out.crtc] = buf
        g = buf.contents
        n = g.size
        for arr, val in ((g.red, red), (g.green, green), (g.blue, blue)):
            values = ramp(n, val, brightness)
            (c_ushort * n).from_address(ctypes.addressof(arr.contents))[:] = values
        self._errors = 0
        r.XRRSetCrtcGamma(self.dpy, out.crtc, buf)
        self.x.XFlush(self.dpy)
        return True

    def flush(self):
        self.x.XSync(self.dpy, 0)

    def forget_crtcs(self):
        """Call after monitors change: CRTC gamma sizes may differ."""
        for buf in self._gamma_buf.values():
            self.r.XRRFreeGamma(buf)
        self._gamma_buf.clear()

    def close(self):
        self.forget_crtcs()
        if self.dpy:
            self.x.XCloseDisplay(self.dpy)
            self.dpy = None


# ------------------------------------------------------------- xrandr fallback
class XrandrCli:
    """Same interface as XRandR, using the xrandr command (fallback only)."""

    def watch(self):
        return None      # no events: Qt's screen signals are used instead

    def drain_events(self):
        return 0

    _head = re.compile(r"^(\S+) (connected|disconnected)( primary)? "
                       r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)")

    def __init__(self):
        self._values: dict[str, tuple[float, float, float, float]] = {}
        self._outputs: dict[str, Output] = {}
        self._pending: dict[str, tuple] = {}
        self._busy = False
        self._cv = threading.Condition()
        threading.Thread(target=self._worker, daemon=True).start()

    def outputs(self) -> list[Output]:
        text = subprocess.run(env=system_env(), args=["xrandr", "--current", "--verbose"],
                              capture_output=True, text=True).stdout
        found, values = [], {}
        cur = None
        edid_hex: list[str] | None = None
        gamma = (1.0, 1.0, 1.0)
        for line in text.splitlines():
            m = self._head.match(line)
            if m or (line and not line[0].isspace()):
                cur = None
                edid_hex = None
                if m:
                    cur = Output(name=m[1], primary=bool(m[3]), x=int(m[6]),
                                 y=int(m[7]), width=int(m[4]), height=int(m[5]))
                    found.append(cur)
                continue
            if cur is None:
                continue
            s = line.strip()
            if edid_hex is not None:
                if re.fullmatch(r"[0-9a-f]{32}", s):
                    edid_hex.append(s)
                    continue
                cur.vendor, cur.model, cur.serial = parse_edid(
                    bytes.fromhex("".join(edid_hex)))
                edid_hex = None
            if s == "EDID:":
                edid_hex = []
            elif s.startswith("Gamma:"):
                # xrandr prints the ramp exponent, i.e. 1/gamma.
                parts = [float(p) for p in s.split()[1].split(":")]
                gamma = tuple(1.0 / p if p > 0 else 1.0 for p in parts)
            elif s.startswith("Brightness:"):
                values[cur.name] = (float(s.split()[1]), *gamma)
        found.sort(key=lambda o: (not o.primary, o.x, o.y, o.name))
        self._outputs = {o.name: o for o in found}
        self._values.update(values)
        return found

    def get(self, name):
        return self._values.get(name, DEFAULT)

    def set(self, name, brightness, red, green, blue):
        if name not in self._outputs:
            return False
        self._values[name] = (brightness, red, green, blue)
        with self._cv:
            self._pending[name] = (brightness, red, green, blue)
            self._cv.notify()
        return True

    def _worker(self):
        while True:
            with self._cv:
                while not self._pending:
                    self._busy = False
                    self._cv.notify_all()
                    self._cv.wait()
                self._busy = True
                name, (b, r, g, bl) = self._pending.popitem()
            subprocess.run(env=system_env(), args=["xrandr", "--current", "--output", name,
                            "--brightness", f"{b:.3f}",
                            "--gamma", f"{r:.3f}:{g:.3f}:{bl:.3f}"],
                           capture_output=True)

    def flush(self):
        """Wait (up to 5 s) until every queued change has been applied."""
        with self._cv:
            self._cv.wait_for(lambda: not self._pending and not self._busy, 5)

    def forget_crtcs(self):
        pass

    def close(self):
        pass


def open_backend():
    """Fast in-process backend, or the xrandr command if that isn't possible."""
    try:
        return XRandR()
    except OSError:
        return XrandrCli()
