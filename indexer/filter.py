"""File inclusion/exclusion filter for codebase indexing."""

import re
from typing import List

# Directories to always skip
SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", "__pycache__",
    "static", "tests", "test", "licenses", ".github",
}

# Extensions / patterns to skip (binary, media, fonts, archives)
SKIP_EXTENSIONS = {
    ".lock", ".sh", ".ps1", ".bat",
    ".png", ".jpg", ".jpeg", ".svg", ".ico", ".gif", ".webp", ".bmp",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".mp3", ".mp4", ".wav", ".ogg", ".webm", ".avi", ".mov", ".mkv",
    ".zip", ".tar", ".gz", ".7z", ".rar",
    ".pyc", ".pyo", ".so", ".dll", ".exe", ".bin",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".db", ".sqlite", ".sqlite3",
    ".ipynb",  # notebooks are large JSON, skip for indexing
}

# Files that are always included (even if they'd otherwise be skipped)
ALWAYS_INCLUDE_PATTERNS = [
    r"^README",
    r"^ROADMAP",
    r"^CONTRIBUTING",
    r"^SECURITY",
    r"^THREAT_MODEL",
    r"\.toml$",
    r"\.cfg$",
    r"^setup\.py$",
    r"^requirements.*\.txt$",
    r"^pyproject\.toml$",
    r"^\.env\.example$",
    r"^app\.py$",
    r"^main\.py$",
    r"^server\.py$",
    r"^docker-compose.*\.yml$",
    r"^Dockerfile",
    r"\.sql$",
    r"^models\.py$",
    r"^schema\.py$",
]

# Directories whose contents are always included
INCLUDE_DIRS = {
    "core", "routes", "services", "src", "agent", "lib", "api",
    "docs", "mcp_servers", "mcp",
}

# Max file size in bytes (100KB)
MAX_FILE_SIZE = 100 * 1024


def _matches_any_pattern(path: str, patterns: List[str]) -> bool:
    """Check if a file path matches any of the given regex patterns."""
    filename = path.split("/")[-1]
    for pattern in patterns:
        if re.search(pattern, filename, re.IGNORECASE):
            return True
        if re.search(pattern, path, re.IGNORECASE):
            return True
    return False


def _in_skip_dir(path: str) -> bool:
    """Check if path is inside a skipped directory."""
    parts = path.split("/")
    for part in parts:
        if part in SKIP_DIRS:
            return True
    return False


def _in_include_dir(path: str) -> bool:
    """Check if path is inside an always-included directory."""
    parts = path.split("/")
    if len(parts) < 2:
        return False
    top_dir = parts[0]
    return top_dir in INCLUDE_DIRS


def _has_skip_extension(path: str) -> bool:
    """Check if file has a skipped extension."""
    for ext in SKIP_EXTENSIONS:
        if path.endswith(ext):
            return True
    return False


def _is_test_file(path: str) -> bool:
    """Skip common test file naming conventions even outside tests/ dirs."""
    filename = path.split("/")[-1].lower()
    return (
        filename.startswith("test_")
        or filename.endswith("_test.py")
        or filename.endswith(".test.js")
        or filename.endswith(".spec.js")
        or filename.endswith(".test.ts")
        or filename.endswith(".spec.ts")
    )


def filter_files(file_tree: list[dict], max_size: int = MAX_FILE_SIZE) -> list[dict]:
    """Filter a file tree to only relevant files for indexing.

    Args:
        file_tree: List of {path, sha, type} dicts from GitHub API.
        max_size: Maximum file size in bytes to include.

    Returns:
        Filtered list of file dicts.
    """
    filtered = []

    for file_info in file_tree:
        path = file_info["path"]

        # Skip directories (shouldn't happen with type=blob filter, but be safe)
        if file_info.get("type") != "blob":
            continue

        if file_info.get("size", 0) and file_info["size"] > max_size:
            continue

        # Always skip these directories
        if _in_skip_dir(path):
            continue

        if _is_test_file(path):
            continue

        # Always include certain patterns
        if _matches_any_pattern(path, ALWAYS_INCLUDE_PATTERNS):
            filtered.append(file_info)
            continue

        # Include files in known source directories
        if _in_include_dir(path):
            # For docs/ directory, only include .md files (skip .html, .gif, .webm, .jpg etc.)
            if path.startswith("docs/") and not path.endswith(".md"):
                continue
            filtered.append(file_info)
            continue

        # Include .md files in docs/ or root
        if path.endswith(".md") and (
            path.startswith("docs/") or "/" not in path
        ):
            filtered.append(file_info)
            continue

        # Skip known binary/irrelevant extensions
        if _has_skip_extension(path):
            continue

    return filtered
