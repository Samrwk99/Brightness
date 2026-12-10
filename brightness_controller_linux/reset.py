"""Reset every monitor in use to default brightness and colours.

Run with ``./run.sh --reset`` (or the ``brightness-reset`` command).
"""
from brightness_controller_linux.backend.x11 import open_backend


def main():
    backend = open_backend()
    for out in backend.outputs():
        backend.set(out.name, 1.0, 1.0, 1.0, 1.0)
    backend.flush()
    backend.close()


if __name__ == "__main__":
    main()
