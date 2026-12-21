"""Shared human input append and replay semantics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from bac.core.intent import input_capture_status
from bac.service.evidence import collect_intent_references
from bac.service.event_builder import attach_original_prompt, build_human_input_event
from bac.service.redaction import redact_data
from bac.storage.bac_file import append_event, locked_bac_file, read_events


def append_human_input(
    root: Path,
    bac_path: Path,
    *,
    text: str,
    channel: str = "ai_tool_user_message",
    host: str | None = None,
    session_id: str | None = None,
    message_index: int | None = None,
    turn_id: str | None = None,
    classification: str | None = None,
    summary: str | None = None,
    summary_source: str | None = None,
    references: list[dict[str, Any]] | None = None,
    entrypoint: str = "input_record",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Append a submission and return its receipt with the pre-append ledger snapshot."""
    with locked_bac_file(bac_path):
        events = read_events(bac_path)
        if not events:
            raise FileNotFoundError(f"BAC file is empty or missing: {bac_path}")
        head_hash = events[-1].get("event_hash")
        if not isinstance(head_hash, str):
            raise ValueError("current BAC head is missing event_hash")

        if session_id and message_index is None:
            scope = (channel, host, session_id)
            indices = (
                provenance.get("message_index")
                for event in events
                if (provenance := _input_provenance(event))
                and tuple(provenance.get(key) for key in ("channel", "host", "session_id")) == scope
            )
            message_index = max((index for index in indices if type(index) is int), default=0) + 1

        draft = build_human_input_event(
            root=root,
            project_binding=events[-1]["project"],
            prev_event_hash=head_hash,
            text=text,
            channel=channel,
            host=host,
            session_id=session_id,
            message_index=message_index,
            turn_id=turn_id,
            classification=classification,
            summary=summary,
            summary_source=summary_source,
            entrypoint=entrypoint,
        )
        existing = find_human_input_event(events, human_input_idempotency_key(draft))
        if existing:
            return _input_receipt(existing, head_hash, recorded=False), events

        # Size checks include reference evidence, which a retry does not need to read.
        if references:
            collected, redactions = redact_data(collect_intent_references(root, references))
            draft["evidence"].extend(collected)
            draft["redactions"].extend(redactions)
            draft = attach_original_prompt(draft, text)
        append_event(bac_path, draft, lock=False)
    return _input_receipt(draft, draft["event_hash"], recorded=True), events


def _input_receipt(event: dict[str, Any], head_hash: str, *, recorded: bool) -> dict[str, Any]:
    provenance = event["payload"]["input_provenance"]
    receipt: dict[str, Any] = {
        "status": "recorded" if recorded else "skipped",
        "recorded": int(recorded),
        "skipped": int(not recorded),
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "head_hash": head_hash,
        "input_event_hash": event["event_hash"],
        "message_hash": provenance["message_hash"],
        "message_index": provenance.get("message_index"),
        "recorded_full_text": provenance["recorded_full_text"],
        "capture_status": _capture_status(event),
    }
    capture = event.get("payload", {}).get("input_capture")
    if isinstance(capture, dict) and isinstance(capture.get("entrypoint"), str):
        receipt["capture_entrypoint"] = capture["entrypoint"]
    if recorded:
        receipt["redactions"] = event["redactions"]
    if "prompt_omission_reason" in provenance:
        receipt["prompt_omission_reason"] = provenance["prompt_omission_reason"]
    return receipt


def human_input_idempotency_key(event: dict[str, Any]) -> tuple[Any, ...]:
    provenance = _input_provenance(event)
    if not provenance:
        return ()
    channel = provenance.get("channel")
    if channel == "prompt_log":
        return (
            channel,
            provenance.get("source_path"),
            provenance.get("start_line"),
            provenance.get("end_line"),
            provenance.get("message_hash"),
        )
    return (
        channel,
        provenance.get("host"),
        provenance.get("session_id"),
        provenance.get("message_index"),
        provenance.get("message_hash"),
    )


def find_human_input_event(events: list[dict[str, Any]], key: tuple[Any, ...]) -> dict[str, Any] | None:
    if not key:
        return None
    for event in events:
        if human_input_idempotency_key(event) == key:
            return event
    return None


def _input_provenance(event: dict[str, Any]) -> dict[str, Any] | None:
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return None
    provenance = payload.get("input_provenance")
    return provenance if isinstance(provenance, dict) else None


def _capture_status(event: dict[str, Any]) -> str:
    return input_capture_status(event) or "legacy_without_text"
