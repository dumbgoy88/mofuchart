"""Read Steam's KeyValues library file and resolve installed game directories."""

import os
import re
from pathlib import Path

TOKEN = re.compile(r'\s+|//[^\n]*|"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+')
APP_IDS = {"1216230": "Project Heartbeat", "1761390": "Hatsune Miku: Project DIVA Mega Mix+"}


def parse_vdf(content: str) -> dict:
    def string(token: str) -> str:
        if token.startswith('"'):
            return re.sub(r'\\(["\\])', r'\1', token[1:-1])
        return token

    content = content.lstrip("\ufeff")
    tokens = []
    offset = 0
    for match in TOKEN.finditer(content):
        if match.start() != offset:
            raise ValueError("Invalid VDF token")
        token = match.group()
        if not token.isspace() and not token.startswith("//"):
            tokens.append(token)
        offset = match.end()
    if offset != len(content):
        raise ValueError("Invalid VDF token")

    def object_at(index: int, nested: bool) -> tuple[dict, int]:
        result = {}
        while index < len(tokens):
            key = tokens[index]
            if key == "}" and nested:
                return result, index + 1
            if key in ("{", "}") or index + 1 >= len(tokens) or tokens[index + 1] == "}":
                raise ValueError("Invalid VDF object")
            value = tokens[index + 1]
            if value == "{":
                result[string(key)], index = object_at(index + 2, True)
            else:
                result[string(key)] = string(value)
                index += 2
        if nested:
            raise ValueError("Unclosed VDF object")
        return result, index

    return object_at(0, False)[0]


def libraries(steam_root: Path) -> list[Path]:
    file = steam_root / "steamapps/libraryfolders.vdf"
    discovered = [steam_root.resolve()]
    if file.is_file():
        data = parse_vdf(file.read_text(encoding="utf-8"))
        entries = next((value for key, value in data.items() if key.lower() == "libraryfolders"), {})
        for key, entry in entries.items():
            if not key.isdecimal():
                continue
            item = entry.get("path") if isinstance(entry, dict) else entry
            if item:
                path = Path(item).resolve()
                if path not in discovered:
                    discovered.append(path)
    return discovered


def detect_installs() -> dict[str, list[Path]]:
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME", home / ".local/share"))
    roots = [data / "Steam", home / ".steam/steam", home / ".steam/root",
             home / ".var/app/com.valvesoftware.Steam/data/Steam"]
    all_libraries = {path for root in roots if root.is_dir() for path in libraries(root)}
    installs = {name: [] for name in APP_IDS.values()}
    for library in sorted(all_libraries):
        for app, name in APP_IDS.items():
            manifest = library / f"steamapps/appmanifest_{app}.acf"
            if manifest.is_file():
                folder = parse_vdf(manifest.read_text(encoding="utf-8")).get("AppState", {}).get("installdir")
                location = library / "steamapps/common" / folder if folder else None
                if location and location.is_dir():
                    installs[name].append(location)
    return installs
