import copy
import io
import json
from concurrent.futures import ThreadPoolExecutor

from bac.adapters.cli import main
from bac.core.hash_chain import attach_event_hash, sha256_digest
from bac.core.verify import verify_events
from bac.service.event_builder import build_human_input_event
from bac.service.human_input import append_human_input
from bac.storage.bac_file import DEFAULT_BAC_FILE, append_event, read_events


def run(root, monkeypatch, capsys, *args, stdin=""):
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    code = main(["--root", str(root), *args])
    return code, capsys.readouterr()


def hook_payload(root, **kwargs):
    return json.dumps({
        "hook_event_name": "UserPromptSubmit", "cwd": str(root),
        "session_id": "session-1", "turn_id": "turn-1", "prompt": "继续", **kwargs,
    })


def test_summary_receipts_and_capture_diagnostics(tmp_path, monkeypatch, capsys):
    prompt = "  第一行\r\n第二行  \n"
    summary = "同一摘要"

    def invoke(*args, stdin=""):
        code, output = run(tmp_path, monkeypatch, capsys, *args, "--json", stdin=stdin)
        assert code == 0, output.err
        assert "第一行" not in output.out and "private-fixture" not in output.out
        return json.loads(output.out)

    invoke("init", "--mode", "local")
    manual = ("record", "--event-type", "human_instruction", "--source-type", "human", "--summary", summary)
    explicit = invoke(*manual, "--summary-only-reason", "旧日志 password=private-fixture")
    compat = invoke(*manual)
    for receipt, status in [(explicit, "manual_summary"), (compat, "legacy_without_text")]:
        assert receipt["status"] == "recorded"
        assert receipt["capture_status"] == status
        assert receipt["capture_entrypoint"] == "manual_record"
        assert receipt["recorded_full_text"] is False
        assert "bac input record" in receipt["warnings"][0]
    assert explicit["capture_reason"] == "旧日志 [REDACTED]"

    args = ("input", "record", "--host", "codex", "--session-id", "s", "--message-index", "1", "--summary", summary)
    full = invoke(*args, stdin=prompt)
    retry = invoke(*args, stdin=prompt)
    assert retry["status"] == "skipped" and retry["input_event_hash"] == full["input_event_hash"]
    assert retry["capture_status"] == "full_text" and retry["recorded_full_text"] is True
    items = invoke("inspect", "--human")
    assert [item["event_hash"] for item in items] == [explicit["head_hash"], compat["head_hash"], full["input_event_hash"]]
    assert all(item["summary"] == summary and "prompt_text" not in item for item in items)
    captures = [item["input_capture"] for item in items]
    assert [c["entrypoint"] for c in captures] == ["manual_record", "manual_record", "shell"]
    assert [c["status"] for c in captures] == ["manual_summary", "legacy_without_text", "full_text"]
    assert captures[0]["reason"] == explicit["capture_reason"]
    assert captures[1]["reason"] == "legacy_manual_record"
    assert captures[2]["diagnosed_at"]
    assert items[2]["input_provenance"]["prompt_text_hash"] == sha256_digest(prompt.encode())
    report = invoke("verify")
    doctor = invoke("input", "doctor")
    assert not report["errors"]
    assert report["input_capture"]["capture_gap_count"] == 2
    assert all(doctor["input_capture"][k] == v for k, v in report["input_capture"].items())
    assert any("2 human input capture gaps" in warning for warning in report["warnings"])


def test_codex_steers_keep_distinct_human_inputs(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    hook = hook_payload(tmp_path)
    notices = []
    for _ in range(2):
        code, output = run(tmp_path, monkeypatch, capsys, "input", "codex-hook", stdin=hook)
        assert code == 0 and not output.err and "继续" not in output.out
        notices.append(json.loads(output.out)["hookSpecificOutput"]["additionalContext"])
    code, _ = run(tmp_path, monkeypatch, capsys, "input", "record", "--host", "codex",
                  "--session-id", "session-1", stdin="继续")
    assert code == 0
    retry = ("input", "record", "--host", "codex", "--session-id", "session-1", "--message-index", "3", "--json")
    code, output = run(tmp_path, monkeypatch, capsys, *retry, stdin="继续")
    assert code == 0 and json.loads(output.out)["status"] == "skipped"

    events = read_events(tmp_path / DEFAULT_BAC_FILE)[1:]
    assert [e["source_type"] for e in events] == ["human"] * 3
    provenance = [e["payload"]["input_provenance"] for e in events]
    assert [p["message_index"] for p in provenance] == [1, 2, 3]
    assert [p["turn_id"] for p in provenance[:2]] == ["turn-1", "turn-1"]
    assert len({p["message_hash"] for p in provenance}) == 1
    assert [e["payload"]["prompt_text"] for e in events] == ["继续"] * 3
    assert all(event["event_hash"] in notice for event, notice in zip(events, notices))


def test_null_provenance_still_warns_about_missing_prompt(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    code, output = run(tmp_path, monkeypatch, capsys, "record", "--event-type", "human_instruction",
                       "--source-type", "human", "--summary", "摘要", "--payload-json", '{"input_provenance":null}')
    assert code == 0 and "capture_status: legacy_without_text" in output.out
    assert "bac input record" in output.out


def test_original_prompt_is_exact_and_export_is_explicit(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    prompt = "  请记录原始输入\r\n" + "中" * 4300 + "\r\n  "
    path = tmp_path / "prompt.txt"
    path.write_bytes(prompt.encode("utf-8"))
    code, _ = run(tmp_path, monkeypatch, capsys, "input", "record",
                  "--message-file", str(path), "--summary", "本轮需求摘要")
    assert code == 0
    code, normal = run(tmp_path, monkeypatch, capsys, "inspect", "--human", "--json")
    assert code == 0 and "prompt_text" not in json.loads(normal.out)[0]
    code, export = run(tmp_path, monkeypatch, capsys, "inspect", "--human", "--include-prompt", "--json")
    item, = json.loads(export.out)
    assert item["prompt_text"] == prompt and item["summary"] == "本轮需求摘要"
    assert item["input_provenance"]["recorded_full_text"] is True
    assert item["input_provenance"]["prompt_text_hash"] == sha256_digest(prompt.encode("utf-8"))

    events = read_events(tmp_path / DEFAULT_BAC_FILE)
    assert not verify_events(events).errors
    tampered = copy.deepcopy(events[-1])
    tampered["payload"]["prompt_text"] = prompt.lstrip()
    tampered = attach_event_hash(tampered)
    assert any("prompt_text_hash" in error for error in verify_events([events[0], tampered]).errors)


def test_codex_hook_omits_raw_secrets_and_scope(tmp_path, monkeypatch, capsys):
    root = tmp_path / "workspace"
    root.mkdir()
    run(root, monkeypatch, capsys, "init", "--mode", "local")
    args = ("input", "codex-hook")
    for payload in (hook_payload(tmp_path), hook_payload(root, agent_id="subagent"), hook_payload(root, prompt="")):
        code, _ = run(root, monkeypatch, capsys, *args, stdin=payload)
        assert code == 0
    code, output = run(root, monkeypatch, capsys, *args, stdin=hook_payload(root, prompt="password=synthetic-fixture-secret"))
    assert code == 0 and "synthetic-fixture-secret" not in output.out and not output.err
    assert "sensitive_pattern" in output.out
    genesis, event = read_events(root / DEFAULT_BAC_FILE)
    assert "synthetic-fixture-secret" not in json.dumps(event)
    payload = event["payload"]
    assert "prompt_text" not in payload
    assert payload["input_provenance"]["recorded_full_text"] is False
    assert payload["input_provenance"]["prompt_omission_reason"] == "sensitive_pattern"
    report = verify_events([genesis, event])
    assert not report.errors and report.input_capture["capture_gap_count"] == 0
    assert report.input_capture["omitted_sensitive"] == 1


def test_claude_hook_accepts_no_turn_id_and_has_independent_session_indices(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    hook = json.loads(hook_payload(tmp_path))
    code, _ = run(tmp_path, monkeypatch, capsys, "input", "hook", "--host", "codex", stdin=json.dumps(hook))
    assert code == 0

    del hook["turn_id"]
    hook["agent_type"] = "custom-main-agent"
    hook["prompt"] = "  继续\r\n"
    args = ("input", "hook", "--host", "claude-code")
    notices = []
    for _ in range(2):
        code, output = run(tmp_path, monkeypatch, capsys, *args, stdin=json.dumps(hook))
        assert code == 0 and not output.err and "继续" not in output.out
        notices.append(json.loads(output.out)["hookSpecificOutput"]["additionalContext"])

    genesis, codex, *claude = read_events(tmp_path / DEFAULT_BAC_FILE)
    assert codex["payload"]["input_provenance"]["message_index"] == 1
    assert codex["payload"]["prompt_text"] == "继续"
    for index, (event, notice) in enumerate(zip(claude, notices, strict=True), start=1):
        payload = event["payload"]
        provenance = payload["input_provenance"]
        assert event["source_type"] == "human" and event["event_hash"] in notice
        assert provenance["host"] == "claude-code" and provenance["message_index"] == index
        assert "turn_id" not in provenance and payload["prompt_text"] == hook["prompt"]
    assert not verify_events([genesis, codex, *claude]).errors


def test_claude_hook_skips_agent_and_background_notifications(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    hook = json.loads(hook_payload(tmp_path))
    del hook["turn_id"]
    args = ("input", "hook", "--host", "claude-code")
    messages = (
        dict(hook, agent_id="agent-one"),
        dict(hook, hook_event_name="Stop"),
        dict(hook, prompt="  <task-notification>tool result</task-notification>\n"),
        dict(hook, prompt='<cross-session-message from="worker">result</cross-session-message>'),
        dict(hook, prompt='<teammate-message teammate_id="worker">result</teammate-message>'),
        dict(hook, prompt='<channel source="service">incoming event</channel>'),
    )
    for message in messages:
        code, output = run(tmp_path, monkeypatch, capsys, *args, stdin=json.dumps(message))
        assert code == 0 and not output.out and not output.err
    assert len(read_events(tmp_path / DEFAULT_BAC_FILE)) == 1

    hook["prompt"] = "请检查代码是否支持 <task-notification> 标签。"
    code, _ = run(tmp_path, monkeypatch, capsys, *args, stdin=json.dumps(hook))
    assert code == 0 and len(read_events(tmp_path / DEFAULT_BAC_FILE)) == 2


def test_concurrent_auto_indices_are_unique(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    path = tmp_path / DEFAULT_BAC_FILE

    def submit(_):
        receipt, _ = append_human_input(tmp_path, path, text="继续", host="codex", session_id="same",
                                        channel="ai_tool_user_message", turn_id="same-turn")
        return receipt

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(submit, range(4)))
    assert sorted(r["message_index"] for r in results) == [1, 2, 3, 4]
    assert not verify_events(read_events(path)).errors


def test_prompt_size_fallback_and_raw_fields_require_provenance(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    monkeypatch.setattr("bac.service.event_builder.MAX_MEMBER_UNCOMPRESSED_BYTES", 4096)
    code, output = run(tmp_path, monkeypatch, capsys, "input", "record", "--json", stdin="中" * 4500)
    assert code == 0 and json.loads(output.out)["prompt_omission_reason"] == "event_size_limit"
    events = read_events(tmp_path / DEFAULT_BAC_FILE)
    assert events[-1]["payload"]["input_provenance"]["prompt_omission_reason"] == "event_size_limit"
    assert "prompt_text" not in events[-1]["payload"]
    report = verify_events(events)
    assert not report.errors and report.input_capture["capture_gap_count"] == 0
    assert report.input_capture["omitted_size"] == 1

    forged = copy.deepcopy(events[-1])
    forged["payload"]["prompt_text"] = "fake raw text"
    report = verify_events([events[0], attach_event_hash(forged)])
    assert any("requires input_provenance.recorded_full_text=true" in e for e in report.errors)

    misattributed = copy.deepcopy(events[-1])
    del misattributed["payload"]["intent_summary"]
    misattributed["source_type"] = "ai"
    misattributed["event_type"] = "ai_generation"
    report = verify_events([events[0], attach_event_hash(misattributed)])
    assert any("input_provenance requires a human input event" in e for e in report.errors)


def test_prompt_log_preserves_source_lines_and_skips_legacy_import(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    path = tmp_path / DEFAULT_BAC_FILE
    genesis, = read_events(path)
    legacy = build_human_input_event(
        root=tmp_path, prev_event_hash=genesis["event_hash"], text="第一行\n第二行",
        channel="prompt_log", source_path="Prompts.md", start_line=2, end_line=4,
    )
    payload = legacy["payload"]
    del payload["prompt_text"]
    provenance = payload["input_provenance"]
    del provenance["prompt_text_hash"]
    provenance["recorded_full_text"] = False
    legacy = attach_event_hash(legacy)
    append_event(path, legacy)

    raw = "  本轮输入  \r\n\r\n继续\r\n"
    (tmp_path / "Prompts.md").write_bytes(("# Prompts\r\n第一行\r\n\r\n第二行\r\n---\r\n" + raw).encode("utf-8"))
    args = ("input", "import-log", "--json")
    code, output = run(tmp_path, monkeypatch, capsys, *args)
    result = json.loads(output.out)
    assert code == 0 and (result["recorded"], result["skipped"]) == (1, 1)
    _, old_event, imported = read_events(path)
    assert old_event == legacy
    assert imported["payload"]["prompt_text"] == raw
    code, output = run(tmp_path, monkeypatch, capsys, "inspect", "--human", "--json")
    assert code == 0
    old, new = json.loads(output.out)
    assert old["input_capture"]["status"] == "legacy_without_text"
    assert old["input_capture"]["entrypoint"] == "input_record"
    assert new["input_capture"]["status"] == "full_text"
    assert not verify_events(read_events(path)).errors
    code, output = run(tmp_path, monkeypatch, capsys, *args)
    result = json.loads(output.out)
    assert code == 0 and (result["recorded"], result["skipped"]) == (0, 2)


def test_capture_status_doctor_and_required_hook_failure(tmp_path, monkeypatch, capsys):
    code, output = run(tmp_path, monkeypatch, capsys, "input", "codex-hook", stdin=hook_payload(tmp_path))
    assert code == 0
    response = json.loads(output.out)
    assert response["bac"]["captured"] is False
    assert response["bac"]["reason"] == "ledger_missing"

    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    code, output = run(tmp_path, monkeypatch, capsys, "input", "record", "--json", stdin="captured")
    assert code == 0
    receipt = json.loads(output.out)
    assert receipt["capture_status"] == "full_text"

    code, output = run(tmp_path, monkeypatch, capsys, "input", "doctor", "--json")
    assert code == 0
    doctor = json.loads(output.out)
    assert doctor["input_capture"]["full_text"] == 1
    assert doctor["hooks"]["codex"]["status"] == "missing"


def test_native_hook_context_and_linked_interpretation(tmp_path, monkeypatch, capsys):
    args = ("input", "hook", "--host", "codex", "--native-output", "--required")
    prompt = "  第一行\n\n  第二行。"
    submission = hook_payload(tmp_path, prompt=prompt)
    code, output = run(tmp_path, monkeypatch, capsys, *args, stdin=submission)
    assert code == 1 and "captured=false" in output.out and "ledger_missing" in output.out
    assert set(json.loads(output.out)) == {"hookSpecificOutput"}

    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    code, output = run(tmp_path, monkeypatch, capsys, *args, stdin=submission)
    assert code == 0 and "第一行" not in output.out
    response = json.loads(output.out)
    assert set(response) == {"hookSpecificOutput"}
    context = response["hookSpecificOutput"]["additionalContext"]
    assert "capture_status=full_text" in context
    path = tmp_path / DEFAULT_BAC_FILE
    _, event = read_events(path)
    assert event["event_hash"] in context and event["payload"]["prompt_text"] == prompt
    code, _ = run(tmp_path, monkeypatch, capsys, "record", "--event-type", "ai_generation", "--source-type", "ai",
                  "--input-event-hash", event["event_hash"], "--summary", "AI 补充理解")
    assert code == 0
    code, output = run(tmp_path, monkeypatch, capsys, "inspect", "--human", "--json")
    item, = json.loads(output.out)
    assert code == 0 and item["input_capture"]["entrypoint"] == "native_hook"
    assert item["event_hash"] == event["event_hash"]
    assert item["intent_supplements"][0]["source_type"] == "ai"
    assert not verify_events(read_events(path)).errors


def test_doctor_recognizes_project_hook_wrappers(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    for host, file in [("codex", ".codex/hooks.json"), ("claude-code", ".claude/settings.json")]:
        path = tmp_path / file
        path.parent.mkdir()
        command = f'python3 "$(git rev-parse --show-toplevel)/tools/record-bac-input.py" --host {host}'
        path.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{"command": command}]}]}}))
    code, output = run(tmp_path, monkeypatch, capsys, "input", "doctor", "--json")
    assert code == 0
    assert all(info["status"] == "configured" for info in json.loads(output.out)["hooks"].values())


def test_backfill_appends_linked_event_and_is_idempotent(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, capsys, "init", "--mode", "local")
    code, output = run(
        tmp_path,
        monkeypatch,
        capsys,
        "record",
        "--event-type",
        "human_instruction",
        "--source-type",
        "human",
        "--summary",
        "历史摘要",
        "--summary-only-reason",
        "历史导入",
        "--json",
    )
    old_hash = json.loads(output.out)["head_hash"]
    (tmp_path / "Prompts.md").write_text("# log\n---\n原始输入\n", encoding="utf-8")

    code, output = run(
        tmp_path,
        monkeypatch,
        capsys,
        "input",
        "backfill",
        "--source-file",
        "Prompts.md",
        "--event-hash",
        old_hash,
        "--start-line",
        "3",
        "--end-line",
        "3",
        "--json",
    )
    assert code == 0
    assert json.loads(output.out)["recorded"] == 1
    events = read_events(tmp_path / DEFAULT_BAC_FILE)
    backfill = events[-1]
    assert backfill["payload"]["backfill"]["previous_event_hash"] == old_hash
    assert backfill["payload"]["input_capture"]["entrypoint"] == "backfill"
    assert backfill["payload"]["prompt_text"] == "原始输入\n"
    assert not verify_events(events).errors

    code, output = run(
        tmp_path,
        monkeypatch,
        capsys,
        "input",
        "backfill",
        "--source-file",
        "Prompts.md",
        "--event-hash",
        old_hash,
        "--start-line",
        "3",
        "--end-line",
        "3",
        "--json",
    )
    assert code == 0 and json.loads(output.out)["skipped"] == 1
