"""Configuration loader and non-secret profile store for OpenDive."""
from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def default_data_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "OpenDive"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base_dir = Path(xdg) if xdg else Path.home() / ".config"
    return base_dir / "opendive"


def split_spec(spec: str) -> tuple[str, str]:
    raw = (spec or "").strip()
    if ":" not in raw:
        return raw.lower(), ""
    vendor, rest = raw.split(":", 1)
    return vendor.strip().lower(), rest.strip()


@dataclass(slots=True)
class ProfileConfig:
    id: str
    name: str
    provider: str
    model: str = ""
    endpoint: str | None = None
    vision: bool = True
    extra: dict[str, Any] = field(default_factory=dict)

    def to_spec(self) -> str:
        return f"{self.provider}:{self.model}" if self.model else self.provider

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "model": self.model,
            "endpoint": self.endpoint,
            "vision": self.vision,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProfileConfig:
        return cls(
            id=str(data.get("id", "default")),
            name=str(data.get("name", data.get("provider", "Profile"))),
            provider=str(data.get("provider", "fake")),
            model=str(data.get("model", "")),
            endpoint=data.get("endpoint"),
            vision=bool(data.get("vision", True)),
        )


@dataclass(slots=True)
class SafetyConfig:
    default_mode: str = "dry-run"
    review_every_step: bool = False
    risk_threshold: float = 0.6
    risk_timeout_s: float = 2.5
    escape_kill_window_s: float = 1.0
    require_drive_consent: bool = True


@dataclass(slots=True)
class OverlayConfig:
    background: str = "#E6101828"
    foreground: str = "#FFF8FAFC"
    accent: str = "#FF06B6D4"
    opacity: float = 0.92
    font_size: float = 13.5


@dataclass(slots=True)
class ReaConfig:
    enabled: bool = True
    command: str = ""
    allow_npx: bool = False
    timeout_s: float = 30.0


@dataclass(slots=True)
class Config:
    host: str = "127.0.0.1"
    port: int = 8765
    control_port: int = 8767
    max_turns: int = 8
    max_seconds: float = 120.0
    max_tokens: int = 800
    frames_per_turn: int = 1
    app_response_timeout_s: float = 1.5
    coordinate_space: str = "auto"
    ring_size: int = 24
    log_sessions: bool = True
    runs_dir: str = "runs"

    default_planner: str = "fake:demo"
    default_decider: str = "local"
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    lmstudio_base_url: str = "http://127.0.0.1:1234/v1"
    vllm_base_url: str = "http://127.0.0.1:8000/v1"

    live_provider: str = "gemini-live:gemini-2.5-flash-native-audio-preview"
    live_active_fps: float = 1.0
    live_idle_fps: float = 0.2
    vad_threshold_rms: float = 0.015
    silence_end_ms: int = 650

    cursor_speed: str = "normal"
    stt_backend: str = "fake"

    safety: SafetyConfig = field(default_factory=SafetyConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    rea: ReaConfig = field(default_factory=ReaConfig)
    profiles: list[ProfileConfig] = field(default_factory=list)


def load_config(path: str | Path | None = None) -> Config:
    cfg = Config()
    candidates: list[Path] = []
    if path is not None:
        candidates.append(Path(path))
    else:
        env_path = os.environ.get("OPENDIVE_CONFIG")
        if env_path:
            candidates.append(Path(env_path))
        candidates.append(Path.cwd() / "opendive.toml")
        candidates.append(default_data_dir() / "opendive.toml")

    raw: dict[str, Any] = {}
    for candidate in candidates:
        if candidate.is_file():
            raw = tomllib.loads(candidate.read_text(encoding="utf-8"))
            break

    brain = raw.get("brain", {})
    cfg.host = str(brain.get("host", cfg.host))
    cfg.port = int(os.environ.get("OPENDIVE_PORT", brain.get("port", cfg.port)))
    cfg.control_port = int(os.environ.get("OPENDIVE_CONTROL_PORT", brain.get("control_port", cfg.port + 2)))
    cfg.max_turns = int(brain.get("max_turns", cfg.max_turns))
    cfg.max_seconds = float(brain.get("max_seconds", cfg.max_seconds))
    cfg.max_tokens = int(brain.get("max_tokens", cfg.max_tokens))
    cfg.frames_per_turn = int(brain.get("frames_per_turn", cfg.frames_per_turn))
    cfg.app_response_timeout_s = float(brain.get("app_response_timeout_s", cfg.app_response_timeout_s))
    cfg.coordinate_space = str(brain.get("coordinate_space", cfg.coordinate_space))
    cfg.ring_size = int(brain.get("ring_size", cfg.ring_size))
    cfg.log_sessions = bool(brain.get("log_sessions", cfg.log_sessions))
    cfg.runs_dir = str(brain.get("runs_dir", cfg.runs_dir))

    prov = raw.get("providers", {})
    cfg.default_planner = str(prov.get("default_planner", cfg.default_planner))
    cfg.default_decider = str(prov.get("default_decider", cfg.default_decider))
    cfg.ollama_base_url = str(prov.get("ollama_base_url", cfg.ollama_base_url))
    cfg.lmstudio_base_url = str(prov.get("lmstudio_base_url", cfg.lmstudio_base_url))
    cfg.vllm_base_url = str(prov.get("vllm_base_url", cfg.vllm_base_url))

    live = raw.get("live", {})
    cfg.live_provider = str(live.get("provider", cfg.live_provider))
    cfg.live_active_fps = float(live.get("active_fps", cfg.live_active_fps))
    cfg.live_idle_fps = float(live.get("idle_fps", cfg.live_idle_fps))
    cfg.vad_threshold_rms = float(live.get("vad_threshold_rms", cfg.vad_threshold_rms))
    cfg.silence_end_ms = int(live.get("silence_end_ms", cfg.silence_end_ms))

    safety = raw.get("safety", {})
    cfg.safety = SafetyConfig(
        default_mode=str(safety.get("default_mode", cfg.safety.default_mode)),
        review_every_step=bool(safety.get("review_every_step", cfg.safety.review_every_step)),
        risk_threshold=float(safety.get("risk_threshold", cfg.safety.risk_threshold)),
        risk_timeout_s=float(safety.get("risk_timeout_s", cfg.safety.risk_timeout_s)),
        escape_kill_window_s=float(safety.get("escape_kill_window_s", cfg.safety.escape_kill_window_s)),
        require_drive_consent=bool(safety.get("require_drive_consent", cfg.safety.require_drive_consent)),
    )

    overlay = raw.get("overlay", {})
    cfg.overlay = OverlayConfig(
        background=str(overlay.get("background", cfg.overlay.background)),
        foreground=str(overlay.get("foreground", cfg.overlay.foreground)),
        accent=str(overlay.get("accent", cfg.overlay.accent)),
        opacity=float(overlay.get("opacity", cfg.overlay.opacity)),
        font_size=float(overlay.get("font_size", cfg.overlay.font_size)),
    )

    cursor = raw.get("cursor", {})
    cfg.cursor_speed = str(cursor.get("speed", cfg.cursor_speed))

    rea = raw.get("rea", {})
    cfg.rea = ReaConfig(
        enabled=bool(rea.get("enabled", cfg.rea.enabled)),
        command=str(os.environ.get("REA_COMMAND", rea.get("command", cfg.rea.command))),
        allow_npx=bool(rea.get("allow_npx", cfg.rea.allow_npx)),
        timeout_s=float(rea.get("timeout_s", cfg.rea.timeout_s)),
    )

    raw_profiles = raw.get("profiles", [])
    if isinstance(raw_profiles, list) and raw_profiles:
        cfg.profiles = [ProfileConfig.from_dict(p) for p in raw_profiles if isinstance(p, dict)]
    else:
        cfg.profiles = default_profiles(cfg)
    return cfg


def default_profiles(cfg: Config | None = None) -> list[ProfileConfig]:
    ollama_url = cfg.ollama_base_url if cfg else "http://127.0.0.1:11434/v1"
    return [
        ProfileConfig(id="claude-sub", name="Claude Subscription (CLI)", provider="cli-claude"),
        ProfileConfig(id="codex-sub", name="ChatGPT · Codex (CLI)", provider="cli-codex"),
        ProfileConfig(id="agy-sub", name="Antigravity (CLI)", provider="cli-agy"),
        ProfileConfig(id="opencode-sub", name="OpenCode (CLI)", provider="cli-opencode"),
        ProfileConfig(id="gemini-sub", name="Gemini CLI (Sub)", provider="cli-gemini"),
        ProfileConfig(id="ollama-local", name="Ollama Local", provider="ollama", model="qwen2.5vl:7b", endpoint=ollama_url),
        ProfileConfig(id="demo", name="Offline Demo", provider="fake", model="demo"),
    ]


class ProfileStore:
    """Stores non-secret AI profile metadata on disk. Never stores API keys."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (default_data_dir() / "profiles.json")

    def load(self) -> list[ProfileConfig]:
        if not self.path.is_file():
            return default_profiles()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return default_profiles()
        return [ProfileConfig.from_dict(item) for item in data if isinstance(item, dict)]

    def save(self, profiles: list[ProfileConfig]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Strip any accidental secret fields before persisting.
        clean = [p.to_dict() for p in profiles]
        self.path.write_text(json.dumps(clean, indent=2), encoding="utf-8")
