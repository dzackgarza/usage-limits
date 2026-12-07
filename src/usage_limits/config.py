"""Global configuration for usage-limits, loaded from a single TOML file.

Search order:
  1. ``~/.config/usage-limits/config.toml`` (user config)
  2. All defaults embedded below — the TOML file is optional.

The config file only needs entries that the user actually wants to override.
Provider modules must access ``settings`` inside methods rather than importing
it at module scope: config imports the package registry, which imports providers.
Importing ``resolve_path`` at module scope is safe. Modules outside that cycle
can import ``settings`` directly or call ``get_settings()``.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


def resolve_path(raw: str) -> Path:
    """Expand ``~`` and resolve ``$HOME``-relative paths.

    ``~`` is expanded first. If the result is still relative it is joined
    with ``$HOME``.
    """
    expanded = os.path.expanduser(raw)
    p = Path(expanded)
    if p.is_absolute():
        return p
    return Path.home() / p


class CoreSettings(BaseModel):
    cache_ttl_seconds: int = 0
    state_dir_base: str = ".local/state"


class NtfySettings(BaseModel):
    server: str = "http://localhost"
    topic: str = "usage-updates"


class ServerSettings(BaseModel):
    host: str = "0.0.0.0"
    port: int = 4318


class AntigravitySettings(BaseModel):
    """OAuth and API values for the Antigravity/Google Cloud Code provider.

    Antigravity CLI uses the daily release channel with its own quota pools.
    Querying production can report available quota while the CLI is rate-limited.
    """

    client_id: str = (
        "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com"
    )
    client_secret: str = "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"
    cloudcode_base_url: str = "https://daily-cloudcode-pa.googleapis.com"
    oauth_token_endpoint: str = "https://oauth2.googleapis.com/token"


class ClaudeSettings(BaseModel):
    api_url: str = "https://api.anthropic.com/api/oauth/usage"
    beta_header: str = "oauth-2025-04-20"
    cache_ttl_seconds: int = 300


class CodexSettings(BaseModel):
    api_url: str = "https://chatgpt.com/backend-api/wham/usage"
    oauth_token_endpoint: str = "https://auth.openai.com/oauth/token"


class ChatGPTProSettings(BaseModel):
    """Explicit assumptions for the ChatGPT history meter."""

    auth_file: str | None = None
    base_url: str = "https://chatgpt.com"
    refresh_deadline_seconds: float = Field(default=10.0, gt=0)
    weekly_limit: int = Field(default=50, gt=0)


class CopilotSettings(BaseModel):
    api_url: str = "https://api.github.com/copilot_internal/user"
    editor_version: str = "vscode/1.100.0"
    editor_plugin_version: str = "copilot-chat/0.25.0"


class CursorSettings(BaseModel):
    api_url: str = "https://cursor.com/api/usage-summary"


class KiroSettings(BaseModel):
    refresh_endpoint: str = "https://prod.us-east-1.auth.desktop.kiro.dev/refreshToken"
    usage_endpoint: str = "https://q.us-east-1.amazonaws.com/getUsageLimits"


class OllamaSettings(BaseModel):
    source: Literal["api", "settings"] = "api"
    balance_url: str = "https://ollama.com/api/balance"
    settings_url: str = "https://ollama.com/settings"


class DeepseekSettings(BaseModel):
    api_base: str = "https://api.deepseek.com"
    balance_endpoint: str = "/user/balance"
    max_amount: float = Field(default=10.0, gt=0, allow_inf_nan=False)
    """Maximum prepaid amount (USD). Used to compute pct_used from total_balance."""


class OpenRouterSettings(BaseModel):
    key_endpoint: str = "https://openrouter.ai/api/v1/key"


class OpenCodeSettings(BaseModel):
    auth_url: str = "https://opencode.ai/auth"
    zen_api_base: str = "https://opencode.ai/inference/openai/v1"
    zen_probe_model: str = "deepseek-v4.1-flash-free"


class TraeSettings(BaseModel):
    region_origins: dict[str, str] = {
        "CN": "https://grow-normal.trae.ai",
        "SG": "https://growsg-normal.trae.ai",
        "US": "https://growva-normal.trae.ai",
        "USTTP": "https://grow-normal.traeapi.us",
    }


class FreebuffSettings(BaseModel):
    api_url: str = "https://www.codebuff.com/api/v1/freebuff/session"
    usage_url: str = "https://www.codebuff.com/api/v1/usage"


class OpenMathSettings(BaseModel):
    api_url: str = "https://os.openmathmodel.org/v1/org_model_usage"
    orgs_url: str = "https://os.openmathmodel.org/v1/orgs"


class PathsSettings(BaseModel):
    """Credential file and directory paths.

    Leading ``~`` is expanded to the user home directory.
    Relative paths are resolved relative to ``$HOME``.
    """

    credentials_dir: str = "~/.config/usage-limits/credentials"
    cursor_state_db: str = "~/.config/Cursor/User/globalStorage/state.vscdb"
    kiro_db: str = "~/.local/share/kiro-cli/data.sqlite3"
    trae_storage: str = "~/.config/Trae/User/globalStorage/storage.json"
    openrouter_state_file: str = "~/.local/state/openrouter_usage/traces.json"
    freebuff_credentials: str = "~/.config/manicode/credentials.json"


class Settings(BaseModel):
    core: CoreSettings = CoreSettings()
    ntfy: NtfySettings = NtfySettings()
    server: ServerSettings = ServerSettings()
    paths: PathsSettings = PathsSettings()
    antigravity: AntigravitySettings = AntigravitySettings()
    claude: ClaudeSettings = ClaudeSettings()
    codex: CodexSettings = CodexSettings()
    chatgpt_pro: ChatGPTProSettings = ChatGPTProSettings()
    copilot: CopilotSettings = CopilotSettings()
    cursor: CursorSettings = CursorSettings()
    kiro: KiroSettings = KiroSettings()
    ollama: OllamaSettings = OllamaSettings()
    deepseek: DeepseekSettings = DeepseekSettings()
    openrouter: OpenRouterSettings = OpenRouterSettings()
    opencode: OpenCodeSettings = OpenCodeSettings()
    trae: TraeSettings = TraeSettings()
    freebuff: FreebuffSettings = FreebuffSettings()
    openmath: OpenMathSettings = OpenMathSettings()


_DEFAULT_CONFIG_PATH = Path("~/.config/usage-limits/config.toml").expanduser()


def _load_toml(path: Path) -> dict[str, Any]:
    """Load a TOML file, returning an empty dict if the file is absent.

    Propagates decoding and other OSErrors loudly.
    """
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}


def load_settings(path: Path | None = None) -> Settings:
    """Load settings from TOML, merging with defaults.

    *path* defaults to ``~/.config/usage-limits/config.toml``.
    Only keys present in the TOML file override the built-in defaults.
    """
    toml_path = path or _DEFAULT_CONFIG_PATH
    raw = _load_toml(toml_path)
    return Settings.model_validate(raw)


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return the lazily-loaded settings singleton."""
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings


settings = get_settings()
