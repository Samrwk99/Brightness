#!/usr/bin/env bash
# Open Qt5, Qt6 and GTK sample windows side by side, to compare how each
# toolkit looks with your current settings (theme, fonts, scaling).
#
#   scripts/compare_toolkits.sh          Qt5 = the app's bundled Qt (as now)
#   scripts/compare_toolkits.sh --qt5ct  Qt5 = bundled Qt + your system's qt5ct
#
# Left: Qt5 (what Brightness Controller uses)   Middle: Qt6 (your system's)
# Right: GTK 3 (what Thunar uses). A toolkit that isn't installed is skipped
# and its column stays empty. Close the windows (or Ctrl+C) to finish.
# Set PYTHON=/path/to/python3 to use another system Python for Qt6/GTK.
set -uo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
py=${PYTHON:-python3}
qt5_args=()
[[ "${1:-}" == "--qt5ct" ]] && qt5_args=(--qt5ct)
pids=()

# Qt5: the app's bundled Qt if run.sh has set up .venv, else the system's PyQt5.
if [[ -x .venv/bin/python ]]; then
    .venv/bin/python scripts/qt_sample.py --slot 0 "${qt5_args[@]}" & pids+=($!)
elif "$py" -c 'import PyQt5.QtWidgets' 2>/dev/null; then
    echo "Qt5: no .venv here (run ./run.sh --setup), using your system's PyQt5"
    "$py" scripts/qt_sample.py --slot 0 "${qt5_args[@]}" & pids+=($!)
else
    echo "Qt5: skipped (run ./run.sh --setup first)"
fi

# Qt6: the system's PyQt6.
if "$py" -c 'import PyQt6.QtWidgets' 2>/dev/null; then
    "$py" scripts/qt_sample.py --qt6 --slot 1 & pids+=($!)
else
    echo "Qt6: skipped, PyQt6 not installed for $py" \
         "(Arch/Manjaro: python-pyqt6, Debian/Ubuntu: python3-pyqt6," \
         "Fedora: python3-pyqt6, openSUSE: python3-qt6)"
fi

# GTK 3: the system's PyGObject.
if "$py" -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null; then
    "$py" scripts/gtk_sample.py --slot 2 & pids+=($!)
else
    echo "GTK: skipped, PyGObject/GTK 3 not installed for $py" \
         "(Arch/Manjaro: python-gobject gtk3, Debian/Ubuntu: python3-gi gir1.2-gtk-3.0," \
         "Fedora: python3-gobject gtk3, openSUSE: python3-gobject-Gdk typelib-1_0-Gtk-3_0)"
fi

((${#pids[@]})) || { echo "nothing to show"; exit 1; }
trap 'kill "${pids[@]}" 2>/dev/null' INT TERM

# Line the windows up left to right by their real widths (needs xdotool).
if command -v xdotool >/dev/null; then
    names=("Qt5 sample" "Qt6 sample" "GTK sample")
    for _ in $(seq 1 50); do         # wait (up to 10 s) for the windows to appear
        shown=0
        for n in "${names[@]}"; do
            xdotool search --onlyvisible --name "^$n\$" >/dev/null 2>&1 && shown=$((shown + 1))
        done
        ((shown >= ${#pids[@]})) && break
        sleep 0.2
    done
    sleep 0.5
    x=0
    for n in "${names[@]}"; do
        w=$(xdotool search --onlyvisible --name "^$n\$" 2>/dev/null | head -1)
        [[ -n $w ]] || continue
        xdotool windowmove "$w" "$x" 0
        width=$(xdotool getwindowgeometry --shell "$w" | sed -n 's/^WIDTH=//p')
        x=$((x + width + 12))
    done
else
    echo "(install xdotool to have the windows lined up side by side automatically)"
fi
wait
