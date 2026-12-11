from brightness_controller_linux import deps


def test_package_lists_cover_every_family():
    for family in ("debian", "arch", "fedora", "opensuse"):
        pkgs = deps.RUNTIME_PACKAGES[family]
        assert pkgs and deps.XRANDR_PACKAGE[family] in pkgs
        assert len(pkgs) == len(set(pkgs))


def test_cli_packages(capsys):
    assert deps.main(["packages", "arch"]) == 0
    assert "xorg-xrandr" in capsys.readouterr().out.split()
    assert deps.main(["version"]) == 0
    assert capsys.readouterr().out.strip() == deps.VERSION


def test_report_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(deps, "check", lambda: ([], [], []))
    assert deps.report(verbose=True) == 0
    assert "all dependencies found" in capsys.readouterr().out
    monkeypatch.setattr(deps, "check", lambda: ([], ["no X11"], []))
    assert deps.report(verbose=False) == 2
    monkeypatch.setattr(deps, "check", lambda: (["libGL.so.1  OpenGL"], [], []))
    assert deps.report(verbose=False) == 1
    assert "libGL.so.1" in capsys.readouterr().err


def test_missing_library_is_reported(monkeypatch):
    monkeypatch.setattr(deps, "qt_missing_libs", lambda qt=None: ["libdefinitely-missing.so.9"])
    monkeypatch.setattr(deps.sys, "frozen", False, raising=False)
    missing, _session, _notes = deps.check()
    assert any("libdefinitely-missing.so.9" in m for m in missing)


def _fake_tags(monkeypatch, platforms):
    from pip._vendor.packaging.tags import Tag
    from pip._vendor.packaging.utils import parse_wheel_filename
    tags = [Tag("cp315", abi, p) for p in platforms for abi in ("cp315", "abi3", "none")]
    tags += [Tag(i, "abi3", p) for p in platforms for i in ("cp310", "cp38")]
    tags += [Tag("py3", "none", p) for p in platforms]
    monkeypatch.setattr(deps, "_tags", lambda: (tags, parse_wheel_filename))


def test_qt_supported_is_detected_from_the_lock(monkeypatch):
    # A current glibc x86_64 system takes every manylinux wheel up to 2.39.
    _fake_tags(monkeypatch, [f"manylinux_2_{n}_x86_64" for n in range(39, 4, -1)]
               + ["manylinux2014_x86_64", "manylinux1_x86_64", "linux_x86_64"])
    assert deps.qt_supported("qt6") == (True, "")
    assert deps.qt_supported("qt5") == (True, "")
    # An older one (glibc 2.31): Qt6's wheels don't fit, Qt5's do.
    _fake_tags(monkeypatch, [f"manylinux_2_{n}_x86_64" for n in range(31, 4, -1)]
               + ["manylinux2014_x86_64", "linux_x86_64"])
    ok, why = deps.qt_supported("qt6")
    assert not ok and "manylinux_2_31_x86_64" in why and "manylinux_2_34_x86_64" in why
    assert deps.qt_supported("qt5")[0]
    # musl: nothing fits.
    _fake_tags(monkeypatch, ["musllinux_1_2_x86_64", "linux_x86_64"])
    assert not deps.qt_supported("qt6")[0] and not deps.qt_supported("qt5")[0]


def test_qt_missing_libs_runs_ldd():
    # In this test environment the installed Qt has everything it needs.
    assert deps.qt_missing_libs() == []


def test_source_packages_per_qt():
    for family in ("debian", "arch", "fedora", "opensuse"):
        six, five = deps.SOURCE_PACKAGES["qt6"][family], deps.SOURCE_PACKAGES["qt5"][family]
        assert len(six) == len(set(six)) and len(five) == len(set(five))
        assert set(six) != set(five)
