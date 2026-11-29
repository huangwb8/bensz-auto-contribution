"""Command line adapter for BAC."""

from __future__ import annotations

import argparse
import getpass
import ipaddress
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse
from pathlib import Path
from secrets import token_hex
from typing import Any

from bac.adapters.harnesses import HARNESSES, NATIVE_HOOKS, canonical_harness_id
from bac.core.anchor import (
    build_anchor_request,
    compute_anchor_hash,
    validate_anchor_receipt,
    verify_anchor_receipt,
)
from bac.core.canonicalize import canonical_json
from bac.core.hash_chain import is_sha256
from bac.core.schema import EVENT_TYPES, SOURCE_TYPES, TRUST_LEVELS
from bac.core.verify import verify_bac_file
from bac.report.inspect import timeline
from bac.service.event_builder import (
    build_anchor_checkpoint_event,
    build_genesis_event,
    build_human_input_event,
    build_record_event,
    default_actor,
)
from bac.service.evidence import collect_project_context, parse_prompt_log_blocks, resolve_project_root
from bac.service.human_input import append_human_input, find_human_input_event, human_input_idempotency_key
from bac.service.repair import repair_stale_tail
from bac.storage.bac_file import (
    DEFAULT_BAC_FILE,
    append_event,
    initialize_bac_file,
    locked_bac_file,
    read_events,
)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileExistsError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bac", description="BAC contribution attribution ledger")
    parser.add_argument("--root", default=".", help="project root directory")
    parser.add_argument("--bac-file", default=DEFAULT_BAC_FILE, help="BAC v2 container file path")

    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="create a BAC ledger with a genesis event")
    init.add_argument("--force", action="store_true", help="overwrite an existing BAC file")
    init.add_argument("--mode", choices=["local", "hybrid"], default="hybrid", help="BAC anchor mode")
    init.add_argument("--anchor-url", help="anchor service base URL for hybrid mode")
    init.add_argument("--actor-name", default="bac")
    init.add_argument("--actor-kind", default="system_tool")
    init.add_argument("--json", action="store_true", help="print machine-readable output")
    init.set_defaults(func=_cmd_init)

    record = subparsers.add_parser("record", help="append an event to a BAC ledger")
    record.add_argument("--event-type", required=True, choices=sorted(EVENT_TYPES - {"genesis"}))
    record.add_argument("--source-type", required=True, choices=sorted(SOURCE_TYPES))
    record.add_argument("--trust-level", choices=sorted(TRUST_LEVELS))
    record.add_argument("--summary", required=True)
    record.add_argument("--input-event-hash", help="append an AI intent supplement linked to an earlier human input hash")
    record.add_argument("--reference-path", action="append", default=[], help="project file used to interpret intent")
    record.add_argument("--reference-json", help="reference list with path, host reading hash and optional locator")
    record.add_argument("--path", action="append", default=[], help="project file path to snapshot")
    record.add_argument("--command-text", help="command text to record")
    record.add_argument("--exit-code", type=int, help="command exit code")
    record.add_argument("--payload-json", help="additional payload object")
    record.add_argument("--evidence-json", help="additional evidence list")
    record.add_argument("--actor-name", default=None)
    record.add_argument("--actor-kind", default=None)
    record.add_argument("--session-id")
    record.add_argument("--json", action="store_true", help="print machine-readable output")
    record.set_defaults(func=_cmd_record)

    input_parser = subparsers.add_parser("input", help="record human input received by an AI tool host")
    input_subparsers = input_parser.add_subparsers(dest="input_command", required=True)
    input_record = input_subparsers.add_parser("record", help="append a human input event with the original prompt")
    input_record.add_argument("--channel", default="ai_tool_user_message")
    input_record.add_argument("--host", help="AI tool host, such as codex or claude-code")
    input_record.add_argument("--session-id")
    input_record.add_argument("--message-index", type=int)
    input_record.add_argument("--message-file", help="read the user message from a file; stdin is used when omitted")
    input_record.add_argument("--classification", choices=["instruction", "review", "approval"])
    input_record.add_argument("--summary", help="explicit intent summary, 1..4000 characters; never silently shortened")
    input_record.add_argument("--summary-source", choices=["ai", "human"], help="summary author (default: ai for explicit summaries)")
    input_record.add_argument("--reference-path", action="append", default=[], help="project file used to interpret intent")
    input_record.add_argument("--reference-json", help="reference list with path, host reading hash and optional locator")
    input_record.add_argument("--json", action="store_true", help="print machine-readable output")
    input_record.set_defaults(func=_cmd_input_record)
    input_hook = input_subparsers.add_parser("hook", help="capture a host UserPromptSubmit event from stdin")
    input_hook.add_argument("--host", choices=NATIVE_HOOKS, required=True)
    input_hook.set_defaults(func=_cmd_input_hook)
    codex_hook = input_subparsers.add_parser("codex-hook", help="capture a Codex UserPromptSubmit event from stdin")
    codex_hook.set_defaults(func=_cmd_input_hook, host="codex")
    harness_list = input_subparsers.add_parser("harnesses", help="list known harness IDs and BAC entry points")
    harness_list.add_argument("--json", action="store_true", help="print machine-readable output")
    harness_list.set_defaults(func=_cmd_input_harnesses)
    mcp = input_subparsers.add_parser("mcp", help="serve the BAC human input tool over local stdio MCP")
    mcp_config = input_subparsers.add_parser("mcp-config", help="export local MCP settings for a host or CC Switch")
    for command in (mcp, mcp_config):
        command.add_argument("--host", type=canonical_harness_id, required=True, help="harness ID or CC Switch app ID")
    for command in (input_record, input_hook, codex_hook, mcp, mcp_config):
        # Accept the former opt-in for existing host configurations.
        command.add_argument("--store-prompt", action="store_true", help=argparse.SUPPRESS)
    mcp.set_defaults(func=_cmd_input_mcp)
    mcp_config.set_defaults(func=_cmd_input_mcp_config)
    input_import = input_subparsers.add_parser("import-log", help="import original human input blocks from a prompt log")
    input_import.add_argument("--source-file", default="Prompts.md")
    input_import.add_argument("--json", action="store_true", help="print machine-readable output")
    input_import.set_defaults(func=_cmd_input_import_log)

    verify = subparsers.add_parser("verify", help="verify a BAC ledger")
    verify.add_argument("--require-anchor", action="store_true", help="fail unless a valid remote anchor receipt exists")
    verify.add_argument("--json", action="store_true", help="print machine-readable output")
    verify.set_defaults(func=_cmd_verify)

    project = subparsers.add_parser("project", help="manage ledger project binding")
    project_commands = project.add_subparsers(dest="project_command", required=True)
    rebind = project_commands.add_parser("rebind", help="explicitly bind a relocated ledger to the current project root")
    rebind.add_argument("--json", action="store_true", help="print machine-readable output")
    rebind.set_defaults(func=_cmd_project_rebind)

    repair = subparsers.add_parser("repair", help="plan or apply constrained BAC ledger repairs")
    repair_subparsers = repair.add_subparsers(dest="repair_command", required=True)
    stale_tail = repair_subparsers.add_parser("stale-tail", help="repair a uniquely provable stale tail")
    stale_tail.add_argument("--apply", action="store_true", help="write the planned repair")
    stale_tail.add_argument("--max-events", type=int, default=8, help="maximum tail events to repair")
    stale_tail.add_argument("--json", action="store_true", help="print machine-readable output")
    stale_tail.set_defaults(func=_cmd_repair_stale_tail)

    inspect = subparsers.add_parser("inspect", help="show a contribution timeline")
    inspect.add_argument("--limit", type=int)
    inspect.add_argument("--human", action="store_true", help="shortcut for --source-type human")
    inspect.add_argument("--source-type", choices=sorted(SOURCE_TYPES), help="filter events by source type")
    inspect.add_argument("--since", help="include events at or after a UTC date or ISO-8601 timestamp")
    inspect.add_argument("--until", help="include events through a UTC date or before an ISO-8601 timestamp")
    inspect.add_argument("--on", help="include events on a single UTC date in YYYY-MM-DD format")
    inspect.add_argument("--include-prompt", action="store_true", help="include stored original prompts with --json")
    inspect.add_argument("--json", action="store_true", help="print machine-readable output")
    inspect.set_defaults(func=_cmd_inspect)

    config = subparsers.add_parser("config", help="append BAC configuration metadata")
    config_subparsers = config.add_subparsers(dest="config_command", required=True)
    config_set = config_subparsers.add_parser("set", help="set a BAC configuration value")
    config_set.add_argument(
        "key",
        choices=["mode", "anchor.url", "anchor.require", "anchor.ledger_id", "cloud.auto_anchor"],
    )
    config_set.add_argument("value")
    config_set.add_argument("--json", action="store_true", help="print machine-readable output")
    config_set.set_defaults(func=_cmd_config_set)
    config_get = config_subparsers.add_parser("get", help="print BAC configuration")
    config_get.add_argument("--json", action="store_true", help="print machine-readable output")
    config_get.set_defaults(func=_cmd_config_get)

    anchor = subparsers.add_parser("anchor", help="create and import private anchor receipts")
    anchor_subparsers = anchor.add_subparsers(dest="anchor_command", required=True)
    anchor_request = anchor_subparsers.add_parser("request", help="print a private anchor request")
    anchor_request.add_argument("--json", action="store_true", help="print machine-readable output")
    anchor_request.set_defaults(func=_cmd_anchor_request)
    anchor_import = anchor_subparsers.add_parser("import", help="append an anchored checkpoint from a receipt")
    anchor_import.add_argument("--receipt-file", required=True, help="JSON receipt returned by an anchor service")
    anchor_import.add_argument("--public-key", required=True, help="base64 raw Ed25519 public key")
    anchor_import.add_argument("--json", action="store_true", help="print machine-readable output")
    anchor_import.set_defaults(func=_cmd_anchor_import)
    anchor_push = anchor_subparsers.add_parser("push", help="submit the current head to the configured anchor service")
    anchor_push.add_argument("--public-key", help="base64 raw Ed25519 public key; fetched from service when omitted")
    anchor_push.add_argument(
        "--token",
        help="bearer token for production anchor writes; defaults to BAC_ANCHOR_API_TOKEN",
    )
    anchor_push.add_argument(
        "--allow-insecure-anchor-url",
        action="store_true",
        help="allow http/private anchor URLs for local development",
    )
    anchor_push.add_argument("--json", action="store_true", help="print machine-readable output")
    anchor_push.set_defaults(func=_cmd_anchor_push)

    cloud = subparsers.add_parser("cloud", help="connect this BAC ledger to a BAC cloud service")
    cloud_subparsers = cloud.add_subparsers(dest="cloud_command", required=True)

    cloud_register = cloud_subparsers.add_parser("register", help="register a BAC cloud account and store a local token")
    _add_cloud_auth_args(cloud_register)
    cloud_register.set_defaults(func=_cmd_cloud_register)

    cloud_login = cloud_subparsers.add_parser("login", help="log in to BAC cloud and store a local token")
    _add_cloud_auth_args(cloud_login)
    cloud_login.set_defaults(func=_cmd_cloud_login)

    cloud_link = cloud_subparsers.add_parser("link", help="bind the current .bac ledger to a cloud ledger")
    cloud_link.add_argument("--url", help="BAC cloud base URL; defaults to existing anchor.url")
    cloud_link.add_argument("--token", help="bearer token; defaults to stored credentials or BAC_ANCHOR_API_TOKEN")
    cloud_link.add_argument("--ledger-name", help="display name in BAC cloud")
    cloud_link.add_argument(
        "--allow-insecure-anchor-url",
        action="store_true",
        help="allow http/private cloud URLs for local development",
    )
    cloud_link.add_argument("--json", action="store_true", help="print machine-readable output")
    cloud_link.set_defaults(func=_cmd_cloud_link)

    cloud_status = cloud_subparsers.add_parser("status", help="show cloud binding and token status")
    cloud_status.add_argument("--url", help="BAC cloud base URL; defaults to existing anchor.url")
    cloud_status.add_argument("--token", help="bearer token; defaults to stored credentials or BAC_ANCHOR_API_TOKEN")
    cloud_status.add_argument("--json", action="store_true", help="print machine-readable output")
    cloud_status.set_defaults(func=_cmd_cloud_status)

    return parser


def _add_cloud_auth_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--url", required=True, help="BAC cloud base URL")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", help="password; prompts when omitted")
    parser.add_argument(
        "--allow-insecure-anchor-url",
        action="store_true",
        help="allow http/private cloud URLs for local development",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable output")


def _cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    actor = default_actor(args.actor_name, args.actor_kind)
    bac_config = _default_config_for_init(args.mode, args.anchor_url)
    event = build_genesis_event(root, actor, bac_config)
    initialize_bac_file(bac_path, event, force=args.force)
    output = {
        "status": "initialized",
        "bac_file": str(bac_path),
        "head_hash": event["event_hash"],
        "mode": bac_config["mode"],
    }
    _print_output(output, args.json)
    return 0


def _cmd_record(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    payload = _json_object(args.payload_json, "payload-json") if args.payload_json else {}
    evidence = _json_list(args.evidence_json, "evidence-json") if args.evidence_json else []
    if args.input_event_hash:
        if "intent_summary" in payload:
            raise ValueError("--input-event-hash cannot be combined with payload.intent_summary")
        payload["intent_summary"] = {"kind": "ai_interpretation", "author_source": "ai", "input_event_hash": args.input_event_hash}
    references = _intent_references(args)
    with locked_bac_file(bac_path):
        events = read_events(bac_path)
        if not events:
            raise FileNotFoundError(f"BAC file is empty or missing: {bac_path}")
        head_hash = events[-1].get("event_hash")
        if not isinstance(head_hash, str):
            raise ValueError("current BAC head is missing event_hash")
        config = _bac_config(events)
        if args.trust_level in {"signed", "anchored"}:
            raise ValueError(
                f"{args.trust_level} trust_level is reserved; use event signatures or bac anchor import/push"
            )

        _validate_record_payload_against_ledger(args.event_type, payload, events)
        actor = default_actor(
            args.actor_name or args.source_type,
            args.actor_kind or args.source_type,
            args.session_id,
        )
        event = build_record_event(
            root=root,
            project_binding=events[-1]["project"],
            prev_event_hash=head_hash,
            event_type=args.event_type,
            source_type=args.source_type,
            summary=args.summary,
            trust_level=args.trust_level,
            actor=actor,
            files=args.path,
            command=args.command_text,
            exit_code=args.exit_code,
            payload=payload,
            evidence=evidence,
            references=references,
        )
        append_event(bac_path, event, lock=False)
    output = {
        "status": "recorded",
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "head_hash": event["event_hash"],
        "redactions": event["redactions"],
    }
    if config.get("cloud.auto_anchor"):
        checkpoint = _anchor_push_current(root, bac_path)
        output["cloud_anchor"] = {
            "status": "anchored",
            "event_id": checkpoint["event_id"],
            "head_hash": checkpoint["event_hash"],
        }
    _print_output(output, args.json)
    return 0


def _cmd_input_record(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    references = _intent_references(args)
    if references and args.summary is None:
        raise ValueError("intent references require an explicit summary")
    bac_path = _bac_path(root, args.bac_file)
    output, events = append_human_input(
        root, bac_path, text=_read_message_text(args.message_file),
        references=references, channel=args.channel, host=args.host,
        session_id=args.session_id, message_index=args.message_index, classification=args.classification,
        summary=args.summary, summary_source=args.summary_source,
    )
    if output["recorded"]:
        _maybe_auto_anchor(root, bac_path, events, output)
    _print_output(output, args.json)
    return 0


def _cmd_input_hook(args: argparse.Namespace) -> int:
    hook = NATIVE_HOOKS[args.host]
    try:
        event = _json_object(_read_message_text(None), "hook input")
        submission = hook.parse(event)
        if submission is None:
            return 0
        root = resolve_project_root(submission.cwd)
        if args.root != "." and root != Path(args.root).resolve():
            return 0
        bac_path = _bac_path(root, args.bac_file)
        if not bac_path.is_file():
            return 0

        result, _ = append_human_input(
            root, bac_path, text=submission.text, channel="ai_tool_user_message", host=args.host,
            session_id=submission.session_id, turn_id=submission.turn_id,
        )
    except (OSError, ValueError):
        # Both hosts reserve exit 2 for a blocking hook. Avoid echoing arbitrary stdin or ledger data.
        print(f"BAC could not record the {args.host} input; check the hook payload and run bac verify.", file=sys.stderr)
        return 1
    context = (f"BAC captured this human submission as {result['input_event_hash']}. "
               "Use this value as --input-event-hash when appending an AI interpretation.")
    if args.bac_file != DEFAULT_BAC_FILE:
        context += f" Pass --bac-file {canonical_json(args.bac_file)} as a global option."
    if omission := result.get("prompt_omission_reason"):
        context += f" Original prompt omitted ({omission})."
    print(canonical_json(hook.render(context)))
    return 0


def _cmd_input_harnesses(args: argparse.Namespace) -> int:
    hosts = [harness.to_dict() for harness in HARNESSES]
    if args.json:
        print(canonical_json({"harnesses": hosts}))
    else:
        for host in hosts:
            print(f"{host['id']}\t{host['cc_switch_id']}\t{', '.join(host['modes'])}")
    return 0


def _cmd_input_mcp_config(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    launch_args = ["-m", "bac", "--root", str(root), "--bac-file", args.bac_file, "input", "mcp", "--host", args.host]
    name = "bac_" + args.host.replace("-", "_")
    print(json.dumps({"mcpServers": {name: {"command": os.path.abspath(sys.executable), "args": launch_args}}}, indent=2))
    return 0


def _cmd_input_mcp(args: argparse.Namespace) -> int:
    try:
        from bac.adapters.input_mcp import run_input_server
    except ModuleNotFoundError as exc:
        if exc.name != "mcp":
            raise
        raise ValueError("MCP support requires installing 'bensz-auto-contribution[mcp]'") from None

    root = Path(args.root).resolve()
    run_input_server(root, _bac_path(root, args.bac_file), host=args.host)
    return 0


def _cmd_input_import_log(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    source_path = _project_relative_path(root, args.source_file)
    absolute_source = root / source_path
    if not absolute_source.exists():
        events = read_events(bac_path)
        if not events:
            raise FileNotFoundError(f"BAC file is empty or missing: {bac_path}")
        output = {
            "status": "skipped",
            "recorded": 0,
            "skipped": 0,
            "source_file": source_path.as_posix(),
            "reason": "source_file_missing",
            "head_hash": events[-1].get("event_hash"),
        }
        _print_output(output, args.json)
        return 0

    blocks = parse_prompt_log_blocks(_read_message_text(str(absolute_source)))
    recorded = 0
    skipped = 0
    imported_events: list[dict[str, Any]] = []
    with locked_bac_file(bac_path):
        events = read_events(bac_path)
        if not events:
            raise FileNotFoundError(f"BAC file is empty or missing: {bac_path}")
        known_events = list(events)
        for block in blocks:
            head_hash = known_events[-1].get("event_hash")
            if not isinstance(head_hash, str):
                raise ValueError("current BAC head is missing event_hash")
            event = build_human_input_event(
                root=root,
                project_binding=known_events[-1]["project"],
                prev_event_hash=head_hash,
                text=block["text"],
                channel="prompt_log",
                source_path=source_path.as_posix(),
                start_line=block["start_line"],
                end_line=block["end_line"],
            )
            key = human_input_idempotency_key(event)
            if find_human_input_event(known_events, key):
                skipped += 1
                continue
            legacy_hash = block.get("legacy_message_hash")
            if legacy_hash:
                legacy = find_human_input_event(known_events, (*key[:-1], legacy_hash))
                if legacy and legacy["payload"]["input_provenance"]["recorded_full_text"] is False and (
                    "prompt_omission_reason" not in legacy["payload"]["input_provenance"]
                ):
                    skipped += 1
                    continue
            append_event(bac_path, event, lock=False)
            known_events.append(event)
            imported_events.append(event)
            recorded += 1

    output: dict[str, Any] = {
        "status": "imported" if recorded else "skipped",
        "recorded": recorded,
        "skipped": skipped,
        "source_file": source_path.as_posix(),
        "head_hash": known_events[-1].get("event_hash"),
        "event_ids": [event["event_id"] for event in imported_events],
        "prompt_omissions": {
            event["event_id"]: reason
            for event in imported_events
            if (reason := event["payload"]["input_provenance"].get("prompt_omission_reason"))
        },
    }
    if recorded:
        _maybe_auto_anchor(root, bac_path, events, output)
    _print_output(output, args.json)
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    try:
        events = read_events(bac_path)
    except ValueError:
        events = []
    config = _bac_config(events)
    effective_require_anchor = args.require_anchor or bool(config.get("anchor.require"))
    report = verify_bac_file(bac_path, require_anchor=effective_require_anchor)
    if args.json:
        print(canonical_json(report.to_dict()))
    else:
        print(f"status: {report.status}")
        print(f"checked_events: {report.checked_events}")
        print(f"head_hash: {report.head_hash}")
        print(f"signature_status: {report.signature_status}")
        print(f"anchor_status: {report.anchor_status}")
        for warning in report.warnings:
            print(f"warning: {warning}")
        for error in report.errors:
            print(f"error: {error}")
    return 0 if report.status in {"pass", "warn"} else 1


def _cmd_project_rebind(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    # Rebinding is an explicit local operation; never change old events or
    # anchor automatically. The next normal write uses this event's root.
    with locked_bac_file(bac_path):
        report = verify_bac_file(bac_path)
        if report.errors:
            raise ValueError(f"cannot rebind invalid BAC file: {'; '.join(report.errors)}")
        events = read_events(bac_path)
        previous = events[-1]["project"]
        current = collect_project_context(root)
        if current["root_path"] == previous["root_path"]:
            _print_output({"status": "unchanged", "head_hash": events[-1]["event_hash"]}, args.json)
            return 0
        current["root_hash"] = events[0]["project"]["root_hash"]
        event = build_record_event(
            root=root,
            project_binding=current,
            prev_event_hash=events[-1]["event_hash"],
            event_type="verification",
            source_type="system",
            summary="Explicitly rebound ledger to relocated project root",
            actor=default_actor("bac", "system_tool"),
            payload={"project_rebinding": {
                "format": "bac.project_rebinding.v1",
                "from_root_path": previous["root_path"],
                "to_root_path": current["root_path"],
            }},
        )
        append_event(bac_path, event, lock=False)
    _print_output({"status": "rebound", "event_id": event["event_id"], "head_hash": event["event_hash"]}, args.json)
    return 0


def _cmd_repair_stale_tail(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    result = repair_stale_tail(
        root,
        _bac_path(root, args.bac_file),
        apply=args.apply,
        max_events=args.max_events,
    )
    _print_output(result, args.json)
    return 1 if result.get("status") == "refused" else 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    if args.include_prompt and not args.json:
        raise ValueError("--include-prompt requires --json")
    source_type = args.source_type
    if args.human:
        if source_type and source_type != "human":
            raise ValueError("--human cannot be combined with --source-type other than human")
        source_type = "human"
    events = read_events(_bac_path(root, args.bac_file))
    items = timeline(
        events,
        limit=args.limit,
        source_type=source_type,
        since=args.since,
        until=args.until,
        on=args.on,
        include_prompt=args.include_prompt,
    )
    if args.json:
        print(canonical_json(items))
    else:
        for item in items:
            metadata = item.get("intent_summary")
            label = _intent_label(metadata) if metadata else ""
            print(
                f"{item['created_at']}  {item['event_type']}  "
                f"{item['source_type']}/{item['trust_level']}  {label}{item['summary']}"
            )
            for supplement in item.get("intent_supplements", []):
                print(f"  ai/{supplement['trust_level']}  {_intent_label(supplement['intent_summary'])}{supplement['summary']}  ({supplement['event_hash']})")
    return 0


def _intent_label(metadata: dict[str, Any]) -> str:
    kind = metadata.get("kind")
    if not isinstance(kind, str):
        return ""
    return {
        "ai_interpretation": "[AI interpretation; not human confirmation] ",
        "human_summary": "[human-provided summary] ",
        "excerpt": "[excerpt; intent not yet interpreted] ",
    }.get(kind, "")


def _cmd_config_set(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    with locked_bac_file(bac_path):
        events = read_events(bac_path)
        if not events:
            raise FileNotFoundError(f"BAC file is empty or missing: {bac_path}")
        config = _bac_config(events)
        if args.key == "mode":
            if args.value not in {"local", "hybrid"}:
                raise ValueError("mode must be local or hybrid")
            config["mode"] = args.value
        elif args.key == "anchor.require":
            config["anchor.require"] = _parse_bool(args.value)
        elif args.key == "anchor.url":
            config["anchor.url"] = args.value
        elif args.key == "anchor.ledger_id":
            config["anchor.ledger_id"] = args.value
        elif args.key == "cloud.auto_anchor":
            config["cloud.auto_anchor"] = _parse_bool(args.value)
        if not isinstance(config.get("anchor.ledger_nonce"), str):
            config["anchor.ledger_nonce"] = token_hex(32)
        event = _append_config_event(root, bac_path, events, config, f"Updated BAC config: {args.key}", lock=False)
    _print_output({"status": "configured", "key": args.key, "head_hash": event["event_hash"]}, args.json)
    return 0


def _cmd_config_get(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    config = _bac_config(read_events(_bac_path(root, args.bac_file)))
    _print_output(config, args.json)
    return 0


def _cmd_anchor_request(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    events = read_events(_bac_path(root, args.bac_file))
    if not events:
        raise FileNotFoundError("BAC file is empty or missing")
    request = _build_request_for_current_head(events)
    _print_output(request, args.json)
    return 0


def _cmd_anchor_import(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    events = read_events(bac_path)
    if not events:
        raise FileNotFoundError(f"BAC file is empty or missing: {bac_path}")
    receipt = _read_json_file(Path(args.receipt_file), "receipt-file")
    event = _append_anchor_checkpoint(root, bac_path, events, receipt, args.public_key)
    output = {"status": "anchored", "event_id": event["event_id"], "head_hash": event["event_hash"]}
    _print_output(output, args.json)
    return 0


def _cmd_anchor_push(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    event = _anchor_push_current(
        root,
        bac_path,
        public_key=args.public_key,
        token=args.token,
        allow_insecure=args.allow_insecure_anchor_url,
    )
    output = {"status": "anchored", "event_id": event["event_id"], "head_hash": event["event_hash"]}
    _print_output(output, args.json)
    return 0


def _cmd_cloud_register(args: argparse.Namespace) -> int:
    _validate_anchor_push_url(args.url, allow_insecure=args.allow_insecure_anchor_url)
    password = args.password or getpass.getpass("BAC cloud password: ")
    response = _post_cloud_json(args.url, "/api/v1/auth/register", {"email": args.email, "password": password})
    _store_cloud_token(args.url, response["token"], response.get("user", {}).get("email"))
    _print_output(
        {
            "status": "registered",
            "url": args.url.rstrip("/"),
            "email": response.get("user", {}).get("email"),
            "token": response["token"],
        },
        args.json,
    )
    return 0


def _cmd_cloud_login(args: argparse.Namespace) -> int:
    _validate_anchor_push_url(args.url, allow_insecure=args.allow_insecure_anchor_url)
    password = args.password or getpass.getpass("BAC cloud password: ")
    response = _post_cloud_json(args.url, "/api/v1/auth/login", {"email": args.email, "password": password})
    _store_cloud_token(args.url, response["token"], response.get("user", {}).get("email"))
    _print_output(
        {
            "status": "logged_in",
            "url": args.url.rstrip("/"),
            "email": response.get("user", {}).get("email"),
            "token": response["token"],
        },
        args.json,
    )
    return 0


def _cmd_cloud_link(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    bac_path = _bac_path(root, args.bac_file)
    events = read_events(bac_path)
    if not events:
        raise FileNotFoundError(f"BAC file is empty or missing: {bac_path}")
    _check_project_before_remote_write(root, bac_path, events)
    config = _bac_config(events)
    anchor_url = args.url or config.get("anchor.url")
    if not isinstance(anchor_url, str) or not anchor_url:
        raise ValueError("cloud URL is missing; pass --url or configure anchor.url")
    _validate_anchor_push_url(anchor_url, allow_insecure=args.allow_insecure_anchor_url)
    token = args.token or os.getenv("BAC_ANCHOR_API_TOKEN") or _cloud_token_for(anchor_url)
    if not token:
        raise ValueError("BAC cloud token is missing; run bac cloud login/register or pass --token")
    ledger_name = args.ledger_name or root.name or "BAC ledger"
    response = _post_cloud_json(
        anchor_url,
        "/api/v1/cloud/ledgers",
        {"display_name": ledger_name},
        token=token,
    )
    config.update(
        {
            "mode": "hybrid",
            "anchor.url": anchor_url.rstrip("/"),
            "anchor.require": True,
            "anchor.ledger_id": response["ledger_id"],
            "cloud.auto_anchor": True,
            "anchor.allow_insecure": bool(args.allow_insecure_anchor_url),
        }
    )
    if not isinstance(config.get("anchor.ledger_nonce"), str):
        config["anchor.ledger_nonce"] = token_hex(32)
    event = _append_config_event(root, bac_path, events, config, "Linked BAC ledger to cloud")
    checkpoint = _anchor_push_current(
        root,
        bac_path,
        token=token,
        allow_insecure=args.allow_insecure_anchor_url,
    )
    output = {
        "status": "linked",
        "url": anchor_url.rstrip("/"),
        "ledger_id": response["ledger_id"],
        "config_event_id": event["event_id"],
        "anchored_event_id": checkpoint["event_id"],
        "head_hash": checkpoint["event_hash"],
        "auto_anchor": True,
    }
    _print_output(output, args.json)
    return 0


def _cmd_cloud_status(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    config = _bac_config(read_events(_bac_path(root, args.bac_file)))
    anchor_url = args.url or config.get("anchor.url")
    token = args.token or os.getenv("BAC_ANCHOR_API_TOKEN") or (
        _cloud_token_for(anchor_url) if isinstance(anchor_url, str) else None
    )
    output: dict[str, Any] = {
        "status": "configured" if anchor_url else "not_configured",
        "url": anchor_url,
        "ledger_id": config.get("anchor.ledger_id"),
        "anchor_required": bool(config.get("anchor.require")),
        "auto_anchor": bool(config.get("cloud.auto_anchor")),
        "token_available": bool(token),
    }
    if isinstance(anchor_url, str) and token:
        output["cloud"] = _get_cloud_json(anchor_url, "/api/v1/cloud/me", token=token)
    _print_output(output, args.json)
    return 0


def _bac_path(root: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path
    return root / path


def _json_object(raw: str, label: str) -> dict[str, Any]:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _json_list(raw: str, label: str) -> list[dict[str, Any]]:
    value = json.loads(raw)
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"{label} must be a JSON list of objects")
    return value


def _intent_references(args: argparse.Namespace) -> list[dict[str, Any]]:
    references = [{"path": path} for path in args.reference_path]
    if args.reference_json:
        explicit = _json_list(args.reference_json, "reference-json")
        if any(not isinstance(item.get("path"), str) or not is_sha256(item.get("hash")) for item in explicit):
            raise ValueError("reference-json requires path and a sha256:<hex> host reading hash")
        references.extend(explicit)
    return references


def _validate_record_payload_against_ledger(
    event_type: str,
    payload: dict[str, Any],
    events: list[dict[str, Any]],
) -> None:
    if event_type != "human_approval" or "approves_event_hash" not in payload:
        return
    approved_hash = payload.get("approves_event_hash")
    if not is_sha256(approved_hash):
        raise ValueError("payload.approves_event_hash must be sha256:<hex>")
    previous_hashes = {
        event.get("event_hash")
        for event in events
        if isinstance(event.get("event_hash"), str)
    }
    if approved_hash not in previous_hashes:
        raise ValueError("payload.approves_event_hash must reference an earlier event_hash in this ledger")


def _read_message_text(message_file: str | None) -> str:
    if message_file:
        return Path(message_file).read_bytes().decode("utf-8")
    stream = getattr(sys.stdin, "buffer", None)
    return stream.read().decode("utf-8") if stream is not None else sys.stdin.read()


def _project_relative_path(root: Path, raw_path: str) -> Path:
    project_root = root.resolve()
    resolved = (project_root / raw_path).resolve()
    try:
        relative = resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(f"source-file is outside project root: {raw_path}") from exc
    return relative


def _maybe_auto_anchor(
    root: Path,
    bac_path: Path,
    events_before: list[dict[str, Any]],
    output: dict[str, Any],
) -> None:
    config = _bac_config(events_before)
    if not config.get("cloud.auto_anchor"):
        return
    checkpoint = _anchor_push_current(root, bac_path)
    output["cloud_anchor"] = {
        "status": "anchored",
        "event_id": checkpoint["event_id"],
        "head_hash": checkpoint["event_hash"],
    }


def _default_config_for_init(mode: str, anchor_url: str | None) -> dict[str, Any]:
    from bac.service.event_builder import default_bac_config

    config = default_bac_config()
    config["mode"] = mode
    if anchor_url:
        config["anchor.url"] = anchor_url
    return config


def _bac_config(events: list[dict[str, Any]]) -> dict[str, Any]:
    config: dict[str, Any] = {"mode": "hybrid", "anchor.require": False}
    for event in events:
        payload = event.get("payload", {})
        if not isinstance(payload, dict):
            continue
        update = payload.get("bac_config")
        if isinstance(update, dict):
            config.update(update)
    return config


def _append_config_event(
    root: Path,
    bac_path: Path,
    events: list[dict[str, Any]],
    config: dict[str, Any],
    summary: str,
    *,
    lock: bool = True,
) -> dict[str, Any]:
    event = build_record_event(
        root=root,
        project_binding=events[-1]["project"],
        prev_event_hash=events[-1]["event_hash"],
        event_type="verification",
        source_type="system",
        summary=summary,
        trust_level="observed",
        actor=default_actor("bac", "system_tool"),
        payload={"bac_config": config},
    )
    append_event(bac_path, event, lock=lock)
    return event


def _check_project_before_remote_write(root: Path, bac_path: Path, events: list[dict[str, Any]]) -> None:
    report = verify_bac_file(bac_path)
    if report.errors:
        raise ValueError(f"cannot write invalid BAC file: {'; '.join(report.errors)}")
    collect_project_context(root, events[-1]["project"])


def _anchor_push_current(
    root: Path,
    bac_path: Path,
    *,
    public_key: str | None = None,
    token: str | None = None,
    allow_insecure: bool = False,
) -> dict[str, Any]:
    events = read_events(bac_path)
    if not events:
        raise FileNotFoundError(f"BAC file is empty or missing: {bac_path}")
    _check_project_before_remote_write(root, bac_path, events)
    config = _bac_config(events)
    anchor_url = config.get("anchor.url")
    if not isinstance(anchor_url, str) or not anchor_url:
        raise ValueError("anchor.url is not configured; run bac config set anchor.url <url>")
    _validate_anchor_push_url(anchor_url, allow_insecure=allow_insecure or bool(config.get("anchor.allow_insecure")))

    request = _build_request_for_current_head(events)
    resolved_token = token or os.getenv("BAC_ANCHOR_API_TOKEN") or _cloud_token_for(anchor_url)
    receipt = _post_anchor_request(anchor_url, request, token=resolved_token)
    resolved_public_key = public_key or _fetch_public_key(anchor_url, receipt.get("key_id"))
    return _append_anchor_checkpoint(root, bac_path, events, receipt, resolved_public_key)


def _build_request_for_current_head(events: list[dict[str, Any]]) -> dict[str, Any]:
    config = _bac_config(events)
    ledger_nonce = config.get("anchor.ledger_nonce")
    if not isinstance(ledger_nonce, str) or not ledger_nonce:
        raise ValueError("anchor.ledger_nonce is missing; run bac config set mode hybrid")
    head_hash = events[-1].get("event_hash")
    if not isinstance(head_hash, str):
        raise ValueError("current BAC head is missing event_hash")
    sequence = sum(
        1
        for event in events
        if event.get("event_type") == "checkpoint"
        and isinstance(event.get("payload"), dict)
        and isinstance(event["payload"].get("anchor"), dict)
    ) + 1
    return build_anchor_request(
        head_hash=head_hash,
        ledger_nonce=ledger_nonce,
        sequence=sequence,
        ledger_id=config.get("anchor.ledger_id") if isinstance(config.get("anchor.ledger_id"), str) else None,
        client_summary=_cloud_client_summary(events),
    )


def _cloud_client_summary(events: list[dict[str, Any]]) -> dict[str, Any]:
    source_counts: dict[str, int] = {}
    trust_counts: dict[str, int] = {}
    for event in events:
        source = event.get("source_type")
        trust = event.get("trust_level")
        if isinstance(source, str):
            source_counts[source] = source_counts.get(source, 0) + 1
        if isinstance(trust, str):
            trust_counts[trust] = trust_counts.get(trust, 0) + 1
    head = events[-1]
    return {
        "event_count": len(events),
        "source_counts": source_counts,
        "trust_counts": trust_counts,
        "head_event_id": head.get("event_id"),
        "head_event_type": head.get("event_type"),
        "head_source_type": head.get("source_type"),
        "head_trust_level": head.get("trust_level"),
        "head_created_at": head.get("created_at"),
        "redaction_count": sum(
            len(event.get("redactions", [])) for event in events if isinstance(event.get("redactions"), list)
        ),
    }


def _append_anchor_checkpoint(
    root: Path,
    bac_path: Path,
    events: list[dict[str, Any]],
    receipt: dict[str, Any],
    public_key: str,
) -> dict[str, Any]:
    config = _bac_config(events)
    ledger_nonce = config.get("anchor.ledger_nonce")
    if not isinstance(ledger_nonce, str) or not ledger_nonce:
        raise ValueError("anchor.ledger_nonce is missing; run bac config set mode hybrid")
    head_hash = events[-1].get("event_hash")
    if not isinstance(head_hash, str):
        raise ValueError("current BAC head is missing event_hash")
    expected_anchor_hash = compute_anchor_hash(head_hash, ledger_nonce)
    if receipt.get("anchor_hash") != expected_anchor_hash:
        raise ValueError("receipt anchor_hash does not match the current BAC head")
    receipt_errors = validate_anchor_receipt(receipt)
    if receipt_errors:
        raise ValueError("; ".join(receipt_errors))
    verification = verify_anchor_receipt(receipt, public_key)
    if not verification.valid:
        raise ValueError("; ".join(verification.errors))
    event = build_anchor_checkpoint_event(
        root=root,
        project_binding=events[-1]["project"],
        prev_event_hash=head_hash,
        anchor_receipt=receipt,
        ledger_nonce=ledger_nonce,
        anchor_public_key=public_key,
    )
    append_event(bac_path, event)
    return event


def _read_json_file(path: Path, label: str) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} must contain a JSON object")
    return value


def _post_anchor_request(anchor_url: str, request: dict[str, Any], token: str | None = None) -> dict[str, Any]:
    return _post_cloud_json(anchor_url, "/api/v1/anchors", request, token=token)


def _post_cloud_json(base_url: str, path: str, payload: dict[str, Any], token: str | None = None) -> dict[str, Any]:
    url = base_url.rstrip("/") + path
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    http_request = urllib.request.Request(
        url,
        data=canonical_json(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    return _open_json(http_request, "anchor service response")


def _get_cloud_json(base_url: str, path: str, token: str | None = None) -> dict[str, Any]:
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    http_request = urllib.request.Request(base_url.rstrip("/") + path, headers=headers, method="GET")
    return _open_json(http_request, "cloud service response")


def _open_json(http_request: urllib.request.Request, label: str) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(http_request, timeout=15) as response:
            return _json_response(response.read(), label)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise ValueError(f"cloud request failed with HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ValueError(f"cloud request failed: {exc}") from exc


def _fetch_public_key(anchor_url: str, key_id: Any) -> str:
    url = anchor_url.rstrip("/") + "/api/v1/public-keys"
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            payload = _json_response(response.read(), "public-keys response")
    except urllib.error.URLError as exc:
        raise ValueError(f"failed to fetch anchor public key: {exc}") from exc
    keys = payload.get("keys")
    if not isinstance(keys, list):
        raise ValueError("public-keys response is missing keys")
    for item in keys:
        if isinstance(item, dict) and item.get("key_id") == key_id and isinstance(item.get("public_key"), str):
            return item["public_key"]
    raise ValueError(f"anchor public key not found for key_id: {key_id}")


def _validate_anchor_push_url(anchor_url: str, allow_insecure: bool = False) -> None:
    parsed = urlparse(anchor_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("unsafe anchor.url: only http(s) URLs with a hostname are supported")
    if allow_insecure:
        return
    if parsed.scheme != "https":
        raise ValueError("unsafe anchor.url: https is required unless --allow-insecure-anchor-url is set")

    hostname = parsed.hostname
    if hostname.lower() == "localhost":
        raise ValueError("unsafe anchor.url: local hostnames are not allowed by default")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        for resolved in _resolve_host_addresses(hostname, parsed.port):
            if _is_unsafe_address(resolved):
                raise ValueError("unsafe anchor.url: hostname resolves to a private, local, reserved, or multicast address")
        return
    if _is_unsafe_address(address):
        raise ValueError("unsafe anchor.url: private, local, reserved, or multicast addresses are not allowed")


def _resolve_host_addresses(hostname: str, port: int | None) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        infos = socket.getaddrinfo(hostname, port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"unsafe anchor.url: hostname could not be resolved: {hostname}") from exc
    addresses = []
    for family, _type, _proto, _canonname, sockaddr in infos:
        if family in {socket.AF_INET, socket.AF_INET6}:
            addresses.append(ipaddress.ip_address(sockaddr[0]))
    if not addresses:
        raise ValueError(f"unsafe anchor.url: hostname did not resolve to an IP address: {hostname}")
    return addresses


def _is_unsafe_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        address.is_loopback
        or address.is_link_local
        or address.is_private
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def _json_response(raw: bytes, label: str) -> dict[str, Any]:
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _credentials_path() -> Path:
    configured = os.getenv("BAC_CLOUD_CREDENTIALS_FILE")
    if configured:
        return Path(configured)
    config_home = os.getenv("XDG_CONFIG_HOME")
    base = Path(config_home) if config_home else Path.home() / ".config"
    return base / "bac" / "credentials.json"


def _store_cloud_token(url: str, token: str, email: Any = None) -> None:
    path = _credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    credentials = _read_credentials(path)
    services = credentials.setdefault("services", {})
    services[url.rstrip("/")] = {"token": token, "email": email}
    path.write_text(json.dumps(credentials, indent=2, sort_keys=True), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def _cloud_token_for(url: str) -> str | None:
    credentials = _read_credentials(_credentials_path())
    service = credentials.get("services", {}).get(url.rstrip("/"))
    if isinstance(service, dict) and isinstance(service.get("token"), str):
        return service["token"]
    return None


def _read_credentials(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"services": {}}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"services": {}}
    if not isinstance(value, dict):
        return {"services": {}}
    if not isinstance(value.get("services"), dict):
        value["services"] = {}
    return value


def _parse_bool(raw: str) -> bool:
    normalized = raw.lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError("boolean configuration values must be true or false")


def _print_output(output: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(canonical_json(output))
    else:
        for key, value in output.items():
            print(f"{key}: {value}")
