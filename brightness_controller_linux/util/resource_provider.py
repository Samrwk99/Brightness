from pathlib import Path


def icon_path() -> str:
    """Path of the app icon (works from source and from PyInstaller builds)."""
    return str(Path(__file__).resolve().parent.parent / "icons" / "brightness-controller.svg")
