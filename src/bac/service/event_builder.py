"""Build BAC events from adapter inputs."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_hex
from typing import Any

from bac import __version__
from bac.core.canonicalize import canonical_json
from bac.core.container import MAX_MEMBER_UNCOMPRESSED_BYTES
from bac.core.hash_chain import attach_event_hash, sha256_digest
from bac.core.intent import MAX_INTENT_SUMMARY_LENGTH, validate_intent_metadata
from bac.core.schema import (
    ATTRIBUTION_REPAIR_HINT,
    FORMAT_VERSION,
    EVENT_TYPES,
    SOURCE_TYPES,
    TRUST_LEVELS,
    validate_event_source_policy,
)
from bac.service.evidence import (
    build_human_input_evidence,
    collect_file_snapshots,
    collect_intent_references,
    collect_git_diff_evidence,
    collect_project_context,
    human_input_event_type,
)
from bac.service.redaction import contains_sensitive_text, redact_data


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_event_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"bac_{stamp}_{uuid.uuid4().hex[:16]}"


def build_genesis_event(
    root: Path,
    actor: dict[str, Any] | None = None,
    bac_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "summary": "Initialized BAC ledger",
        "tool": "bac",
        "tool_version": __version__,
        "bac_config": bac_config or default_bac_config(),
    }
    return build_event(
        root=root,
        prev_event_hash=None,
        event_type="genesis",
        source_type="system",
        trust_level="observed",
        payload=payload,
        actor=actor or default_actor("bac", "system_tool"),
    )


def build_record_event(
    *,
    root: Path,
    prev_event_hash: str,
    event_type: str,
    source_type: str,
    summary: str,
    trust_level: str | None = None,
    actor: dict[str, Any] | None = None,
    files: list[str] | None = None,
    command: str | None = None,
    exit_code: int | None = None,
    payload: dict[str, Any] | None = None,
    evidence: list[dict[str, Any]] | None = None,
    references: list[dict[str, Any]] | None = None,
    project_binding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    trust = trust_level or _default_trust(event_type, source_type)
    event_payload = dict(payload or {})
    event_payload["summary"] = summary
    if "intent_summary" in event_payload and (
        not isinstance(summary, str) or not summary.strip() or len(summary) > MAX_INTENT_SUMMARY_LENGTH
    ):
        raise ValueError(f"intent summary must contain 1..{MAX_INTENT_SUMMARY_LENGTH} characters")

    event_evidence = list(evidence or [])
    if references:
        event_evidence.extend(collect_intent_references(root, references))
    if files:
        file_snapshots = collect_file_snapshots(root, files)
        event_payload["files"] = file_snapshots
        diff_evidence = collect_git_diff_evidence(root, files)
        if diff_evidence:
            event_evidence.append(diff_evidence)

    if command is not None:
        event_payload["command"] = command
        event_payload["exit_code"] = exit_code

    if event_type == "checkpoint":
        event_payload["checkpointed_head_hash"] = prev_event_hash

    return build_event(
        root=root,
        prev_event_hash=prev_event_hash,
        event_type=event_type,
        source_type=source_type,
        trust_level=trust,
        payload=event_payload,
        evidence=event_evidence,
        actor=actor or default_actor(source_type, source_type),
        project_binding=project_binding,
    )


def build_anchor_checkpoint_event(
    *,
    root: Path,
    prev_event_hash: str,
    anchor_receipt: dict[str, Any],
    ledger_nonce: str,
    anchor_public_key: str,
    summary: str = "Remote anchor checkpoint",
    actor: dict[str, Any] | None = None,
    project_binding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return build_record_event(
        root=root,
        prev_event_hash=prev_event_hash,
        event_type="checkpoint",
        source_type="system",
        summary=summary,
        trust_level="anchored",
        actor=actor or default_actor("bac", "system_tool"),
        project_binding=project_binding,
        payload={
            "anchor": {
                "format": "bac.anchor.checkpoint.v1",
                "ledger_nonce": ledger_nonce,
                "anchor_public_key": anchor_public_key,
                "anchor_receipt": anchor_receipt,
            }
        },
    )


def build_human_input_event(
    *,
    root: Path,
    prev_event_hash: str,
    text: str,
    channel: str,
    host: str | None = None,
    session_id: str | None = None,
    message_index: int | None = None,
    turn_id: str | None = None,
    classification: str | None = None,
    source_path: str | None = None,
    start_line: int | None = None,
    end_line: int | None = None,
    actor: dict[str, Any] | None = None,
    summary: str | None = None,
    summary_source: str | None = None,
    references: list[dict[str, Any]] | None = None,
    project_binding: dict[str, Any] | None = None,
    entrypoint: str = "input_record",
) -> dict[str, Any]:
    summary, payload, evidence = build_human_input_evidence(
        text=text,
        channel=channel,
        host=host,
        session_id=session_id,
        message_index=message_index,
        turn_id=turn_id,
        classification=classification,
        source_path=source_path,
        start_line=start_line,
        end_line=end_line,
        summary=summary,
        summary_source=summary_source,
    )
    provenance = payload["input_provenance"]
    payload["input_capture"] = {
        "status": "legacy_without_text",
        "entrypoint": entrypoint,
        "diagnosed_at": utc_now(),
    }
    event_type = human_input_event_type(provenance["classification"])
    event = build_record_event(
        root=root,
        prev_event_hash=prev_event_hash,
        event_type=event_type,
        source_type="human",
        summary=summary,
        actor=actor or default_actor("human", "human"),
        payload=payload,
        evidence=evidence,
        references=references,
        project_binding=project_binding,
    )
    return attach_original_prompt(event, text)


def attach_original_prompt(event: dict[str, Any], text: str) -> dict[str, Any]:
    """Preserve the original text on a newly built human input event."""
    payload = event["payload"]
    provenance = payload["input_provenance"]
    capture = payload.setdefault("input_capture", {"entrypoint": "input_record"})
    if not isinstance(capture, dict):
        capture = {"entrypoint": "input_record"}
        payload["input_capture"] = capture
    entrypoint = capture.get("entrypoint")
    if not isinstance(entrypoint, str) or not entrypoint.strip():
        entrypoint = "input_record"
    capture["entrypoint"] = entrypoint
    provenance.pop("prompt_omission_reason", None)
    payload.pop("prompt_text", None)
    provenance.pop("prompt_text_hash", None)
    if contains_sensitive_text(text):
        provenance["prompt_omission_reason"] = "sensitive_pattern"
        capture["status"] = "omitted_sensitive"
        return attach_event_hash(event)

    payload["prompt_text"] = text
    provenance["recorded_full_text"] = True
    provenance["prompt_text_hash"] = sha256_digest(text.encode("utf-8"))
    capture["status"] = "full_text"
    if len(canonical_json(event).encode("utf-8")) > MAX_MEMBER_UNCOMPRESSED_BYTES:
        del payload["prompt_text"]
        del provenance["prompt_text_hash"]
        provenance["recorded_full_text"] = False
        provenance["prompt_omission_reason"] = "event_size_limit"
        capture["status"] = "omitted_size"
    return attach_event_hash(event)


def build_event(
    *,
    root: Path,
    prev_event_hash: str | None,
    event_type: str,
    source_type: str,
    trust_level: str,
    payload: dict[str, Any],
    actor: dict[str, Any],
    evidence: list[dict[str, Any]] | None = None,
    project_binding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _validate_builder_input(event_type, source_type, trust_level)
    redacted_payload, payload_redactions = redact_data(payload)
    redacted_evidence, evidence_redactions = redact_data(evidence or [])

    event = {
        "format": FORMAT_VERSION,
        "event_id": new_event_id(),
        "event_type": event_type,
        "source_type": source_type,
        "trust_level": trust_level,
        "created_at": utc_now(),
        "project": collect_project_context(root, project_binding),
        "actor": actor,
        "payload": redacted_payload,
        "evidence": redacted_evidence,
        "redactions": payload_redactions + evidence_redactions,
        "prev_event_hash": prev_event_hash,
        "event_hash": None,
        "signature": None,
    }
    intent_errors = validate_intent_metadata(event)
    if intent_errors:
        raise ValueError("; ".join(intent_errors))
    return attach_event_hash(event)


def default_actor(name: str, kind: str, session_id: str | None = None) -> dict[str, Any]:
    actor = {
        "declared_name": name,
        "declared_kind": kind,
    }
    if session_id:
        actor["session_id"] = session_id
    return actor


def default_bac_config() -> dict[str, Any]:
    return {
        "mode": "hybrid",
        "anchor.require": False,
        "anchor.ledger_nonce": token_hex(32),
    }


def _default_trust(event_type: str, source_type: str) -> str:
    if event_type in {"tool_command", "file_snapshot", "file_change", "test_result", "checkpoint"}:
        return "observed" if event_type != "checkpoint" else "verified"
    if source_type in {"human", "ai"}:
        return "declared"
    return "observed"


def _validate_builder_input(event_type: str, source_type: str, trust_level: str) -> None:
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unsupported event_type: {event_type}")
    if source_type not in SOURCE_TYPES:
        raise ValueError(f"unsupported source_type: {source_type}")
    source_policy_errors = validate_event_source_policy(event_type, source_type)
    if source_policy_errors:
        raise ValueError(f"{source_policy_errors[0]}. {ATTRIBUTION_REPAIR_HINT}")
    if trust_level not in TRUST_LEVELS:
        raise ValueError(f"unsupported trust_level: {trust_level}")
    if trust_level == "signed":
        raise ValueError("signed trust_level is not supported until event signatures are implemented")
    if trust_level == "anchored" and event_type != "checkpoint":
        raise ValueError("anchored trust_level is only supported for anchor checkpoint events")
