from brightness_controller_linux.backend import ddc
from brightness_controller_linux.backend.x11 import Output, parse_edid, ramp, read_ramps


def make_edid(vendor="DEL", model="DELL U2415", serial="7MT0167"):
    e = bytearray(128)
    e[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    w = sum((ord(c) - 64) << s for c, s in zip(vendor, (10, 5, 0)))
    e[8], e[9] = w >> 8, w & 0xFF
    for off, tag, text in ((72, 0xFC, model), (90, 0xFF, serial)):
        e[off + 3] = tag
        e[off + 5:off + 18] = (text + "\n").ljust(13).encode()[:13]
    return bytes(e)


def test_parse_edid():
    assert parse_edid(make_edid()) == ("DEL", "DELL U2415", "7MT0167")
    assert parse_edid(b"junk") == ("", "", "")


def test_ramp_matches_xrandr_identity():
    r = ramp(256, 1.0, 1.0)
    assert r[0] == 0 and r[-1] == 65535 and r[128] == int(128 / 255 * 65535)


def test_ramp_roundtrip():
    for b, rg, gg, bg in ((0.5, 1.0, 0.8, 0.6), (0.37, 0.9, 0.7, 0.55),
                          (1.0, 1.0, 1.0, 1.0), (0.05, 0.3, 1.0, 0.01)):
        for size in (256, 1024):
            got = read_ramps(ramp(size, rg, b), ramp(size, gg, b),
                             ramp(size, bg, b), size)
            assert [round(v * 100) for v in got] == \
                [round(v * 100) for v in (b, rg, gg, bg)]


DETECT = """Invalid display
   I2C bus:  /dev/i2c-3
   DRM connector: card0-eDP-1
   Monitor: AUO:Laptop:

Display 1
   I2C bus:  /dev/i2c-7
   DRM connector:  card1-DP-2
   Monitor:  DEL:DELL U2415:7MT0167

Display 2
   I2C bus:  /dev/i2c-9
   Monitor:  GSM:LG ULTRAGEAR:105NT
"""


def test_ddc_parse_and_match():
    mons = ddc.parse_detect(DETECT)
    assert [(m.bus, m.connector, m.model) for m in mons] == \
        [(7, "DP-2", "DELL U2415"), (9, "", "LG ULTRAGEAR")]
    assert ddc.parse_getvcp("VCP 10 C 60 100") == (60, 100)
    assert ddc.parse_getvcp("garbage") is None
    outs = [Output("DP-2", True, 0, 0, 1, 1),
            Output("HDMI-A-0", False, 1, 0, 1, 1, model="LG ULTRAGEAR", vendor="GSM"),
            Output("eDP-1", False, 2, 0, 1, 1)]
    m = ddc.match(mons, outs)
    assert m["DP-2"].bus == 7 and m["HDMI-A-0"].bus == 9 and "eDP-1" not in m
