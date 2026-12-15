"""Fast local Windows intent router (English & Indonesian natural commands)."""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field
from typing import Literal

from .commands import Command


@dataclass(slots=True)
class DirectIntent:
    kind: Literal["stop", "open_url", "open_app", "commands", "locate_and_annotate"]
    summary: str
    url: str | None = None
    app: str | None = None
    commands: list[Command] = field(default_factory=list)
    target_query: str | None = None


_WAKE_PREFIX = re.compile(
    r"^(?:(?:(?:hey|hi|ok|okay)(?:\s+(?:open\s*)?(?:dive|skydive))?|please|tolong|coba|bisa|can you|could you|would you|now|then|just)[,\s]+)+",
    re.I,
)
_TRAILING_FILLER = re.compile(r"(?:\s+(?:please|dong|ya|now|right now|for me)|[.?!,]+)+$", re.I)

_SETTINGS_URIS: dict[str, tuple[str, str]] = {
    "wifi": ("ms-settings:network-wifi", "Wi-Fi Settings"),
    "wi-fi": ("ms-settings:network-wifi", "Wi-Fi Settings"),
    "network": ("ms-settings:network-status", "Network Settings"),
    "bluetooth": ("ms-settings:bluetooth", "Bluetooth Settings"),
    "display": ("ms-settings:display", "Display Settings"),
    "sound": ("ms-settings:sound", "Sound Settings"),
    "audio": ("ms-settings:sound", "Sound Settings"),
    "privacy": ("ms-settings:privacy", "Privacy & Security Settings"),
    "security": ("ms-settings:windowsdefender", "Windows Security"),
    "update": ("ms-settings:windowsupdate", "Windows Update"),
    "windows update": ("ms-settings:windowsupdate", "Windows Update"),
    "apps": ("ms-settings:appsfeatures", "Installed Apps"),
    "settings": ("ms-settings:", "Windows Settings"),
    "pengaturan": ("ms-settings:", "Windows Settings"),
}

_WINDOWS_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "kalkulator": "calc.exe",
    "calc": "calc.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "firefox": "firefox.exe",
    "vivaldi": "vivaldi.exe",
    "vscode": "code",
    "vs code": "code",
    "visual studio code": "code",
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "powershell": "powershell.exe",
    "cmd": "cmd.exe",
    "task manager": "taskmgr.exe",
    "paint": "mspaint.exe",
    "snipping tool": "snippingtool.exe",
}

_SPECIAL_FOLDERS: dict[str, str] = {
    "downloads": "shell:Downloads",
    "download": "shell:Downloads",
    "documents": "shell:Personal",
    "desktop": "shell:Desktop",
    "pictures": "shell:My Pictures",
}

_NAMED_COLORS: dict[str, str] = {
    "blue": "#E61E3A8A",
    "biru": "#E61E3A8A",
    "dark": "#E6101828",
    "gelap": "#E6101828",
    "black": "#E6090D16",
    "hitam": "#E6090D16",
    "light": "#EBF8FAFC",
    "white": "#EBF8FAFC",
    "putih": "#EBF8FAFC",
    "green": "#E6064E3B",
    "hijau": "#E6064E3B",
    "red": "#E67F1D1D",
    "merah": "#E67F1D1D",
    "purple": "#E64C1D95",
    "ungu": "#E64C1D95",
    "cyan": "#FF06B6D4",
    "amber": "#FFF59E0B",
}


def clean_utterance(text: str) -> str:
    t = (text or "").strip()
    t = _WAKE_PREFIX.sub("", t).strip()
    t = _TRAILING_FILLER.sub("", t).strip()
    return t


def _search_url(site: str, query: str) -> str | None:
    q = urllib.parse.quote_plus(query.strip())
    if not q:
        return None
    s = site.lower().replace(" ", "")
    endpoints = {
        "youtube": f"https://www.youtube.com/results?search_query={q}",
        "github": f"https://github.com/search?q={q}",
        "google": f"https://www.google.com/search?q={q}",
        "googlemaps": f"https://www.google.com/maps/search/?api=1&query={q}",
        "reddit": f"https://www.reddit.com/search/?q={q}",
        "duckduckgo": f"https://duckduckgo.com/?q={q}",
    }
    return endpoints.get(s)


class IntentRouter:
    """Resolves high-frequency desktop commands without round-tripping to an LLM."""

    def match(self, raw_text: str) -> DirectIntent | None:
        cleaned = clean_utterance(raw_text)
        if not cleaned:
            return None
        low = cleaned.lower()

        if low in {"stop", "cancel", "berhenti", "batal", "halt"}:
            return DirectIntent(kind="stop", summary="Stopped by user command.")

        # 1. Explicit literal typing: "type <phrase>" / "ketik <phrase>"
        m = re.match(r"^(?:type|ketik)\s+(.+)$", cleaned, re.I)
        if m:
            phrase = m.group(1).strip().strip('"').strip("'")
            if phrase:
                return DirectIntent(
                    kind="commands",
                    summary=f"Typed {phrase!r}",
                    commands=[Command("type", {"text": phrase}, f'type "{phrase}"', 0)],
                )

        # 2. Find on page: "find <term> on this page" / "cari <term> di halaman ini"
        m = re.match(r"^(?:find|cari)\s+(.+?)\s+(?:on this page|in this page|di halaman ini|here)$", cleaned, re.I)
        if m:
            term = m.group(1).strip()
            return DirectIntent(
                kind="commands",
                summary=f"Finding {term!r} on current page",
                commands=[
                    Command("press", {"keys": ["ctrl", "f"]}, "press ctrl+f", 0),
                    Command("wait", {"ms": 150}, "wait 150", 1),
                    Command("type", {"text": term}, f'type "{term}"', 2),
                ],
            )

        # 3. Point / circle a control: "point to Play" / "tunjuk tombol Play"
        m = re.match(r"^(?:point to|highlight|tunjuk(?:kan)?)\s+(.+)$", cleaned, re.I)
        if m:
            target = m.group(1).strip()
            return DirectIntent(
                kind="locate_and_annotate",
                summary=f"Pointing to {target!r}",
                target_query=target,
            )

        # 4. Dynamic Skydive overlay color customization
        m = re.match(
            r"^(?:change|set|ubah|ganti)\s+(?:the\s+)?(?:overlay\s+)?(background|bg|text|foreground|fg|accent)\s+color\s+(?:to|ke|jadi)\s+([#A-Za-z0-9]+)$",
            cleaned,
            re.I,
        )
        if m:
            target_prop = m.group(1).lower()
            raw_color = m.group(2).lower()
            hex_color = _NAMED_COLORS.get(raw_color, m.group(2) if m.group(2).startswith("#") else None)
            if hex_color:
                prop_key = {
                    "bg": "background",
                    "background": "background",
                    "fg": "foreground",
                    "text": "foreground",
                    "foreground": "foreground",
                    "accent": "accent",
                }[target_prop]
                return DirectIntent(
                    kind="commands",
                    summary=f"Updated overlay {prop_key} color to {hex_color}",
                    commands=[Command("style", {prop_key: hex_color}, f"style {prop_key}={hex_color}", 0)],
                )

        # 5. Cursor speed customization
        m = re.match(r"^(?:set\s+)?cursor\s+speed\s+(?:to\s+)?(slow|normal|fast|instant)$", cleaned, re.I)
        if m:
            spd = m.group(1).lower()
            return DirectIntent(
                kind="commands",
                summary=f"Cursor speed set to {spd}",
                commands=[Command("speed", {"speed": spd}, f"speed {spd}", 0)],
            )

        # 6. Search <site> for <terms> / Open <browser> and search for <terms> on <site>
        m = re.match(
            r"^(?:search|cari)\s+(?:on\s+)?(youtube|github|google maps|google|reddit|duckduckgo)\s+(?:for\s+)?(.+)$",
            cleaned,
            re.I,
        )
        if m:
            url = _search_url(m.group(1), m.group(2))
            if url:
                return DirectIntent(
                    kind="open_url",
                    summary=f"Searching {m.group(1)} for {m.group(2)}",
                    url=url,
                    commands=[Command("open_url", {"url": url}, f'open_url "{url}"', 0)],
                )

        m = re.match(
            r"^(?:open|buka)\s+(?:[A-Za-z0-9 ]+?\s+)?(?:and|dan)\s+(?:search|cari)\s+(?:for\s+)?(.+?)\s+(?:on|di)\s+(youtube|github|google maps|google|reddit|duckduckgo)$",
            cleaned,
            re.I,
        )
        if m:
            url = _search_url(m.group(2), m.group(1))
            if url:
                return DirectIntent(
                    kind="open_url",
                    summary=f"Searching {m.group(2)} for {m.group(1)}",
                    url=url,
                    commands=[Command("open_url", {"url": url}, f'open_url "{url}"', 0)],
                )

        # 7. Open Settings / Folder / App
        m = re.match(r"^(?:open|buka|show|launch)\s+(.+)$", cleaned, re.I)
        if m:
            target = m.group(1).strip().lower()
            target_no_settings = re.sub(r"\s+settings?$", "", target).strip()
            if target in _SETTINGS_URIS:
                uri, label = _SETTINGS_URIS[target]
                return DirectIntent(
                    kind="open_url",
                    summary=f"Opening {label}",
                    url=uri,
                    commands=[Command("open_url", {"url": uri}, f'open_url "{uri}"', 0)],
                )
            if target_no_settings in _SETTINGS_URIS and "setting" in target:
                uri, label = _SETTINGS_URIS[target_no_settings]
                return DirectIntent(
                    kind="open_url",
                    summary=f"Opening {label}",
                    url=uri,
                    commands=[Command("open_url", {"url": uri}, f'open_url "{uri}"', 0)],
                )
            if target in _SPECIAL_FOLDERS:
                shell_uri = _SPECIAL_FOLDERS[target]
                return DirectIntent(
                    kind="open_url",
                    summary=f"Opening {target.title()} folder",
                    url=shell_uri,
                    commands=[Command("open_url", {"url": shell_uri}, f'open_url "{shell_uri}"', 0)],
                )
            if target in _WINDOWS_APPS:
                exe = _WINDOWS_APPS[target]
                return DirectIntent(
                    kind="open_app",
                    summary=f"Launching {target}",
                    app=exe,
                    commands=[Command("open_app", {"app": exe}, f'open_app "{exe}"', 0)],
                )

        return None
