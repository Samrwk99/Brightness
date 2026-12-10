"""Reset every detected display back to full brightness (xrandr --brightness 1).

Replaces the old standalone ``brightness-reset`` script, which used a broken
relative import. Run it with the ``brightness-reset`` command.
"""
import subprocess

from brightness_controller_linux.util import check_displays


def main():
    for device in check_displays.detect_display_devices():
        subprocess.run(["xrandr", "--output", device, "--brightness", "1"],
                       check=False)


if __name__ == "__main__":
    main()
