"""GitHub REST API client for fetching file trees and raw content."""

import aiohttp
import base64
import os
import json
from typing import Optional


GITHUB_API = "https://api.github.com"

# Binary file extensions that should never be fetched as text
BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".bmp",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".mp3", ".mp4", ".wav", ".ogg", ".webm", ".avi", ".mov",
    ".zip", ".tar", ".gz", ".7z", ".rar",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".pyc", ".pyo", ".so", ".dll", ".exe", ".bin",
    ".db", ".sqlite", ".sqlite3",
}


def _is_binary_path(path: str) -> bool:
    """Check if a file path indicates binary content."""
    lower = path.lower()
    for ext in BINARY_EXTENSIONS:
        if lower.endswith(ext):
            return True
    return False


async def get_file_tree(
    owner: str,
    repo: str,
    branch: str = "main",
    token: Optional[str] = None,
) -> list[dict]:
    """Fetch the full recursive file tree from a GitHub repo.

    Returns a list of {path, sha, type} dicts.
    """
    token = token or os.getenv("GITHUB_TOKEN", "")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    url = f"{GITHUB_API}/repos/{owner}/{repo}/git/trees/{branch}?recursive=1"

    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers) as resp:
            if resp.status != 200:
                body = await resp.text()
                raise RuntimeError(
                    f"GitHub tree fetch failed ({resp.status}): {body[:500]}"
                )
            data = await resp.json()
            if data.get("truncated"):
                raise RuntimeError(
                    "GitHub tree truncated — repo too large for single tree fetch"
                )

    return [
        {"path": item["path"], "sha": item.get("sha", ""), "type": item["type"]}
        for item in data.get("tree", [])
        if item["type"] == "blob"
    ]


async def get_file_content(
    owner: str,
    repo: str,
    path: str,
    ref: str = "main",
    token: Optional[str] = None,
) -> str:
    """Fetch raw file content from a GitHub repo. Returns decoded string.

    Uses the contents API with base64 decoding for reliability across all file types.
    Handles binary files gracefully by returning a placeholder.
    """
    token = token or os.getenv("GITHUB_TOKEN", "")

    # Binary files: return placeholder immediately, don't waste API calls
    if _is_binary_path(path):
        return f"[Binary file: {path}]"

    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    url = f"{GITHUB_API}/repos/{owner}/{repo}/contents/{path}?ref={ref}"

    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers) as resp:
            if resp.status != 200:
                body = await resp.text()
                raise RuntimeError(
                    f"GitHub content fetch failed for {path} ({resp.status}): {body[:300]}"
                )

            raw_text = await resp.text()

            # Try parsing as JSON (standard contents API response)
            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError:
                # Might be raw content or empty response
                if not raw_text.strip():
                    return f"[Empty file: {path}]"
                # If it looks like text, return as-is
                return raw_text

            # Handle the contents API JSON response
            if isinstance(data, dict):
                content = data.get("content", "")
                encoding = data.get("encoding", "")

                if encoding == "base64" and content:
                    try:
                        decoded = base64.b64decode(content)
                        # Try UTF-8, fall back to latin-1 with replacement
                        try:
                            return decoded.decode("utf-8")
                        except UnicodeDecodeError:
                            # It's binary content — return placeholder
                            return f"[Binary file: {path} ({len(decoded)} bytes)]"
                    except Exception:
                        return f"[Decode error: {path}]"

                # No base64 encoding — might be raw text in the response
                if content:
                    return content

            # Fallback: return raw text
            return raw_text