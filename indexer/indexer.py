"""Codebase Indexer Orchestrator.

Run: python -m indexer.indexer  (or python indexer/indexer.py)
"""

import argparse
import os
import sys
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv()

from indexer.github_client import get_file_tree, get_file_content
from indexer.filter import filter_files
from indexer.grouper import group_files
from indexer.summarizer import summarize_module, generate_master_index


INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
MODULES_DIR = INDEX_DIR / "modules"
MASTER_PATH = INDEX_DIR / "master.md"
META_PATH = INDEX_DIR / "meta.json"


def _load_existing_module_summary(module_name: str) -> str | None:
    """Return an existing successful module summary if present."""
    module_path = MODULES_DIR / f"{module_name}.md"
    if not module_path.exists():
        return None

    content = module_path.read_text(encoding="utf-8").strip()
    if not content or "Error during indexing:" in content:
        return None
    return content


def _write_meta(
    *,
    owner: str,
    repo: str,
    branch: str,
    project_name: str,
    total_files: int,
    modules: dict[str, list[str]],
    completed_modules: list[str],
    status: str,
    resumed: bool,
) -> None:
    """Persist index progress metadata."""
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    meta = {
        "last_indexed": datetime.now(timezone.utc).isoformat(),
        "owner": owner,
        "repo": repo,
        "branch": branch,
        "project_name": project_name,
        "total_files": total_files,
        "modules": sorted(modules.keys()),
        "completed_modules": sorted(completed_modules),
        "status": status,
        "resumed": resumed,
    }
    META_PATH.write_text(json.dumps(meta, indent=2), encoding="utf-8")


async def run_index(resume: bool = True) -> bool:
    """Run the full indexing pipeline. Returns True on success."""
    owner = os.getenv("GITHUB_OWNER", "")
    repo = os.getenv("GITHUB_REPO", "")
    branch = os.getenv("GITHUB_BRANCH", "main")
    project_name = os.getenv("PROJECT_NAME", repo or "Unknown")
    token = os.getenv("GITHUB_TOKEN", "")

    if not owner or not repo:
        print("ERROR: GITHUB_OWNER and GITHUB_REPO must be set in .env")
        return False

    print(f"=== Scope Indexer ===")
    print(f"Repo: {owner}/{repo}  Branch: {branch}")
    print(f"Mode: {'resume' if resume else 'fresh'}")
    print()

    # Phase 1: Fetch file tree
    print("[1/5] Fetching file tree...")
    try:
        file_tree = await get_file_tree(owner, repo, branch, token)
        print(f"  Found {len(file_tree)} files in repo")
    except Exception as e:
        print(f"  ERROR: {e}")
        return False

    # Phase 2: Filter
    print("[2/5] Filtering relevant files...")
    filtered = filter_files(file_tree)
    print(f"  Kept {len(filtered)} files for indexing")

    # Phase 3: Group into modules
    print("[3/5] Grouping into modules...")
    modules = group_files(filtered)
    print(f"  Created {len(modules)} modules: {', '.join(sorted(modules.keys()))}")

    # Phase 4: Fetch content and summarize each module
    print("[4/5] Fetching content and summarizing modules...")
    module_summaries = {}
    completed_modules: list[str] = []

    if resume:
        for mod_name in sorted(modules.keys()):
            existing = _load_existing_module_summary(mod_name)
            if existing is not None:
                module_summaries[mod_name] = existing
                completed_modules.append(mod_name)

        if completed_modules:
            print(f"  Resuming with {len(completed_modules)} existing module summaries")

    _write_meta(
        owner=owner,
        repo=repo,
        branch=branch,
        project_name=project_name,
        total_files=len(filtered),
        modules=modules,
        completed_modules=completed_modules,
        status="running",
        resumed=resume and bool(completed_modules),
    )

    for mod_name, file_paths in sorted(modules.items()):
        if mod_name in module_summaries:
            print(f"  Module: {mod_name} ({len(file_paths)} files)")
            print(f"    Reusing {MODULES_DIR / f'{mod_name}.md'}")
            continue

        print(f"  Module: {mod_name} ({len(file_paths)} files)")

        # Fetch content for each file in this module
        files_content = {}
        fetch_errors = 0
        for path in file_paths:
            try:
                content = await get_file_content(owner, repo, path, branch, token)
                # Skip binary placeholders and empty files for summarization purposes
                if content.startswith("[Binary file:") or content.startswith("[Empty file:"):
                    print(f"    SKIP (binary/empty): {path}")
                    continue
                files_content[path] = content
            except Exception as e:
                fetch_errors += 1
                if fetch_errors <= 3:
                    print(f"    WARN: Could not fetch {path}: {e}")
                files_content[path] = f"[Error fetching: {e}]"

        if fetch_errors > 3:
            print(f"    ... ({fetch_errors} total fetch errors, showing first 3)")

        if not files_content:
            print(f"    WARN: No fetchable text files in module '{mod_name}', skipping")
            stub = f"# {mod_name}\n\nNo readable source files found in this module.\n\nFiles: {', '.join(file_paths)}"
            module_summaries[mod_name] = stub
            MODULES_DIR.mkdir(parents=True, exist_ok=True)
            (MODULES_DIR / f"{mod_name}.md").write_text(stub, encoding="utf-8")
            completed_modules.append(mod_name)
            _write_meta(
                owner=owner,
                repo=repo,
                branch=branch,
                project_name=project_name,
                total_files=len(filtered),
                modules=modules,
                completed_modules=completed_modules,
                status="running",
                resumed=resume and bool(completed_modules),
            )
            continue

        # Summarize
        try:
            summary = await summarize_module(mod_name, files_content)
            module_summaries[mod_name] = summary

            # Write module file
            MODULES_DIR.mkdir(parents=True, exist_ok=True)
            module_path = MODULES_DIR / f"{mod_name}.md"
            module_path.write_text(summary, encoding="utf-8")
            print(f"    Wrote {module_path} ({len(summary)} chars)")
            completed_modules.append(mod_name)
        except Exception as e:
            print(f"    ERROR summarizing {mod_name}: {e}")
            # Write a stub so the agent can at least know the module exists
            stub = f"# {mod_name}\n\nError during indexing: {e}\n\nFiles: {', '.join(file_paths)}"
            module_summaries[mod_name] = stub
            MODULES_DIR.mkdir(parents=True, exist_ok=True)
            (MODULES_DIR / f"{mod_name}.md").write_text(stub, encoding="utf-8")

        _write_meta(
            owner=owner,
            repo=repo,
            branch=branch,
            project_name=project_name,
            total_files=len(filtered),
            modules=modules,
            completed_modules=completed_modules,
            status="running",
            resumed=resume and bool(completed_modules),
        )

    # Phase 5: Generate master index
    print("[5/5] Generating master index...")
    try:
        master = await generate_master_index(module_summaries, project_name)
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        MASTER_PATH.write_text(master, encoding="utf-8")
        print(f"  Wrote {MASTER_PATH} ({len(master)} chars)")
    except Exception as e:
        print(f"  ERROR generating master index: {e}")
        _write_meta(
            owner=owner,
            repo=repo,
            branch=branch,
            project_name=project_name,
            total_files=len(filtered),
            modules=modules,
            completed_modules=completed_modules,
            status="failed_master",
            resumed=resume and bool(completed_modules),
        )
        return False

    # Write index metadata
    _write_meta(
        owner=owner,
        repo=repo,
        branch=branch,
        project_name=project_name,
        total_files=len(filtered),
        modules=modules,
        completed_modules=list(module_summaries.keys()),
        status="complete",
        resumed=resume and bool(completed_modules),
    )

    print()
    print("=== Indexing complete ===")
    print(f"Master index: {MASTER_PATH}")
    print(f"Modules: {len(module_summaries)}")
    return True


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Index a remote repository into Scope's local index.")
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore existing module summaries and rebuild the index from scratch.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    success = asyncio.run(run_index(resume=not args.fresh))
    sys.exit(0 if success else 1)
