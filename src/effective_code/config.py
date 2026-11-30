"""Configuration, paths, and credential management for effective-code."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
from typing import Optional


APP_NAME = "effective-code"


def _xdg_dir(env_var: str, default_suffix: str) -> Path:
    base = os.environ.get(env_var)
    if base:
        return Path(base) / APP_NAME
    return Path.home() / default_suffix / APP_NAME


def get_config_dir(create: bool = False) -> Path:
    path = _xdg_dir("XDG_CONFIG_HOME", ".config")
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def get_data_dir(create: bool = False) -> Path:
    path = _xdg_dir("XDG_DATA_HOME", ".local/share")
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def get_cache_dir(create: bool = False) -> Path:
    path = _xdg_dir("XDG_CACHE_HOME", ".cache")
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Credentials:
    """Stored LeetCode authentication tokens."""

    session: str = ""
    csrf_token: str = ""
    username: str = ""

    @property
    def is_authenticated(self) -> bool:
        return bool(self.session and self.csrf_token)


@dataclass
class UserConfig:
    """User preferences for effective-code."""

    language: str = "python3"
    editor: str = ""
    workspace_dir: str = ""
    projection: str = "perspective"
    auto_viz_on_fail: bool = True

    def resolved_editor(self) -> str:
        if self.editor:
            return self.editor
        for candidate in (os.environ.get("VISUAL"), os.environ.get("EDITOR"), "nvim", "vim", "vi"):
            if candidate:
                return candidate
        return "nvim"

    def resolved_workspace_dir(self) -> Path:
        if self.workspace_dir:
            path = Path(self.workspace_dir).expanduser()
        else:
            path = Path.cwd()
        path.mkdir(parents=True, exist_ok=True)
        return path


def credentials_path(create: bool = False) -> Path:
    return get_config_dir(create=create) / "credentials.json"


def config_path(create: bool = False) -> Path:
    return get_config_dir(create=create) / "config.json"


def load_credentials() -> Credentials:
    """Load credentials from env vars or restricted local credentials file."""
    env_session = os.environ.get("LEETCODE_SESSION", "").strip()
    env_csrf = os.environ.get("LEETCODE_CSRF_TOKEN", "").strip()
    stored = Credentials()
    path = credentials_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            stored = Credentials(
                session=data.get("session", ""),
                csrf_token=data.get("csrf_token", ""),
                username=data.get("username", ""),
            )
        except (OSError, json.JSONDecodeError):
            pass

    return Credentials(
        session=env_session or stored.session,
        csrf_token=env_csrf or stored.csrf_token,
        username=stored.username,
    )


def save_credentials(creds: Credentials) -> Path:
    """Persist credentials with 0600 permissions."""
    path = credentials_path(create=True)
    path.write_text(json.dumps(asdict(creds), indent=2), encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def clear_credentials() -> None:
    path = credentials_path()
    if path.exists():
        path.unlink()


def load_config() -> UserConfig:
    path = config_path()
    if not path.exists():
        return UserConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return UserConfig(
            language=data.get("language", "python3"),
            editor=data.get("editor", ""),
            workspace_dir=data.get("workspace_dir", ""),
            projection=data.get("projection", "perspective"),
            auto_viz_on_fail=bool(data.get("auto_viz_on_fail", True)),
        )
    except (OSError, json.JSONDecodeError):
        return UserConfig()


def save_config(cfg: UserConfig) -> Path:
    path = config_path(create=True)
    path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")
    return path
