"""The shell scripts: syntax, distro detection, and lists that must agree
with deps.py."""
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from brightness_controller_linux import deps  # noqa: E402

SCRIPTS = ["run.sh", "build.sh", "install.sh", "scripts/distro.sh",
           "scripts/install_python.sh", "scripts/install_qt.sh", "scripts/lock.sh"]


@pytest.mark.parametrize("script", SCRIPTS)
def test_syntax(script):
    subprocess.run(["bash", "-n", os.path.join(ROOT, script)], check=True)


def family(tmp_path, os_release: str) -> str:
    f = tmp_path / "os-release"
    f.write_text(os_release)
    empty = tmp_path / "bin"
    empty.mkdir(exist_ok=True)
    out = subprocess.run(
        ["/bin/bash", "-c", f"source {ROOT}/scripts/distro.sh; detect_family"],
        env={"PATH": str(empty), "BC_OS_RELEASE": str(f)},
        capture_output=True, text=True, check=True)
    return out.stdout.strip()


@pytest.mark.parametrize("os_release, expected", [
    ('ID=debian', "debian"),
    ('ID=ubuntu\nID_LIKE=debian', "debian"),
    ('ID=linuxmint\nID_LIKE="ubuntu debian"', "debian"),
    ('ID=pop\nID_LIKE="ubuntu debian"', "debian"),
    ('ID=devuan', "debian"),
    ('ID=arch', "arch"),
    ('ID=manjaro\nID_LIKE=arch', "arch"),
    ('ID=endeavouros\nID_LIKE=arch', "arch"),
    ('ID=artix', "arch"),
    ('ID=cachyos', "arch"),
    ('ID=fedora', "fedora"),
    ('ID=nobara\nID_LIKE="rhel centos fedora"', "fedora"),
    ('ID=rocky\nID_LIKE="rhel centos fedora"', "fedora"),
    ('ID=almalinux', "fedora"),
    ('ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"', "opensuse"),
    ('ID="opensuse-leap"', "opensuse"),
    ('ID=sles', "opensuse"),
    ('ID=gentoo', "gentoo"),
    ('ID=calculate\nID_LIKE=gentoo', "gentoo"),
    ('ID=funtoo', "gentoo"),
    ('ID=slackware', "slackware"),
    ('ID=salix\nID_LIKE=slackware', "slackware"),
    ('ID=alpine', "alpine"),
    ('ID=postmarketos\nID_LIKE=alpine', "alpine"),
    ('ID=nixos', "nixos"),
    ('ID="void"', "void"),
    ('ID=somethingnew', "other"),
    ('ID=somethingnew\nID_LIKE=arch', "arch"),
])
def test_detect_family(tmp_path, os_release, expected):
    assert family(tmp_path, os_release + "\n") == expected


def test_nix_deps_json_up_to_date():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import gen_nix_deps
    path = os.path.join(ROOT, "packaging", "nix", "deps.json")
    assert open(path).read() == gen_nix_deps.text(), \
        "run scripts/gen_nix_deps.py"
    assert json.loads(gen_nix_deps.text())["runtime"]


def test_every_family_has_package_lists():
    for fam in ("debian", "arch", "fedora", "opensuse", "gentoo", "slackware",
                "alpine", "void", "nixos"):
        assert deps.RUNTIME_PACKAGES[fam] and fam in deps.XRANDR_PACKAGE
        out = subprocess.run(["bash", "-c", f"source {ROOT}/scripts/distro.sh; "
                              f"build_packages {fam}"],
                             capture_output=True, text=True, check=True).stdout
        assert out.split(), fam
    for fam in ("debian", "arch", "fedora", "opensuse", "gentoo", "slackware",
                "void", "nixos"):
        assert deps.SOURCE_PACKAGES["qt6"][fam] and deps.SOURCE_PACKAGES["qt5"][fam]
    for fam in ("alpine", "void"):      # musl: system Qt build
        assert deps.SYSTEM_QT_PACKAGES["qt6"][fam] and deps.SYSTEM_QT_PACKAGES["qt5"][fam]
