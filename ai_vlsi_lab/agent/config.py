"""Configuration, workspace validation, and secure token management for the Local VLSI EDA Agent."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AGENT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = AGENT_DIR / "agent_config.json"
TOKEN_FILE = AGENT_DIR / ".agent_token"


def _resolve_fpga_workspace() -> Path:
    env_dir = os.environ.get("VLSI_FPGA_WORKSPACE", "").strip()
    if env_dir:
        return Path(env_dir).resolve()
    # OneDrive sync locks Vivado `.cache` / `.runs` directories causing `[Project 1-161]`.
    if "onedrive" in str(PROJECT_ROOT).lower():
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return (Path(local_app) / "AI_VLSI_LAB_fpga_output").resolve()
    return (PROJECT_ROOT / "fpga_output").resolve()


DESIGNATED_WORKSPACE = _resolve_fpga_workspace()

ALLOWED_VIVADO_EXE_NAMES = {"vivado.bat", "vivado.exe", "vivado"}


@dataclass
class AgentSettings:
    """Persisted configuration for the Local VLSI EDA Agent."""

    manual_vivado_path: Optional[str] = None
    cadence_bin_dir: Optional[str] = None
    workspace_dir: str = str(DESIGNATED_WORKSPACE)


def get_or_create_agent_token() -> str:
    """Return the shared local secret token (env override or persistent local token file)."""
    env_token = os.environ.get("VLSI_AGENT_TOKEN", "").strip()
    if env_token:
        return env_token

    if TOKEN_FILE.is_file():
        existing = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(existing) >= 16:
            return existing

    token = secrets.token_urlsafe(32)
    TOKEN_FILE.write_text(token, encoding="utf-8")
    return token


def load_agent_settings() -> AgentSettings:
    if CONFIG_FILE.is_file():
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            return AgentSettings(
                manual_vivado_path=raw.get("manual_vivado_path"),
                cadence_bin_dir=raw.get("cadence_bin_dir"),
                workspace_dir=str(DESIGNATED_WORKSPACE),
            )
        except (OSError, json.JSONDecodeError):
            pass
    return AgentSettings()


def save_agent_settings(settings: AgentSettings) -> AgentSettings:
    payload = {
        "manual_vivado_path": settings.manual_vivado_path,
        "cadence_bin_dir": settings.cadence_bin_dir,
        "workspace_dir": str(DESIGNATED_WORKSPACE),
    }
    CONFIG_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return settings


def validate_manual_vivado_path(path_str: str) -> Optional[Path]:
    """Ensure a user-supplied Vivado executable path is a genuine Vivado binary."""
    cleaned = (path_str or "").strip().strip('"')
    if not cleaned:
        return None
    candidate = Path(cleaned)
    if candidate.name.lower() not in ALLOWED_VIVADO_EXE_NAMES:
        raise ValueError(
            "Manual Vivado path must point to `vivado.bat`, `vivado.exe`, or `vivado`."
        )
    if not candidate.is_file():
        raise FileNotFoundError(f"Vivado executable does not exist at `{candidate}`.")
    return candidate.resolve()


def validate_workspace_path(path_str: str, must_exist: bool = True, expected_suffix: Optional[str] = None) -> Path:
    """Strictly confine any agent project/folder operation inside `fpga_output/`."""
    candidate = Path(path_str).resolve()
    try:
        candidate.relative_to(DESIGNATED_WORKSPACE)
    except ValueError as exc:
        raise PermissionError(
            f"Access denied: `{candidate}` is outside the designated workspace `{DESIGNATED_WORKSPACE}`."
        ) from exc

    if expected_suffix and candidate.suffix.lower() != expected_suffix.lower():
        raise ValueError(f"Expected `{expected_suffix}` file, got `{candidate.name}`.")
    if must_exist and not candidate.exists():
        raise FileNotFoundError(f"Workspace path not found: `{candidate}`.")
    return candidate
