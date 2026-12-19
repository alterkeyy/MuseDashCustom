"""Find existing CustomAlbums directories without modifying Steam."""

import os
import re
import sys
from pathlib import Path


def roots():
    home = Path.home()
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"
            ) as key:
                yield Path(winreg.QueryValueEx(key, "SteamPath")[0])
        except OSError:
            pass
        yield (
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "Steam"
        )
    else:
        yield Path(os.environ.get("XDG_DATA_HOME", home / ".local/share")) / "Steam"
        yield home / ".steam/steam"
        yield home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"


def read(file):
    try:
        return file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def locations(candidates=None):
    libraries = set()
    for root in candidates if candidates is not None else roots():
        libraries.add(root.resolve())
        for path in re.findall(
            r'"path"\s+"([^"]+)"', read(root / "steamapps/libraryfolders.vdf")
        ):
            libraries.add(Path(path.replace(chr(92) * 2, chr(92))).resolve())
    for library in sorted(libraries):
        apps = library / "steamapps"
        match = re.search(
            r'"installdir"\s+"([^"/\\]+)"', read(apps / "appmanifest_774171.acf")
        )
        folder = (
            apps / "common" / (match[1] if match else "Muse Dash") / "Custom_Albums"
        )
        if folder.is_dir():
            yield folder
