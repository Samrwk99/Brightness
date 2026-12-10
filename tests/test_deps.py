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
    monkeypatch.setattr(deps, "SOURCE_LIBS", {"libdefinitely-missing.so.9": "test"})
    monkeypatch.setattr(deps.sys, "frozen", False, raising=False)
    missing, _session, _notes = deps.check()
    assert any("libdefinitely-missing.so.9" in m for m in missing)
