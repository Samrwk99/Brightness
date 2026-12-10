from brightness_controller_linux import settings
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


def test_titles():
    from brightness_controller_linux.window import MainWindow
    o = lambda n, p=False, model="": Output(n, p, 0, 0, 1, 1, model=model)
    t = MainWindow._titles
    assert t([o("A", True)]) == ["A (Primary)"]
    assert t([o("A", True), o("B")]) == ["A (Primary)", "B (Secondary)"]
    assert t([o("A", True, model="Dell"), o("B", model="LG")]) == \
        ["A (Primary)", "B (Secondary)"]
    assert t([o("A", True), o("B"), o("C", model="LG")]) == ["A (Primary)", "B", "C"]
    assert t([o("A"), o("B")]) == ["A", "B"]
    assert t([o("A")]) == ["A"]


def test_temperature_mapping():
    from brightness_controller_linux.window import (TEMPERATURES, preset_percent,
                                                    temperature_for)
    assert preset_percent(TEMPERATURES["Default"]) == (100, 100, 100)
    assert temperature_for(preset_percent(TEMPERATURES["1900K Candle"])) == "1900K Candle"
    assert temperature_for((100, 50, 50)) == "Custom"


def test_old_profile_import(tmp_path):
    p = tmp_path / "settings"
    p.write_text("[primary]\nbrightness = 49\nred = 99\ngreen = 79\nblue = 59\n"
                 "source = HDMI-1\ntemperature = Default\nhas_secondary = True\n"
                 "[secondary]\nbrightness = 99\nred = 99\ngreen = 99\nblue = 99\n"
                 "source = DP-1\n")
    prof = settings.load_profile(p, ["DP-1", "HDMI-1"])
    assert prof["HDMI-1"]["brightness"] == 50 and prof["HDMI-1"]["green"] == 80
    assert prof["DP-1"]["brightness"] == 100
    settings.save_profile(p, prof)
    assert settings.load_profile(p, []) == prof
