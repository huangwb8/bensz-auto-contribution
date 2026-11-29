"""Optional intent metadata validation; legacy events need no migration."""

from __future__ import annotations

from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from bac.core.hash_chain import is_sha256, sha256_digest

MAX_INTENT_SUMMARY_LENGTH = 4000
HUMAN_INPUT_FORMAT = "bac.human_input.v1"
SUMMARY_AUTHORS = {"ai_interpretation": "ai", "human_summary": "human", "excerpt": "system"}
HUMAN_INPUT_TYPES = {"human_instruction", "human_review", "human_approval"}
FORBIDDEN_INPUT_TEXT_KEYS = {"full_text", "raw_text", "message", "prompt_text"}
PROMPT_OMISSION_REASONS = {"sensitive_pattern", "event_size_limit"}


def normalize_human_input_message(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def human_input_message_hash(text: str) -> str:
    normalized = normalize_human_input_message(text)
    return sha256_digest((HUMAN_INPUT_FORMAT + "\n" + normalized).encode("utf-8"))


def is_human_input_event(event: dict[str, Any]) -> bool:
    payload = event.get("payload")
    return (
        event.get("source_type") == "human"
        and event.get("event_type") in HUMAN_INPUT_TYPES
        and isinstance(payload, dict)
        and isinstance(payload.get("input_provenance"), dict)
    )


def validate_intent_metadata(
    event: dict[str, Any],
    previous: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return []
    errors: list[str] = []
    metadata = payload.get("intent_summary")
    evidence = event.get("evidence")
    references = [
        item for item in evidence
        if isinstance(item, dict) and item.get("type") == "intent_reference"
    ] if isinstance(evidence, list) else []
    provenance = payload.get("input_provenance")
    _validate_prompt_storage(event, payload, provenance, errors)
    if "intent_summary" in payload or isinstance(provenance, dict):
        _check_private_text_keys(payload, "payload", errors)
        _check_private_text_keys(event.get("evidence", []), "evidence", errors)
    if "intent_summary" not in payload:
        if references:
            errors.append("intent_reference requires intent_summary metadata")
        return errors
    if not isinstance(metadata, dict):
        return [*errors, "payload.intent_summary must be an object"]
    kind = metadata.get("kind")
    if not isinstance(kind, str) or kind not in SUMMARY_AUTHORS:
        errors.append("intent_summary.kind must be ai_interpretation, human_summary or excerpt")
    elif metadata.get("author_source") != SUMMARY_AUTHORS[kind]:
        errors.append("intent_summary.author_source must match kind")
    summary = payload.get("summary")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > MAX_INTENT_SUMMARY_LENGTH:
        errors.append(f"intent summary must contain 1..{MAX_INTENT_SUMMARY_LENGTH} characters")
    if "input_event_hash" in metadata:
        target_hash = metadata.get("input_event_hash")
        if (
            event.get("source_type") != "ai"
            or event.get("event_type") != "ai_generation"
            or kind != "ai_interpretation"
        ):
            errors.append("intent supplement must be an ai_generation from ai with ai_interpretation kind")
        if not is_sha256(target_hash):
            errors.append("intent_summary.input_event_hash must be sha256:<hex>")
        elif previous is not None:
            target = previous.get(target_hash)
            if not target or not is_human_input_event(target):
                errors.append("intent_summary.input_event_hash must reference a previous human input event in this ledger")
    elif not is_human_input_event(event):
        errors.append("intent_summary requires a human input event or a linked AI supplement")
    if kind == "excerpt" and references:
        errors.append("excerpt cannot claim intent reference evidence")
    for reference in references:
        path = reference.get("path")
        if (
            not isinstance(path, str) or not path or path == "." or "\\" in path
            or PurePosixPath(path).is_absolute() or PureWindowsPath(path).drive
            or ".." in PurePosixPath(path).parts
        ):
            errors.append("intent_reference.path must be a relative project file path")
        if not is_sha256(reference.get("hash")):
            errors.append("intent_reference.hash must be sha256:<hex>")
        if reference.get("source_type") != "tool" or reference.get("redacted") is not True:
            errors.append("intent_reference must be marked source_type=tool and redacted=true")
        if "locator" in reference and (
            not isinstance(reference["locator"], str) or not reference["locator"].strip()
            or len(reference["locator"]) > MAX_INTENT_SUMMARY_LENGTH
        ):
            errors.append("intent_reference.locator must be a non-empty string of at most 4000 characters")
    return errors


def _validate_prompt_storage(event: dict[str, Any], payload: dict[str, Any], provenance: Any, errors: list[str]) -> None:
    if not isinstance(provenance, dict):
        provenance = {}
    if provenance.get("recorded_full_text") is not True:
        if "prompt_text" in payload or "prompt_text_hash" in provenance:
            errors.append("full human input text requires input_provenance.recorded_full_text=true")
        if "prompt_omission_reason" in provenance:
            reason = provenance["prompt_omission_reason"]
            if (provenance.get("recorded_full_text") is not False or not isinstance(reason, str)
                    or reason not in PROMPT_OMISSION_REASONS or not is_human_input_event(event)):
                errors.append("input_provenance.prompt_omission_reason must describe an omitted human prompt")
        return

    if not is_human_input_event(event):
        errors.append("full human input text requires a human input event")
    if "prompt_omission_reason" in provenance:
        errors.append("recorded prompt cannot have input_provenance.prompt_omission_reason")
    text = payload.get("prompt_text")
    if not isinstance(text, str) or not text.strip():
        errors.append("payload.prompt_text must contain the original human input text")
        return
    try:
        text_hash = sha256_digest(text.encode("utf-8"))
    except UnicodeEncodeError:
        errors.append("payload.prompt_text must be valid UTF-8 text")
        return
    if provenance.get("prompt_text_hash") != text_hash:
        errors.append("input_provenance.prompt_text_hash must match the exact prompt text")
    if provenance.get("message_hash") != human_input_message_hash(text):
        errors.append("input_provenance.message_hash must match the normalized prompt text")


def _check_private_text_keys(value: Any, label: str, errors: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "prompt_text" and label == "payload":
                continue  # The sole supported location for opt-in text is validated above.
            if key in FORBIDDEN_INPUT_TEXT_KEYS:
                errors.append(f"{label}.{key}: full human input text is not allowed in intent records")
            _check_private_text_keys(item, f"{label}.{key}", errors)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_private_text_keys(item, f"{label}[{index}]", errors)
