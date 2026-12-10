"""Preferences and saved profiles, stored in ~/.config/brightness_controller/."""
from __future__ import annotations

import configparser
import json
import os
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) \
    / "brightness_controller"
PREFS_FILE = CONFIG_DIR / "preferences.json"
DEFAULT_PROFILE = CONFIG_DIR / "settings"   # same path as older versions

# Profile: {output name: {"brightness": %, "red": %, "green": %, "blue": %,
#                         "temperature": name}}
Profile = dict[str, dict]


def load_prefs() -> dict:
    try:
        data = json.loads(PREFS_FILE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(prefs: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PREFS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(prefs, indent=2))
    tmp.replace(PREFS_FILE)


def save_profile(path: str | Path, profile: Profile) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps({"version": 2, "outputs": profile},
                                     indent=2))


def load_profile(path: str | Path, order: list[str]) -> Profile:
    """Read a profile. `order` = current outputs, primary first: used to place
    profiles from older versions, which stored 'primary'/'secondary' only."""
    text = Path(path).read_text()
    try:
        data = json.loads(text)
        outs = data.get("outputs", {}) if isinstance(data, dict) else {}
        return {k: v for k, v in outs.items() if isinstance(v, dict)}
    except ValueError:
        pass
    # Old INI format: sliders 0..99, 'source' = output name.
    cfg = configparser.RawConfigParser()
    cfg.read_string(text)
    profile: Profile = {}
    temperature = cfg.get("primary", "temperature", fallback="Default")
    for idx, section in enumerate(("primary", "secondary")):
        if not cfg.has_section(section):
            continue
        name = cfg.get(section, "source", fallback="")
        if name in ("", "Default") or name not in order:
            if idx >= len(order):
                continue
            name = order[idx]
        try:
            profile[name] = {k: cfg.getint(section, k) + 1
                             for k in ("brightness", "red", "green", "blue")}
        except (ValueError, configparser.Error):
            continue
        profile[name]["temperature"] = temperature
    return profile
