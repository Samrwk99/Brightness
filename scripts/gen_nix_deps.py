#!/usr/bin/env python3
"""Write packaging/nix/deps.json from deps.py and scripts/distro.sh, so the Nix
files (which can't read Python) use the same package lists. Run after
changing either; tests/test_nix.py checks it's up to date."""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from brightness_controller_linux import deps  # noqa: E402


def build_packages() -> list[str]:
    out = subprocess.run(
        ["bash", "-c", "source scripts/distro.sh; build_packages nixos"],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return out.split()


def data() -> dict:
    return {
        "build": build_packages(),
        "libs": sorted(set(deps.SOURCE_PACKAGES["qt6"]["nixos"]) |
                       set(deps.SOURCE_PACKAGES["qt5"]["nixos"])),
        "runtime": deps.RUNTIME_PACKAGES["nixos"],
    }


def text() -> str:
    return json.dumps(data(), indent=2) + "\n"


if __name__ == "__main__":
    path = os.path.join(ROOT, "packaging", "nix", "deps.json")
    with open(path, "w") as f:
        f.write(text())
    print(f"wrote {path}")
