"""Helper script to build dependency and health maps without LLM summaries."""

import os
import sys
import json
import asyncio
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv
load_dotenv()

from indexer.github_client import (
    get_file_tree,
    get_file_content,
    get_module_commits,
    get_latest_commit_sha,
)
from indexer.filter import filter_files
from indexer.grouper import group_files
from indexer.summarizer import (
    extract_module_dependencies,
    build_reverse_dependency_map,
    analyze_module_health,
)

INDEX_DIR = Path(__file__).resolve().parent / "index"
DEP_MAP_PATH = INDEX_DIR / "dependency_map.json"
FORWARD_DEP_MAP_PATH = INDEX_DIR / "forward_dep_map.json"
HEALTH_REPORT_PATH = INDEX_DIR / "health_report.json"
METADATA_PATH = INDEX_DIR / "metadata.json"


async def main():
    owner = os.getenv("GITHUB_OWNER", "")
    repo = os.getenv("GITHUB_REPO", "")
    branch = os.getenv("GITHUB_BRANCH", "main")
    token = os.getenv("GITHUB_TOKEN", "")

    if not owner or not repo:
        print("ERROR: GITHUB_OWNER and GITHUB_REPO must be set in .env")
        return

    print("Fetching latest commit SHA...")
    current_sha = await get_latest_commit_sha(owner, repo, branch, token)
    print(f"Latest commit SHA: {current_sha}")

    print("Fetching file tree...")
    file_tree = await get_file_tree(owner, repo, branch, token)
    filtered = filter_files(file_tree)
    modules = group_files(filtered)

    all_dep_maps = {}
    health_reports = {}

    print(f"Processing {len(modules)} modules...")
    for mod_name, file_paths in sorted(modules.items()):
        print(f"Module: {mod_name} ({len(file_paths)} files)...")

        # Fetch contents in batches
        files_content = {}
        # Limit concurrency slightly to avoid rate limit
        for i in range(0, len(file_paths), 10):
            batch = file_paths[i:i+10]
            tasks = [get_file_content(owner, repo, p, branch, token) for p in batch]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for path, res in zip(batch, results):
                if isinstance(res, Exception):
                    continue
                if res.startswith("[Binary file:") or res.startswith("[Empty file:"):
                    continue
                files_content[path] = res

        if not files_content:
            continue

        # Extract dependencies
        all_dep_maps[mod_name] = extract_module_dependencies(mod_name, files_content)

        # Fetch commits and analyze health
        try:
            commits_data = await get_module_commits(owner, repo, file_paths, branch, token)
            health_data = analyze_module_health(files_content, commits_data)
            health_reports[mod_name] = health_data
        except Exception as e:
            print(f"  Health analysis failed: {e}")

    # Write to files
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    FORWARD_DEP_MAP_PATH.write_text(json.dumps(all_dep_maps, indent=2), encoding="utf-8")
    
    reverse_dep_map = build_reverse_dependency_map(all_dep_maps)
    DEP_MAP_PATH.write_text(json.dumps(reverse_dep_map, indent=2), encoding="utf-8")
    HEALTH_REPORT_PATH.write_text(json.dumps(health_reports, indent=2), encoding="utf-8")
    METADATA_PATH.write_text(json.dumps({"last_commit_sha": current_sha}, indent=2), encoding="utf-8")

    print("=== Done ===")
    print(f"Wrote dependency_map.json ({len(reverse_dep_map)} entries)")
    print(f"Wrote health_report.json ({len(health_reports)} entries)")


if __name__ == "__main__":
    asyncio.run(main())
