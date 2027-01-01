"""Diagnostics for project-local human input capture hooks."""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any


HOOK_CONFIG_PATHS = {
    "codex": Path(".codex/hooks.json"),
    "claude-code": Path(".claude/settings.json"),
}
MAX_HOOK_CONFIG_BYTES = 1 * 1024 * 1024


def diagnose_hook_configs(
    root: Path, bac_path: Path, hosts: list[str],
) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for host in hosts:
        relative = HOOK_CONFIG_PATHS.get(host)
        if relative is None:
            results[host] = {
                "path": None,
                "status": "unconfigured",
                "commands": [],
                "warnings": [f"No native hook configuration is defined for host {host}"],
                "errors": [],
            }
            continue
        config_path = (root / relative).resolve()
        configured_path = root / relative
        if configured_path.is_symlink():
            results[host] = {
                "path": relative.as_posix(),
                "status": "invalid",
                "commands": [],
                "warnings": [],
                "errors": ["hook configuration cannot be a symlink"],
            }
            continue
        try:
            config_path.relative_to(root.resolve())
        except ValueError:
            results[host] = {
                "path": relative.as_posix(),
                "status": "invalid",
                "commands": [],
                "warnings": [],
                "errors": ["hook configuration path escapes the project root"],
            }
            continue
        item: dict[str, Any] = {
            "path": relative.as_posix(),
            "exists": config_path.is_file(),
            "status": "missing",
            "commands": [],
            "warnings": [],
            "errors": [],
        }
        if not config_path.is_file():
            item["warnings"].append(f"{relative.as_posix()} is missing")
            results[host] = item
            continue
        try:
            if config_path.stat().st_size > MAX_HOOK_CONFIG_BYTES:
                item["status"] = "invalid"
                item["errors"].append(
                    f"{relative.as_posix()} exceeds the {MAX_HOOK_CONFIG_BYTES} byte size limit"
                )
                results[host] = item
                continue
        except OSError as exc:
            item["status"] = "invalid"
            item["errors"].append(f"could not inspect {relative.as_posix()}: {exc}")
            results[host] = item
            continue
        try:
            value = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            item["status"] = "invalid"
            item["errors"].append(f"could not parse {relative.as_posix()}: {exc}")
            results[host] = item
            continue
        if not isinstance(value, (dict, list)):
            item["status"] = "invalid"
            item["errors"].append(f"{relative.as_posix()} must contain a JSON object or array")
            results[host] = item
            continue
        commands = _find_hook_commands(value, host)
        item["commands"] = commands
        if not commands:
            item["status"] = "unconfigured"
            item["warnings"].append(f"{relative.as_posix()} has no BAC UserPromptSubmit command")
            results[host] = item
            continue
        normalized = [_normalize_command(command) for command in commands]
        if len(set(normalized)) != len(normalized):
            item["warnings"].append("duplicate BAC input hook commands are configured")
        expected_bac = str(bac_path.resolve())
        wrong_paths = [path for path in (_command_bac_path(command, root) for command in commands) if path and path != expected_bac]
        if wrong_paths:
            item["status"] = "misconfigured"
            item["errors"].append("hook command uses a different BAC file than the configured ledger")
        else:
            item["status"] = "configured"
        results[host] = item
    return results


def _find_hook_commands(value: Any, host: str, *, in_prompt_hook: bool = False) -> list[str]:
    commands: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            key_name = key.lower() if isinstance(key, str) else ""
            prompt_scope = in_prompt_hook or (
                key_name in {"userpromptsubmit", "user_prompt_submit"}
            )
            if (
                isinstance(item, list)
                and key_name in {"command", "cmd"}
                and all(isinstance(part, str) for part in item)
            ):
                item = " ".join(item)
            if isinstance(item, str) and key_name in {"command", "cmd"} and _is_bac_hook_command(item, host):
                if prompt_scope:
                    commands.append(item)
            else:
                commands.extend(_find_hook_commands(item, host, in_prompt_hook=prompt_scope))
    elif isinstance(value, list):
        for item in value:
            commands.extend(_find_hook_commands(item, host, in_prompt_hook=in_prompt_hook))
    elif isinstance(value, str) and in_prompt_hook and _is_bac_hook_command(value, host):
        commands.append(value)
    return commands


def _is_bac_hook_command(command: str, host: str) -> bool:
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False
    normalized = [token.lower() for token in tokens]
    if len(tokens) >= 2 and Path(tokens[1]).parts[-2:] == ("tools", "record-bac-input.py"):
        return Path(tokens[0]).name.startswith("python") and (
            f"--host={host}" in tokens or ("--host", host) in zip(tokens, tokens[1:])
        )
    has_bac = "bac" in normalized or any(token.endswith("/bac") for token in normalized)
    has_input = "input" in normalized
    has_hook = any("hook" in token for token in normalized)
    return has_bac and has_input and has_hook and host in command


def _normalize_command(command: str) -> str:
    try:
        return " ".join(shlex.split(command))
    except ValueError:
        return command.strip()


def _command_bac_path(command: str, root: Path) -> str | None:
    try:
        tokens = shlex.split(command)
    except ValueError:
        return None
    for index, token in enumerate(tokens):
        if token == "--bac-file" and index + 1 < len(tokens):
            return str((root / tokens[index + 1]).resolve())
        if token.startswith("--bac-file="):
            return str((root / token.split("=", 1)[1]).resolve())
    return str((root / "docs/contribution.bac").resolve())
