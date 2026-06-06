"""Azure-backed summarizer for module deep dives and master index generation."""

import os
import sys
import asyncio
from pathlib import Path
from openai import RateLimitError

# Ensure project root is on path for shared imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent.llm_client import get_client_for_model, resolve_model_name


MODEL = "gpt-4o-mini"
MASTER_MODEL = "gpt-4.1"
MAX_TOKENS_PER_BATCH = 4000
SUMMARY_MAX_TOKENS = 1500
MASTER_MAX_TOKENS = 2500
MAX_RETRIES = 5
BASE_DELAY = 10  # seconds

MODULE_PROMPT = """You are a senior software architect analyzing part of a large codebase.
Analyze these files from the [{module_name}] module and produce a detailed technical summary.

Include:
1. PURPOSE — what this module does (2-3 sentences)
2. KEY FILES — most important files and what each does (1 line each)
3. DEPENDENCIES — what this module depends on (internal + external)
4. PATTERNS ENFORCED — coding patterns, conventions, required approaches
5. HARD CONSTRAINTS — what cannot be changed without major impact
6. INTEGRATION POINTS — how other modules interact with this one
7. WHAT'S EASY TO ADD — new functionality that fits the existing pattern
8. WHAT'S RISKY TO TOUCH — files/functions with high blast radius
9. COMMON FAILURE MODES — known gotchas, bugs, sharp edges

Be specific. Reference actual file names, function names, class names.
Output as structured markdown. Target 1500-2000 tokens."""

MASTER_PROMPT = """You are a senior software architect.
You have been given module-level summaries of an entire codebase.
Generate a master architectural index that gives a Technical PM Agent enough context to:
1. Understand the overall system architecture
2. Know which modules exist and what they own
3. Know the hard constraints that apply across the entire codebase
4. Know what's generally easy vs risky to change
5. Know which module to look up for deeper detail on any given topic

Keep this under 2500 tokens. This will be injected into every conversation.
Do NOT include module-level detail — that exists in separate module files.
Reference module names exactly as they appear in the module list so the agent can fetch them.

Output structure:
# Master Codebase Index — [Project Name]
Last indexed: [timestamp]

## System Overview
[3-4 sentences on what this codebase is and does]

## Stack
[Bullet list: language, framework, db, auth, deployment, key dependencies]

## Module Map
| Module | Owns | Key Files |
|--------|------|-----------|

## Cross-Cutting Constraints
[Hard rules that apply everywhere — auth requirements, data isolation, env var handling, etc.]

## Global Patterns
[How things are done here — naming conventions, where new features go, etc.]

## Risk Map
[Which modules are high-risk to touch and why — 1 line each]

## Available Module Deep Dives
[List of module names the agent can fetch for more detail]"""


def _estimate_tokens(text: str) -> int:
    """Rough token estimate: ~4 chars per token."""
    return len(text) // 4


def _batch_text_items(items: list[str], max_tokens: int) -> list[str]:
    """Group text items into batches that stay under a token target."""
    batches: list[str] = []
    current_batch: list[str] = []
    current_tokens = 0

    for item in items:
        item_tokens = _estimate_tokens(item)
        if current_batch and current_tokens + item_tokens > max_tokens:
            batches.append("\n\n---\n\n".join(current_batch))
            current_batch = []
            current_tokens = 0

        current_batch.append(item)
        current_tokens += item_tokens

    if current_batch:
        batches.append("\n\n---\n\n".join(current_batch))

    return batches


async def _call_with_retry(client, messages: list, max_tokens: int, model: str = MODEL) -> str:
    """Call OpenAI with exponential backoff on rate limits."""
    deployment = resolve_model_name(model)
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            response = await client.chat.completions.create(
                model=deployment,
                messages=messages,
                max_tokens=max_tokens,
            )
            return response.choices[0].message.content or ""
        except RateLimitError as e:
            last_error = e
            delay = BASE_DELAY * (2 ** attempt)
            print(f"    Rate limited (attempt {attempt + 1}/{MAX_RETRIES}), waiting {delay}s...")
            await asyncio.sleep(delay)
        except Exception as e:
            # Non-rate-limit errors: don't retry
            raise e
    raise last_error  # type: ignore


def _batch_files(files: dict[str, str], max_tokens: int = MAX_TOKENS_PER_BATCH) -> list[str]:
    """Batch file contents into chunks that fit within token limits.

    Returns a list of concatenated file content strings.
    """
    batches = []
    current_batch = []
    current_tokens = 0

    for path, content in files.items():
        file_text = f"\n### {path}\n```\n{content[:3000]}\n```\n"
        file_tokens = _estimate_tokens(file_text)

        if current_tokens + file_tokens > max_tokens and current_batch:
            batches.append("\n".join(current_batch))
            current_batch = []
            current_tokens = 0

        current_batch.append(file_text)
        current_tokens += file_tokens

    if current_batch:
        batches.append("\n".join(current_batch))

    return batches


async def summarize_module(
    module_name: str,
    files_content: dict[str, str],
    api_key: str | None = None,
) -> str:
    """Generate a detailed technical summary for a module.

    Args:
        module_name: Name of the module being summarized.
        files_content: Dict mapping file_path -> file_content_string.
        api_key: Ignored (uses shared client).

    Returns:
        Markdown summary string.
    """
    client = get_client_for_model(MODEL)

    batches = _batch_files(files_content)

    if len(batches) == 1:
        # Single batch — straightforward
        prompt = MODULE_PROMPT.format(module_name=module_name)
        return await _call_with_retry(
            client,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": batches[0]},
            ],
            max_tokens=SUMMARY_MAX_TOKENS,
        )

    # Multiple batches — summarize each, then combine
    batch_summaries = []
    for i, batch in enumerate(batches):
        prompt = MODULE_PROMPT.format(module_name=f"{module_name} (part {i+1}/{len(batches)})")
        result = await _call_with_retry(
            client,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": batch},
            ],
            max_tokens=SUMMARY_MAX_TOKENS,
        )
        batch_summaries.append(result)

    # Combine batch summaries
    combine_prompt = f"""You summarized the [{module_name}] module in {len(batches)} parts.
Combine these partial summaries into one cohesive module summary following the same structure.
Remove duplication. Keep it under 2000 tokens.

Partial summaries:
{chr(10).join(f'--- PART {i+1} ---{chr(10)}{s}' for i, s in enumerate(batch_summaries))}"""

    return await _call_with_retry(
        client,
        messages=[
            {"role": "system", "content": MODULE_PROMPT.format(module_name=module_name)},
            {"role": "user", "content": combine_prompt},
        ],
        max_tokens=SUMMARY_MAX_TOKENS,
    )


async def generate_master_index(
    module_summaries: dict[str, str],
    project_name: str = "Unknown",
    api_key: str | None = None,
) -> str:
    """Generate the master architectural index from all module summaries.

    Args:
        module_summaries: Dict mapping module_name -> markdown summary.
        project_name: Name of the project.
        api_key: OpenAI API key (defaults to env).

    Returns:
        Master index markdown string.
    """
    client = get_client_for_model(MASTER_MODEL)

    # Build input from all module summaries
    summary_items = [
        f"## Module: {name}\n{summary}"
        for name, summary in sorted(module_summaries.items())
    ]

    prompt = MASTER_PROMPT.replace("[Project Name]", project_name)

    summary_batches = _batch_text_items(summary_items, max_tokens=6000)

    if len(summary_batches) == 1:
        summaries_text = summary_batches[0]
        return await _call_with_retry(
            client,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": summaries_text},
            ],
            max_tokens=MASTER_MAX_TOKENS,
            model=MASTER_MODEL,
        )

    partial_indexes: list[str] = []
    for index, batch in enumerate(summary_batches, start=1):
        partial_prompt = (
            f"{prompt}\n\n"
            f"You are processing part {index} of {len(summary_batches)} of the module summaries. "
            "Produce concise architectural notes that preserve the exact module names, "
            "cross-cutting constraints, risk areas, and module ownership."
        )
        partial_indexes.append(
            await _call_with_retry(
                client,
                messages=[
                    {"role": "system", "content": partial_prompt},
                    {"role": "user", "content": batch},
                ],
                max_tokens=1400,
                model=MASTER_MODEL,
            )
        )

    combine_prompt = (
        f"{prompt}\n\n"
        "You are given partial architectural notes from earlier batches. "
        "Merge them into the final master index, remove duplication, and keep all module names exact."
    )
    combined_notes = "\n\n".join(
        f"### Partial {index}\n{note}"
        for index, note in enumerate(partial_indexes, start=1)
    )

    return await _call_with_retry(
        client,
        messages=[
            {"role": "system", "content": combine_prompt},
            {"role": "user", "content": combined_notes},
        ],
        max_tokens=MASTER_MAX_TOKENS,
        model=MASTER_MODEL,
    )
