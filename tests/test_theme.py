from brightness_controller_linux import theme


def test_resolve(monkeypatch):
    assert theme.resolve(theme.LIGHT) == theme.LIGHT
    assert theme.resolve(theme.DARK) == theme.DARK
    assert theme.resolve("nonsense") == theme.LIGHT
    monkeypatch.setenv("GTK_THEME", "Adwaita:dark")
    assert theme.resolve(theme.SYSTEM) == theme.DARK
    monkeypatch.setenv("GTK_THEME", "Matcha-sea")
    assert theme.resolve(theme.SYSTEM) == theme.LIGHT


def test_system_reads_gtk_settings(monkeypatch, tmp_path):
    monkeypatch.delenv("GTK_THEME", raising=False)
    monkeypatch.setattr(theme, "_run", lambda *a: "")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "gtk-3.0").mkdir()
    ini = tmp_path / "gtk-3.0" / "settings.ini"
    ini.write_text("[Settings]\ngtk-theme-name=Arc-Dark\n")
    assert theme.system_prefers_dark()
    ini.write_text("[Settings]\ngtk-theme-name=Arc\n")
    assert not theme.system_prefers_dark()
