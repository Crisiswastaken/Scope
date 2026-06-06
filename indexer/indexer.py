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

from pathlib import Path

from dotenv import load_dotenv

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv()

from indexer.github_client import (
    get_file_tree,
    get_file_content,
    get_module_commits,
    get_latest_commit_sha,
    get_changed_files_since,
)
from indexer.filter import filter_files
from indexer.grouper import group_files
from indexer.summarizer import (
    summarize_module,
    generate_master_index,
    extract_module_dependencies,
    build_reverse_dependency_map,
    analyze_module_health,
)


INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
MODULES_DIR = INDEX_DIR / "modules"
MASTER_PATH = INDEX_DIR / "master.md"
META_PATH = INDEX_DIR / "meta.json"
METADATA_PATH = INDEX_DIR / "metadata.json"
DEP_MAP_PATH = INDEX_DIR / "dependency_map.json"
FORWARD_DEP_MAP_PATH = INDEX_DIR / "forward_dep_map.json"
HEALTH_REPORT_PATH = INDEX_DIR / "health_report.json"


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


def _write_metadata(
    *,
    last_commit_sha: str,
    indexed_modules: list[str],
    total_files: int,
) -> None:
    """Persist the public metadata used for incremental index checks."""
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    metadata = {
        "last_commit_sha": last_commit_sha,
        "last_indexed_at": datetime.now(timezone.utc).isoformat(),
        "indexed_modules": sorted(indexed_modules),
        "total_files": total_files,
    }
    METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")


async def _emit_progress(callback, event: str, **payload) -> None:
    if callback is None:
        return
    result = callback(event, **payload)
    if asyncio.iscoroutine(result):
        await result


async def run_index(resume: bool = True, progress_callback=None) -> bool:
    """Run the full indexing pipeline. Returns True on success."""
    owner = os.getenv("GITHUB_OWNER", "")
    repo = os.getenv("GITHUB_REPO", "")
    branch = os.getenv("GITHUB_BRANCH", "main")
    project_name = os.getenv("PROJECT_NAME", repo or "Unknown")
    token = os.getenv("GITHUB_TOKEN", "")

    # Load existing health report if any
    health_reports = {}
    if HEALTH_REPORT_PATH.exists():
        try:
            health_reports = json.loads(HEALTH_REPORT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass

    # Fetch current commit SHA
    current_sha = ""
    try:
        current_sha = await get_latest_commit_sha(owner, repo, branch, token)
        print(f"  Current commit SHA: {current_sha}")
    except Exception as e:
        print(f"  WARN: Could not fetch latest commit SHA: {e}")

    if not owner or not repo:
        print("ERROR: GITHUB_OWNER and GITHUB_REPO must be set in .env")
        return False

    print(f"=== Scope Indexer ===")
    print(f"Repo: {owner}/{repo}  Branch: {branch}")
    print(f"Mode: {'resume' if resume else 'fresh'}")
    print()

    # Phase 1: Fetch file tree
    print("[1/5] Fetching file tree...")
    await _emit_progress(progress_callback, "fetch_tree_start")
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
    await _emit_progress(
        progress_callback,
        "filtered",
        total_files=len(filtered),
        total_modules=len(modules),
        modules=modules,
    )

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

    # Track file contents per module for dependency extraction
    all_module_contents: dict[str, dict[str, str]] = {}

    for mod_name, file_paths in sorted(modules.items()):
        if mod_name in module_summaries:
            print(f"  Module: {mod_name} ({len(file_paths)} files)")
            print(f"    Reusing {MODULES_DIR / f'{mod_name}.md'}")
            continue

        print(f"  Module: {mod_name} ({len(file_paths)} files)")
        await _emit_progress(progress_callback, "module_start", module=mod_name, file_count=len(file_paths))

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

        # Track contents for dependency extraction
        all_module_contents[mod_name] = files_content

        # Fetch git history and analyze health
        health_data = {}
        try:
            print(f"    Fetching git history for {mod_name}...")
            commits_data = await get_module_commits(owner, repo, file_paths, branch, token)
            health_data = analyze_module_health(files_content, commits_data)
            health_reports[mod_name] = health_data
        except Exception as e:
            print(f"    WARN: Git history / health analysis failed for {mod_name}: {e}")

        # Summarize
        try:
            summary = await summarize_module(mod_name, files_content, health=health_data)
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

    # Phase 5: Compute dependency map
    print("[5/6] Computing dependency map...")
    await _emit_progress(progress_callback, "dependency_map_start")
    try:
        # Load existing forward dep map
        all_dep_maps = {}
        if FORWARD_DEP_MAP_PATH.exists():
            try:
                all_dep_maps = json.loads(FORWARD_DEP_MAP_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass

        # Update with newly processed modules
        for mod_name, files_content in all_module_contents.items():
            all_dep_maps[mod_name] = extract_module_dependencies(mod_name, files_content)

        # Write forward map
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        FORWARD_DEP_MAP_PATH.write_text(json.dumps(all_dep_maps, indent=2), encoding="utf-8")

        # Build and write reverse map
        reverse_dep_map = build_reverse_dependency_map(all_dep_maps)
        DEP_MAP_PATH.write_text(json.dumps(reverse_dep_map, indent=2), encoding="utf-8")
        print(f"  Wrote {DEP_MAP_PATH} ({len(reverse_dep_map)} entries)")
    except Exception as e:
        print(f"  WARN: Dependency map generation failed: {e}")
        # Non-fatal — continue with master index

    # Phase 6: Generate master index
    print("[6/6] Generating master index...")
    await _emit_progress(progress_callback, "master_start")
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

    # Write health report to disk
    try:
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        HEALTH_REPORT_PATH.write_text(json.dumps(health_reports, indent=2), encoding="utf-8")
        print(f"  Wrote health report to {HEALTH_REPORT_PATH}")
    except Exception as e:
        print(f"  WARN: Failed to write health report: {e}")

    # Write metadata.json with the current commit SHA
    if current_sha:
        try:
            _write_metadata(
                last_commit_sha=current_sha,
                indexed_modules=list(module_summaries.keys()),
                total_files=len(filtered),
            )
            print(f"  Wrote metadata.json with SHA {current_sha}")
        except Exception as e:
            print(f"  WARN: Failed to write metadata.json: {e}")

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
    await _emit_progress(
        progress_callback,
        "complete",
        total_modules=len(module_summaries),
        total_files=len(filtered),
        master_path=str(MASTER_PATH),
    )
    return True


async def run_full_index(progress_callback=None) -> bool:
    """Run a clean full index rebuild."""
    return await run_index(resume=False, progress_callback=progress_callback)


async def run_incremental_index(since_sha: str) -> bool:
    """Run incremental indexing since a past commit SHA."""
    owner = os.getenv("GITHUB_OWNER", "")
    repo = os.getenv("GITHUB_REPO", "")
    branch = os.getenv("GITHUB_BRANCH", "main")
    project_name = os.getenv("PROJECT_NAME", repo or "Unknown")
    token = os.getenv("GITHUB_TOKEN", "")

    if not owner or not repo:
        print("ERROR: GITHUB_OWNER and GITHUB_REPO must be set in .env")
        return False

    print(f"=== Scope Incremental Indexer ===")
    print(f"Repo: {owner}/{repo}  Branch: {branch}")
    print(f"Since: {since_sha}")
    print()

    # 1. Fetch current SHA
    try:
        current_sha = await get_latest_commit_sha(owner, repo, branch, token)
        print(f"  Current SHA: {current_sha}")
    except Exception as e:
        print(f"  ERROR: Could not fetch current commit SHA: {e}")
        return False

    if since_sha == current_sha:
        print("No changes since last index.")
        return True

    # 2. Get changed files
    print("[1/5] Checking changed files...")
    try:
        changed_files_raw = await get_changed_files_since(owner, repo, since_sha, current_sha, token)
        # Wrap as dicts for filter_files
        changed_files_info = [{"path": p, "sha": "", "type": "blob"} for p in changed_files_raw]
        filtered_changes = filter_files(changed_files_info)
        print(f"  Found {len(filtered_changes)} relevant changed files")
    except Exception as e:
        print(f"  ERROR: Could not fetch changed files: {e}")
        return False

    if not filtered_changes:
        print("No source files changed. Re-writing metadata with new commit SHA.")
        try:
            existing_modules = []
            if MODULES_DIR.exists():
                existing_modules = [p.stem for p in MODULES_DIR.glob("*.md")]
            _write_metadata(
                last_commit_sha=current_sha,
                indexed_modules=existing_modules,
                total_files=0,
            )
        except Exception:
            pass
        return True

    # 3. Group changes into modules to identify what needs re-summarizing
    changed_modules = group_files(filtered_changes)
    print(f"  Modules to re-index: {', '.join(sorted(changed_modules.keys()))}")

    # 4. Fetch the complete file tree to know which files belong to the changed modules
    print("[2/5] Fetching complete file tree...")
    try:
        file_tree = await get_file_tree(owner, repo, branch, token)
        filtered_all = filter_files(file_tree)
        all_modules = group_files(filtered_all)
    except Exception as e:
        print(f"  ERROR: {e}")
        return False

    # 5. Load existing summaries, health reports, and dependency maps
    module_summaries = {}
    if MODULES_DIR.exists():
        for p in MODULES_DIR.glob("*.md"):
            module_summaries[p.stem] = p.read_text(encoding="utf-8")

    health_reports = {}
    if HEALTH_REPORT_PATH.exists():
        try:
            health_reports = json.loads(HEALTH_REPORT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass

    # Load existing forward dep map
    all_dep_maps = {}
    if FORWARD_DEP_MAP_PATH.exists():
        try:
            all_dep_maps = json.loads(FORWARD_DEP_MAP_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass

    # 6. Re-summarize each changed module
    print("[3/5] Re-indexing and re-summarizing changed modules...")
    
    # Track files to fetch content for dependency extraction
    all_module_contents = {}

    for mod_name in sorted(changed_modules.keys()):
        # Get the full file list for this module from the main tree
        file_paths = all_modules.get(mod_name, [])
        if not file_paths:
            continue

        print(f"  Re-indexing module: {mod_name} ({len(file_paths)} files)...")

        # Fetch contents for all files in this module
        files_content = {}
        for path in file_paths:
            try:
                content = await get_file_content(owner, repo, path, branch, token)
                if content.startswith("[Binary file:") or content.startswith("[Empty file:"):
                    continue
                files_content[path] = content
            except Exception as e:
                print(f"    WARN: Could not fetch {path}: {e}")
                files_content[path] = f"[Error fetching: {e}]"

        if not files_content:
            continue

        all_module_contents[mod_name] = files_content

        # Fetch git history and health
        health_data = {}
        try:
            print(f"    Fetching git history for {mod_name}...")
            commits_data = await get_module_commits(owner, repo, file_paths, branch, token)
            health_data = analyze_module_health(files_content, commits_data)
            health_reports[mod_name] = health_data
        except Exception as e:
            print(f"    WARN: Git health analysis failed for {mod_name}: {e}")

        # Summarize
        try:
            summary = await summarize_module(mod_name, files_content, health=health_data)
            module_summaries[mod_name] = summary

            # Write module file
            MODULES_DIR.mkdir(parents=True, exist_ok=True)
            module_path = MODULES_DIR / f"{mod_name}.md"
            module_path.write_text(summary, encoding="utf-8")
            print(f"    Wrote {module_path} ({len(summary)} chars)")
        except Exception as e:
            print(f"    ERROR summarizing {mod_name}: {e}")

    # 7. Update dependency maps
    print("[4/5] Updating dependency maps...")
    try:
        for mod_name, files_content in all_module_contents.items():
            all_dep_maps[mod_name] = extract_module_dependencies(mod_name, files_content)
        
        # Write forward map
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        FORWARD_DEP_MAP_PATH.write_text(json.dumps(all_dep_maps, indent=2), encoding="utf-8")

        # Build and write reverse map
        reverse_dep_map = build_reverse_dependency_map(all_dep_maps)
        DEP_MAP_PATH.write_text(json.dumps(reverse_dep_map, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"  WARN: Dependency map update failed: {e}")

    # Write health report to disk
    try:
        HEALTH_REPORT_PATH.write_text(json.dumps(health_reports, indent=2), encoding="utf-8")
    except Exception:
        pass

    # 8. Regenerate master index
    print("[5/5] Regenerating master index...")
    try:
        master = await generate_master_index(module_summaries, project_name)
        MASTER_PATH.write_text(master, encoding="utf-8")
        print(f"  Wrote master index: {MASTER_PATH}")
    except Exception as e:
        print(f"  ERROR generating master: {e}")
        return False

    # 9. Update metadata
    try:
        _write_metadata(
            last_commit_sha=current_sha,
            indexed_modules=list(module_summaries.keys()),
            total_files=len(filtered_all),
        )
    except Exception:
        pass

    # Write meta.json
    _write_meta(
        owner=owner,
        repo=repo,
        branch=branch,
        project_name=project_name,
        total_files=len(filtered_all),
        modules=all_modules,
        completed_modules=list(module_summaries.keys()),
        status="complete",
        resumed=True,
    )

    print("=== Incremental Indexing Complete ===")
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
