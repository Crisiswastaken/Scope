"""PRD Generator — generates structured PRD from conversation transcript."""

import os
import traceback
from pathlib import Path
from datetime import datetime, timezone

from agent.llm_client import get_client_for_model, resolve_model_name
from agent.tools import get_module_detail


INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
MASTER_PATH = INDEX_DIR / "master.md"

PRD_SYSTEM_PROMPT = """You are a senior technical writer generating a structured PRD from a client conversation with a Technical PM Agent.

Rules:
- Only include features confirmed as feasible during the conversation
- Rejected/descoped requests go in "Out of Scope" with specific architectural reasons
- Technical approach must reference actual file names and patterns from the codebase
- Be specific enough that a developer can implement from this without asking questions
- Use the codebase context provided to ground all technical details

Output exactly this structure:

# PRD — [Feature Name]
Date: {today}
Project: {project_name}

## Overview
[2-3 sentences: what's being built and why]

## User Story
As a [user type], I want [action] so that [outcome].

## Acceptance Criteria
- [ ] ...

## Technical Approach
[Specific files to create/modify, patterns to follow, modules involved]

## Files Likely Affected
[Actual file paths from codebase index]

## Risks & Notes
[Anything flagged risky during conversation]

## Out of Scope
[Rejected requests + specific architectural reason why]

## Effort Estimate
S / M / L"""


async def detect_prd_conflicts(
    new_transcript: list[dict],
    existing_prds: list[dict],
) -> str:
    """Compare a new request transcript against existing PRDs using GPT-4o-mini.

    Returns a markdown summary of conflicts/overlaps, or empty string if none.
    """
    if not existing_prds:
        return ""

    # Format the existing PRDs: title and a brief overview/description
    prds_summary = []
    for i, prd in enumerate(existing_prds[:10]):
        title = prd.get("feature_name", f"Unnamed Session {prd.get('id')}")
        content = prd.get("prd_markdown", "")
        # Extract overview section from prd markdown or use a snippet
        overview = ""
        lines = content.split("\n")
        capture = False
        for line in lines:
            if line.startswith("## Overview"):
                capture = True
                continue
            if capture and line.startswith("## "):
                break
            if capture:
                overview += line + "\n"
        overview = overview.strip() or content[:400]
        prds_summary.append(f"PRD #{i+1} Title: {title}\nPRD Overview: {overview}\n")
        
    prds_text = "\n---\n".join(prds_summary)
    
    # Format the new transcript
    transcript_lines = []
    for msg in new_transcript:
        role = msg.get("role", "unknown")
        content = msg.get("content", "")
        transcript_lines.append(f"[{role.upper()}]: {content}")
    transcript_text = "\n".join(transcript_lines)
    
    # Run the model
    client = get_client_for_model("gpt-4o-mini")
    deployment = resolve_model_name("gpt-4o-mini")
    
    system_prompt = (
        "You are a technical product manager. Your job is to check a new product feature request "
        "against existing PRDs to detect overlaps, technical conflicts, or redundant work.\n\n"
        "If you find any conflicts, overlaps, or redundancies, list them clearly with:\n"
        "- The title of the conflicting PRD\n"
        "- What specific technical or functional overlap exists\n"
        "- Suggestions for resolution\n\n"
        "If there are no conflicts or overlaps, reply exactly with: 'NO CONFLICTS'"
    )
    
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
        res = response.choices[0].message.content or ""
        res = res.strip()
        if "NO CONFLICTS" in res:
            return ""
        return res
    except Exception as e:
        print(f"[Conflict Detection] Error: {e}")
        return ""


async def generate_prd(
    transcript: list[dict],
    fetched_modules: list[str],
    project_name: str = "Unknown",
    db = None,
    api_key: str | None = None,
) -> tuple[str, str]:
    """Generate a PRD from the conversation transcript.

    Args:
        transcript: List of {role, content} dicts from the conversation.
        fetched_modules: List of module names that were fetched during the session.
        project_name: Name of the project.
        db: Optional database module to fetch existing PRDs for conflict detection.
        api_key: OpenAI API key.

    Returns:
        Tuple of (PRD markdown string, conflicts markdown string).
    """
    client = get_client_for_model("gpt-4.1")
    model = resolve_model_name("gpt-4.1")

    # Run conflict detection if db is provided
    conflicts_md = ""
    if db is not None:
        try:
            existing_sessions = await db.list_sessions_with_prd()
            existing_prds = [s for s in existing_sessions if s.get("prd_markdown")]
            conflicts_md = await detect_prd_conflicts(transcript, existing_prds)
        except Exception as e:
            print(f"[PRD Generator] Conflict detection failed: {e}")

    # Load master index
    if MASTER_PATH.exists():
        master_index = MASTER_PATH.read_text(encoding="utf-8")
    else:
        master_index = "Master index not available."

    # Load fetched module details
    module_details_parts = []
    for mod_name in fetched_modules:
        detail = get_module_detail(mod_name)
        module_details_parts.append(f"## {mod_name}\n{detail}")
    module_details = "\n\n".join(module_details_parts) if module_details_parts else "No module details fetched."

    # Format transcript — handle both dict and object access
    transcript_lines = []
    for msg in transcript:
        if isinstance(msg, dict):
            role = msg.get("role", "unknown")
            content = msg.get("content", "")
        else:
            role = getattr(msg, "role", "unknown")
            content = getattr(msg, "content", "")
        transcript_lines.append(f"[{role.upper()}]: {content}")
    transcript_text = "\n".join(transcript_lines)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Build the system prompt with injected context
    system = PRD_SYSTEM_PROMPT.replace("{today}", today).replace("{project_name}", project_name)

    # Build user message with ALL the context injected
    user_message = f"""Generate the PRD based on the following conversation and codebase context.

TRANSCRIPT:
{transcript_text}

MASTER INDEX:
{master_index}

FETCHED MODULE DETAILS:
{module_details}"""

    if conflicts_md:
        user_message += f"\n\nPRD CONFLICTS & OVERLAPS DETECTED:\n{conflicts_md}\n\nPlease incorporate these detected conflicts and overlaps into the acceptance criteria or a dedicated section of the PRD."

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
        if not result.strip():
            return f"# PRD — Generation Failed\nDate: {today}\nProject: {project_name}\n\n## Overview\nPRD generation returned empty response. Please try again.\n\n## Effort Estimate\nM", conflicts_md
        return result, conflicts_md

    except Exception as e:
        print(f"[PRD Generator] Error: {e}")
        traceback.print_exc()
        return f"# PRD — Generation Failed\nDate: {today}\nProject: {project_name}\n\n## Overview\nPRD generation failed: {str(e)}\n\n## Effort Estimate\nM", conflicts_md