"""PRD generator for turning Scope conversations into implementation-ready docs."""

import json
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path

from agent.llm_client import get_client_for_model, resolve_model_name
from agent.tools import get_module_detail


INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
MASTER_PATH = INDEX_DIR / "master.md"

PRD_SYSTEM_PROMPT = """You are a senior technical writer generating a structured PRD from a client conversation with a Technical PM Agent.

Rules:
- Only include features confirmed as feasible during the conversation.
- Rejected or descoped requests go in "Out of Scope" with specific architectural reasons.
- Technical approach must reference actual file names and patterns from the codebase.
- Be specific enough that a developer can implement from this without asking questions.
- Use the codebase context provided to ground all technical details.
- Include a "Conflicts With" section only when conflicts are provided.

Output exactly this structure:

# PRD - [Feature Name]
Date: {today}
Project: {project_name}

## Overview
[2-3 sentences: what is being built and why]

## User Story
As a [user type], I want [action] so that [outcome].

## Acceptance Criteria
- [ ] ...

## Technical Approach
[Specific files to create or modify, patterns to follow, modules involved]

## Files Likely Affected
[Actual file paths from codebase index]

## Risks & Notes
[Anything flagged risky during conversation]

## Conflicts With
[Only include when conflicts exist]

## Out of Scope
[Rejected requests plus specific architectural reason why]

## Effort Estimate
S / M / L"""


async def detect_prd_conflicts(
    new_transcript: list[dict],
    existing_prds: list[dict],
) -> list[dict]:
    """Detect conflicts between the new request and the last existing PRDs."""
    if not existing_prds:
        return []

    prds_summary = []
    for i, prd in enumerate(existing_prds[:10]):
        title = prd.get("feature_name", f"Unnamed Session {prd.get('id')}")
        content = prd.get("prd_markdown", "")
        overview = ""
        capture = False
        for line in content.splitlines():
            if line.startswith("## Overview"):
                capture = True
                continue
            if capture and line.startswith("## "):
                break
            if capture:
                overview += line + "\n"
        overview = overview.strip() or content[:400]
        prds_summary.append(f"PRD #{i + 1} Title: {title}\nPRD Overview: {overview}\n")

    transcript_text = "\n".join(
        f"[{msg.get('role', 'unknown').upper()}]: {msg.get('content', '')}"
        for msg in new_transcript
    )

    client = get_client_for_model("gpt-4o-mini")
    deployment = resolve_model_name("gpt-4o-mini")
    system_prompt = (
        "You are a technical product manager comparing a new feature request against "
        "existing PRDs. Return JSON only. If there are conflicts, overlaps, or redundant "
        "work, return an array of objects with title, overlap, and resolution fields. "
        "If there are no conflicts, return []."
    )
    prds_text = "\n---\n".join(prds_summary)
    user_prompt = f"""EXISTING PRDs:
{prds_text}

NEW FEATURE TRANSCRIPT:
{transcript_text}"""

    try:
        response = await client.chat.completions.create(
            model=deployment,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=800,
        )
        parsed = json.loads((response.choices[0].message.content or "[]").strip())
        if not isinstance(parsed, list):
            return []
        return [
            {
                "title": str(item.get("title", "Existing PRD")),
                "overlap": str(item.get("overlap", "")),
                "resolution": str(item.get("resolution", "")),
            }
            for item in parsed
            if isinstance(item, dict)
        ]
    except Exception as e:
        print(f"[Conflict Detection] Error: {e}")
        return []


def _format_conflicts(conflicts: list[dict]) -> str:
    return "\n".join(
        f"- {item.get('title', 'Existing PRD')}: {item.get('overlap', '')} Resolution: {item.get('resolution', '')}"
        for item in conflicts
    )


async def generate_prd(
    transcript: list[dict],
    fetched_modules: list[str],
    project_name: str = "Unknown",
    db=None,
    api_key: str | None = None,
) -> tuple[str, list[dict]]:
    """Generate a PRD and return it with structured conflict metadata."""
    _ = api_key
    client = get_client_for_model("gpt-4.1")
    model = resolve_model_name("gpt-4.1")

    conflicts: list[dict] = []
    if db is not None:
        try:
            existing_sessions = await db.list_sessions_with_prd()
            existing_prds = [s for s in existing_sessions[:10] if s.get("prd_markdown")]
            conflicts = await detect_prd_conflicts(transcript, existing_prds)
        except Exception as e:
            print(f"[PRD Generator] Conflict detection failed: {e}")

    master_index = (
        MASTER_PATH.read_text(encoding="utf-8")
        if MASTER_PATH.exists()
        else "Master index not available."
    )

    module_details = "\n\n".join(
        f"## {module_name}\n{get_module_detail(module_name)}"
        for module_name in fetched_modules
    ) or "No module details fetched."

    transcript_text = "\n".join(
        f"[{msg.get('role', 'unknown').upper()}]: {msg.get('content', '')}"
        for msg in transcript
    )
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    system = PRD_SYSTEM_PROMPT.replace("{today}", today).replace("{project_name}", project_name)

    user_message = f"""Generate the PRD based on the following conversation and codebase context.

TRANSCRIPT:
{transcript_text}

MASTER INDEX:
{master_index}

FETCHED MODULE DETAILS:
{module_details}"""

    if conflicts:
        user_message += (
            "\n\nPRD CONFLICTS & OVERLAPS DETECTED:\n"
            f"{_format_conflicts(conflicts)}\n\n"
            "Add a dedicated '## Conflicts With' section before Out of Scope."
        )

    try:
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
            ],
            max_tokens=2000,
        )
        result = response.choices[0].message.content or ""
        if result.strip():
            return result, conflicts
        fallback = (
            f"# PRD - Generation Failed\nDate: {today}\nProject: {project_name}\n\n"
            "## Overview\nPRD generation returned an empty response. Please try again.\n\n"
            "## Effort Estimate\nM"
        )
        return fallback, conflicts
    except Exception as e:
        print(f"[PRD Generator] Error: {e}")
        traceback.print_exc()
        fallback = (
            f"# PRD - Generation Failed\nDate: {today}\nProject: {project_name}\n\n"
            f"## Overview\nPRD generation failed: {e}\n\n"
            "## Effort Estimate\nM"
        )
        return fallback, conflicts
