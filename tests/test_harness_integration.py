import asyncio
import io
import json
import sys
from pathlib import Path

import pytest

from bac.adapters.cli import main
from bac.core.verify import verify_bac_file
from bac.storage.bac_file import DEFAULT_BAC_FILE, read_events


def cli(root, capsys, *args):
    assert main(["--root", str(root), *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_cc_switch_harness_catalog_and_config(tmp_path, capsys):
    catalog = cli(tmp_path, capsys, "input", "harnesses", "--json")["harnesses"]
    by_id = {host["id"]: host for host in catalog}
    assert len(by_id) == len(catalog)
    assert {
        "claude-code", "claude-desktop", "codex", "gemini-cli", "grok-build", "opencode", "openclaw",
        "hermes", "pi", "minimax-code", "kimi-code", "deepseek-harness", "antigravity-cli", "oh-my-pi",
        "copilot-cli", "workbuddy", "codebuddy",
    } <= by_id.keys()
    assert {h["id"] for h in catalog if "native_hook" in h["modes"]} >= {"codex", "claude-code"}
    for host in catalog:
        config = cli(tmp_path, capsys, "input", "mcp-config", "--host", host["cc_switch_id"])
        services = config["mcpServers"]
        launcher = services["bac_" + host["id"].replace("-", "_")]
        assert Path(launcher["command"]).is_absolute()
        assert launcher["args"] == [
            "-m", "bac", "--root", str(tmp_path), "--bac-file", DEFAULT_BAC_FILE,
            "input", "mcp", "--host", host["id"],
        ]

    config = cli(tmp_path, capsys, "--bac-file", "private.bac", "input", "mcp-config",
                 "--host", "new-harness", "--store-prompt")
    assert config["mcpServers"]["bac_new_harness"]["args"][-6:] == [
        "--bac-file", "private.bac", "input", "mcp", "--host", "new-harness",
    ]


@pytest.mark.parametrize(("host", "canonical_id", "legacy_config"), [
    ("gemini", "gemini-cli", False),
    ("new-harness", "new-harness", True),
])
def test_exported_stdio_config_appends_and_replays(tmp_path, capsys, monkeypatch, host, canonical_id, legacy_config):
    mcp = pytest.importorskip("mcp")
    from mcp.client.stdio import stdio_client

    path = tmp_path / "private.bac"
    config = cli(tmp_path, capsys, "--bac-file", str(path), "input", "mcp-config", "--host", host)
    launcher, = config["mcpServers"].values()
    if legacy_config:
        launcher["args"].append("--store-prompt")
    params = mcp.StdioServerParameters(**launcher, env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")})
    prompt = "  输入原文\r\n"
    request = {"message": prompt, "session_id": "test-session", "message_index": 1, "summary": "当前需求的摘要"}

    async def verify_transport(errlog):
        async with stdio_client(params, errlog=errlog) as (reader, writer), mcp.ClientSession(reader, writer) as session:
            await session.initialize()
            tool, = (await session.list_tools()).tools
            assert tool.name == "bac_record_human_input"
            assert set(tool.inputSchema["required"]) == {"message", "session_id", "message_index"}
            assert {"host", "cwd", "store_prompt"}.isdisjoint(tool.inputSchema["properties"])
            missing_ledger = await session.call_tool(tool.name, request)
            assert missing_ledger.isError and not path.exists()
            cli(tmp_path, capsys, "--bac-file", str(path), "init", "--mode", "local", "--json")
            first = await session.call_tool(tool.name, request)
            assert not first.isError and first.structuredContent["status"] == "recorded"
            assert first.structuredContent["recorded_full_text"] is True
            assert "输入原文" not in first.model_dump_json()
            retry = await session.call_tool(tool.name, request)
            assert not retry.isError and retry.structuredContent["status"] == "skipped"
            assert first.structuredContent["input_event_hash"] == retry.structuredContent["input_event_hash"]
            next_message = await session.call_tool(tool.name, dict(request, message_index=2))
            assert not next_message.isError and next_message.structuredContent["status"] == "recorded"
            invalid = await session.call_tool(tool.name, dict(request, message_index=0))
            assert invalid.isError
            return first.structuredContent["input_event_hash"]

    with (tmp_path / "mcp.stderr").open("w", encoding="utf-8") as log:
        event_hash = asyncio.run(verify_transport(log))
    monkeypatch.setattr(sys, "stdin", io.StringIO(prompt))
    shell_retry = cli(tmp_path, capsys, "--bac-file", str(path), "input", "record", "--host", canonical_id,
                      "--session-id", "test-session", "--message-index", "1", "--json")
    assert shell_retry["status"] == "skipped" and shell_retry["input_event_hash"] == event_hash
    events = read_events(path)[1:]
    assert len(events) == 2 and not (tmp_path / DEFAULT_BAC_FILE).exists()
    for event in events:
        assert event["source_type"] == "human"
        assert event["payload"]["input_provenance"]["host"] == canonical_id
        assert event["payload"]["prompt_text"] == prompt
    assert not verify_bac_file(path).errors
