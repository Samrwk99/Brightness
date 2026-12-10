#!/usr/bin/env python3
"""Open a sample GTK 3 window (the toolkit Thunar and Xfce use) and show what
GTK is using (theme, font, DPI, scaling). Needs PyGObject + GTK 3
(Arch/Manjaro: python-gobject gtk3).

  python3 scripts/gtk_sample.py            open it
  python3 scripts/gtk_sample.py --slot N   place it in column N of 3
"""
import os
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

args = sys.argv[1:]
slot = int(args[args.index("--slot") + 1]) if "--slot" in args else None

win = Gtk.Window(title="GTK sample")
win.connect("destroy", Gtk.main_quit)
outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
win.add(outer)

menubar = Gtk.MenuBar()
for name in ("_File", "_Edit", "_View", "_Help"):
    item = Gtk.MenuItem.new_with_mnemonic(name)
    sub = Gtk.Menu()
    sub.append(Gtk.MenuItem(label="Example action"))
    item.set_submenu(sub)
    menubar.append(item)
outer.pack_start(menubar, False, False, 0)

frame = Gtk.Frame(label="Widgets")
frame.set_margin_start(8)
frame.set_margin_end(8)
frame.set_margin_top(8)
grid = Gtk.Grid(column_spacing=12, row_spacing=6)
grid.set_margin_start(8)
grid.set_margin_end(8)
grid.set_margin_top(8)
grid.set_margin_bottom(8)
frame.add(grid)
for col, label in enumerate(["Brightness", "R", "G", "B"]):
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, 0, 100, 1)
    scale.set_inverted(True)
    scale.set_value(100 - col * 20)
    scale.set_draw_value(False)
    scale.set_size_request(-1, 140)
    grid.attach(scale, col, 0, 1, 1)
    grid.attach(Gtk.Label(label=label), col, 1, 1, 1)
combo = Gtk.ComboBoxText()
for t in ("Default", "3200K Halogen", "Mixed"):
    combo.append_text(t)
combo.set_active(0)
grid.attach(combo, 0, 2, 4, 1)
grid.attach(Gtk.CheckButton(label="A checkbox"), 0, 3, 2, 1)
grid.attach(Gtk.RadioButton(label="A radio button"), 2, 3, 2, 1)
grid.attach(Gtk.Button(label="A button"), 0, 4, 2, 1)
grid.attach(Gtk.SpinButton.new_with_range(0, 100, 1), 2, 4, 2, 1)
entry = Gtk.Entry()
entry.set_text("Text field")
grid.attach(entry, 0, 5, 4, 1)
bar = Gtk.ProgressBar()
bar.set_fraction(0.6)
bar.set_show_text(True)
grid.attach(bar, 0, 6, 4, 1)
outer.pack_start(frame, False, False, 0)

settings = Gtk.Settings.get_default()
xft_dpi = settings.get_property("gtk-xft-dpi")
info = {
    "toolkit": f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}."
               f"{Gtk.get_micro_version()}",
    "theme": settings.get_property("gtk-theme-name"),
    "icon theme": settings.get_property("gtk-icon-theme-name"),
    "font": settings.get_property("gtk-font-name"),
    "Xft DPI": f"{xft_dpi / 1024:g}" if xft_dpi and xft_dpi > 0 else "(default)",
    "dark theme preferred": settings.get_property("gtk-application-prefer-dark-theme"),
}
for k in ("GDK_SCALE", "GDK_DPI_SCALE", "GTK_THEME"):
    if k in os.environ:
        info[k] = os.environ[k]

details = Gtk.Label(label="")
details.set_xalign(0)
details.set_line_wrap(True)
details.set_selectable(True)
details.set_margin_start(8)
details.set_margin_top(8)
outer.pack_start(details, False, False, 0)


def fill_details(*_):
    info["window scale factor"] = win.get_scale_factor()
    details.set_text("\n".join(f"{k}: {v}" for k, v in info.items()))
    print("--- GTK sample")
    for k, v in info.items():
        print(f"{k:28} {v}")
    return False


win.connect("realize", fill_details)
if slot is not None:                      # one column of three across the screen
    display = Gdk.Display.get_default()
    monitor = display.get_primary_monitor() or display.get_monitor(0)
    area = monitor.get_workarea()
    col_w = area.width // 3
    win.move(area.x + slot * col_w, area.y)
win.show_all()
Gtk.main()
