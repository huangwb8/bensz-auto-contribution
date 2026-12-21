"""Explicit human input handoff over local stdio MCP."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from bac.service.human_input import append_human_input


class InputReceipt(BaseModel):
    """Ledger identifiers suitable for retries and linked intent summaries."""

    status: Literal["recorded", "skipped"]
    input_event_hash: str
    message_hash: str
    message_index: int
    recorded_full_text: bool
    capture_status: Literal[
        "full_text", "omitted_sensitive", "omitted_size", "legacy_without_text", "manual_summary"
    ] | None = None
    prompt_omission_reason: str | None = None


def run_input_server(root: Path, bac_path: Path, *, host: str) -> None:
    server = FastMCP(
        "bac_mcp",
        instructions="Record a human submission only when the caller has the original text and the user's authorization.",
    )

    @server.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False,
    ))
    def bac_record_human_input(
        message: Annotated[str, Field(strict=True, description="Exact human-submitted text, preserving whitespace")],
        session_id: Annotated[str, Field(strict=True, description="Stable session ID supplied by the caller")],
        message_index: Annotated[int, Field(strict=True, gt=0, description="Positive submission number within the session")],
        summary: Annotated[str | None, Field(description="Optional AI-authored summary, separate from the original text")] = None,
    ) -> InputReceipt:
        """Append one authorized human submission. Reuse its session, index and text on retry. Never substitute AI or tool-generated content for the original."""
        if not session_id.strip():
            raise ToolError("Provide a non-empty, stable session ID.")
        if not message.strip():
            raise ToolError("Provide the original non-empty human submission.")
        if summary is not None and (not summary.strip() or len(summary) > 4000):
            raise ToolError("Provide a summary of 1–4000 characters or omit it.")
        try:
            receipt, _ = append_human_input(
                root, bac_path, text=message, host=host,
                session_id=session_id, message_index=message_index, summary=summary, entrypoint="mcp",
            )
        except FileNotFoundError:
            raise ToolError("Initialize the configured project ledger with bac init and retry with the same submission.") from None
        except (OSError, ValueError):
            raise ToolError("BAC could not append to the configured ledger. Inspect it with bac verify and retry with the same submission.") from None
        return InputReceipt.model_validate(receipt)

    server.run(transport="stdio")
