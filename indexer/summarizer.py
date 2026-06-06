"""Azure-backed summarizer for module deep dives and master index generation."""

import os
import sys
import asyncio
from pathlib import Path
from openai import RateLimitError

# Ensure project root is on path for shared imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent.llm_client import get_client_for_model, resolve_model_name


def extract_module_dependencies(module_name: str, files_content: dict[str, str]) -> dict:
    """Parse import statements from all files in a module.

    Returns a dependency map: {file_path: [imported_internal_paths]}
    Pure static analysis — no LLM call.
    """
    dep_map = {}
    for filepath, content in files_content.items():
        imports = []
        lines = content.split('\n')
        for line in lines:
            line = line.strip()
            # Match: from core.auth import X / import services.memory / from .utils import X
            if line.startswith('from ') or line.startswith('import '):
                parts = line.split()
                if len(parts) >= 2:
                    mod = parts[1].replace('.', '/')
                    # Only keep internal imports (not stdlib, not third-party)
                    # Heuristic: skip single-word imports (likely stdlib/third-party)
                    if '/' in mod or mod.startswith('.'):
                        imports.append(mod)
        dep_map[filepath] = imports
    return dep_map


def build_reverse_dependency_map(all_dep_maps: dict[str, dict]) -> dict:
    """Build a reverse dependency map from per-module forward dependency maps.

    Returns: {file_path: {depended_on_by: [...], blast_radius: str, blast_count: int}}
    """
    # Flatten all forward deps
    forward: dict[str, list[str]] = {}
    for module_name, dep_map in all_dep_maps.items():
        for filepath, imports in dep_map.items():
            forward[filepath] = imports

    # Build reverse map
    reverse: dict[str, list[str]] = {}
    all_files = set(forward.keys())

    for filepath, imports in forward.items():
        for imp in imports:
            # Find which actual files this import could refer to
            for known_file in all_files:
                if imp in known_file or known_file.endswith(f"{imp}.py"):
                    if known_file not in reverse:
                        reverse[known_file] = []
                    if filepath not in reverse[known_file]:
                        reverse[known_file].append(filepath)

    # Build final map with blast radius
    result = {}
    for filepath in all_files:
        dependents = reverse.get(filepath, [])
        count = len(dependents)
        if count >= 7:
            radius = "HIGH"
        elif count >= 3:
            radius = "MEDIUM"
        else:
            radius = "LOW"
        result[filepath] = {
            "depended_on_by": sorted(dependents),
            "blast_radius": radius,
            "blast_count": count,
        }

    return result


def analyze_module_health(
    files_content: dict[str, str],
    commits_data: dict[str, list[dict]],
) -> dict:
    """Analyze module health using file content (debt signals) and git history (churn)."""
    todo_count = 0
    fixme_count = 0
    deprecated_count = 0
    long_function_count = 0
    total_lines = 0

    # Analyze files content for code debt
    for filepath, content in files_content.items():
        lines = content.split('\n')
        total_lines += len(lines)
        current_function_lines = 0
        in_function = False
        function_indent = 0
        for line in lines:
            line_upper = line.upper()
            if "TODO" in line_upper:
                todo_count += 1
            if "FIXME" in line_upper:
                fixme_count += 1
            if "DEPRECATED" in line_upper or "OBSOLETE" in line_upper:
                deprecated_count += 1

            stripped = line.lstrip()
            indent = len(line) - len(stripped)
            if stripped.startswith(("def ", "async def ", "function ")):
                if in_function and current_function_lines > 80:
                    long_function_count += 1
                in_function = True
                function_indent = indent
                current_function_lines = 1
            elif in_function:
                if stripped and indent <= function_indent and not stripped.startswith(("#", "//")):
                    if current_function_lines > 80:
                        long_function_count += 1
                    in_function = False
                    current_function_lines = 0
                else:
                    current_function_lines += 1

        if in_function and current_function_lines > 80:
            long_function_count += 1

    # Analyze git commits for churn and stability
    total_commits = 0
    authors = set()
    file_churns = {}

    for filepath, commits in commits_data.items():
        file_churns[filepath] = len(commits)
        total_commits += len(commits)
        for commit in commits:
            # Handle list/dict structure of github commits payload
            if isinstance(commit, dict):
                author = commit.get("commit", {}).get("author", {}).get("name")
                if author:
                    authors.add(author)

    # Determine stability verdict
    max_file_churn = max(file_churns.values()) if file_churns else 0
    if total_commits >= 15 or max_file_churn >= 6:
        stability = "HIGH CHURN"
    elif total_commits >= 5 or max_file_churn >= 3:
        stability = "ACTIVE"
    else:
        stability = "STABLE"

    return {
        "todo_count": todo_count,
        "fixme_count": fixme_count,
        "deprecated_count": deprecated_count,
        "long_function_count": long_function_count,
        "total_commits": total_commits,
        "unique_authors": len(authors),
        "stability_verdict": stability,
        "file_churns": file_churns,
    }


MODEL = "gpt-4o-mini"
MASTER_MODEL = "gpt-4o-mini"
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
    health: dict | None = None,
    api_key: str | None = None,
) -> str:
    """Generate a detailed technical summary for a module.

    Args:
        module_name: Name of the module being summarized.
        files_content: Dict mapping file_path -> file_content_string.
        health: Optional health/churn data dict.
        api_key: Ignored (uses shared client).

    Returns:
        Markdown summary string.
    """
    client = get_client_for_model(MODEL)

    batches = _batch_files(files_content)

    health_text = ""
    if health:
        import json
        health_text = f"\n\n=== MODULE HEALTH DATA ===\n" \
                      f"Please incorporate these health & git metrics directly into your analysis (specifically tech debt and risk areas):\n" \
                      f"Stability Status: {health.get('stability_verdict')}\n" \
                      f"Total Commits (Churn): {health.get('total_commits')}\n" \
                      f"Unique Authors: {health.get('unique_authors')}\n" \
                      f"Code Debt: {health.get('todo_count')} TODOs, {health.get('fixme_count')} FIXMEs\n" \
                      f"File-level commit counts: {json.dumps(health.get('file_churns'))}\n"

    if len(batches) == 1:
        # Single batch — straightforward
        prompt = MODULE_PROMPT.format(module_name=module_name)
        return await _call_with_retry(
            client,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": batches[0] + health_text},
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
                {"role": "user", "content": batch + health_text},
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
            {"role": "user", "content": combine_prompt + health_text},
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
