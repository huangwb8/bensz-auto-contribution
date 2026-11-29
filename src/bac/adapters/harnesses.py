"""Host registry and translation of native hook payloads."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from bac.core.intent import normalize_human_input_message


@dataclass(frozen=True)
class HookSubmission:
    cwd: Path
    session_id: str
    text: str
    turn_id: str | None = None


@dataclass(frozen=True)
class NativeHook:
    parse: Callable[[dict[str, Any]], HookSubmission | None]
    render: Callable[[str], dict[str, Any]]


@dataclass(frozen=True)
class Harness:
    id: str
    name: str
    cc_switch_id: str
    hook: NativeHook | None = None

    def to_dict(self) -> dict[str, Any]:
        modes = ["shell", "mcp"]
        if self.hook:
            modes.insert(0, "native_hook")
        return {"id": self.id, "name": self.name, "cc_switch_id": self.cc_switch_id, "modes": modes}


def _user_prompt_submit(event: dict[str, Any]) -> HookSubmission | None:
    if event.get("hook_event_name") != "UserPromptSubmit" or event.get("agent_id"):
        return None
    text = event.get("prompt")
    if not isinstance(text, str):
        raise ValueError("missing hook prompt")
    if not normalize_human_input_message(text):
        return None
    cwd, session_id = event.get("cwd"), event.get("session_id")
    if not isinstance(cwd, str) or not cwd.strip() or not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("missing hook origin")
    working_directory = Path(cwd)
    if not working_directory.is_absolute() or not working_directory.is_dir():
        raise ValueError("invalid hook working directory")
    return HookSubmission(cwd=working_directory, session_id=session_id, text=text)


def _codex_hook(event: dict[str, Any]) -> HookSubmission | None:
    if event.get("agent_type"):
        return None
    submission = _user_prompt_submit(event)
    if submission is None:
        return None
    turn_id = event.get("turn_id")
    if not isinstance(turn_id, str) or not turn_id.strip():
        raise ValueError("missing Codex turn ID")
    return replace(submission, turn_id=turn_id)


def _claude_code_hook(event: dict[str, Any]) -> HookSubmission | None:
    submission = _user_prompt_submit(event)
    if submission is None:
        return None
    # The hook also receives Claude's own notifications.
    text = normalize_human_input_message(submission.text)
    if any(
        text.startswith((f"<{tag}>", f"<{tag} ")) and text.endswith(f"</{tag}>")
        for tag in ("task-notification", "cross-session-message", "teammate-message", "channel")
    ):
        return None
    return submission


def _user_prompt_response(context: str) -> dict[str, Any]:
    return {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": context,
    }}


# IDs follow the CC Switch registry and the bensz-router public protocol.
HARNESSES = (
    Harness("claude-code", "Claude Code", "claude", NativeHook(_claude_code_hook, _user_prompt_response)),
    Harness("claude-desktop", "Claude Desktop", "claude-desktop"),
    Harness("codex", "Codex", "codex", NativeHook(_codex_hook, _user_prompt_response)),
    Harness("gemini-cli", "Gemini CLI", "gemini"),
    Harness("grok-build", "Grok Build", "grokbuild"),
    Harness("opencode", "OpenCode", "opencode"),
    Harness("openclaw", "OpenClaw", "openclaw"),
    Harness("hermes", "Hermes Agent", "hermes"),
    Harness("pi", "Pi", "pi"),
    Harness("minimax-code", "MiniMax Code", "mcode"),
    Harness("kimi-code", "Kimi Code", "kimi"),
    Harness("deepseek-harness", "DeepSeek Harness", "dsh"),
    Harness("antigravity-cli", "Antigravity CLI", "agy"),
    Harness("oh-my-pi", "Oh My Pi", "omp"),
    Harness("copilot-cli", "GitHub Copilot CLI", "copilot"),
    Harness("workbuddy", "WorkBuddy", "workbuddy"),
    Harness("codebuddy", "CodeBuddy", "codebuddy"),
)
NATIVE_HOOKS = {harness.id: harness.hook for harness in HARNESSES if harness.hook is not None}


def canonical_harness_id(value: str) -> str:
    """Resolve known CC Switch aliases and keep the explicit entry open to future hosts."""
    for harness in HARNESSES:
        if value in (harness.id, harness.cc_switch_id):
            return harness.id
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value):
        return value
    raise ValueError("host must be a lowercase ID such as gemini-cli or my-harness")
