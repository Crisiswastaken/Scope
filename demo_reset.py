"""Reset Scope generated state and rebuild a clean demo index."""

import asyncio
import os
import shutil
import sys
import time
from pathlib import Path

import aiohttp
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CHECK = "\u2713"
CROSS = "\u2717"
ARROW = "\u2192"
BAR = "\u2501" * 45

ROOT = Path(__file__).resolve().parent
INDEX_DIR = ROOT / "index"
MODULES_DIR = INDEX_DIR / "modules"
DB_PATH = ROOT / "data" / "Scope.db"
LEGACY_DB_PATH = ROOT / "scope.db"


def ok(message: str) -> None:
    print(f"[{CHECK}] {message}")


def step(message: str) -> None:
    print(f"[{ARROW}] {message}")


def fail(message: str) -> None:
    print(f"[{CROSS}] {message}")


def clear_generated_state() -> None:
    if INDEX_DIR.exists():
        shutil.rmtree(INDEX_DIR)
    for db_path in (DB_PATH, LEGACY_DB_PATH):
        if db_path.exists():
            db_path.unlink()
    for pycache in ROOT.rglob("__pycache__"):
        if pycache.is_dir():
            shutil.rmtree(pycache, ignore_errors=True)
    for pyc in ROOT.rglob("*.pyc"):
        if pyc.is_file():
            try:
                pyc.unlink()
            except OSError:
                pass
    ok("Cleared all index files, database, and cache")


def validate_env() -> None:
    required = [
        "OPENAI_API_KEY",
        "SARVAM_API_KEY",
        "GITHUB_TOKEN",
        "GITHUB_OWNER",
        "GITHUB_REPO",
    ]
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")
    ok("Environment variables validated")


async def validate_github() -> None:
    owner = os.environ["GITHUB_OWNER"]
    repo = os.environ["GITHUB_REPO"]
    token = os.environ["GITHUB_TOKEN"]
    url = f"https://api.github.com/repos/{owner}/{repo}"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            if resp.status in (401, 403):
                raise RuntimeError("GitHub authentication failed. Check GITHUB_TOKEN.")
            if resp.status == 404:
                raise RuntimeError(f"GitHub repo not found: {owner}/{repo}")
            if resp.status >= 400:
                body = await resp.text()
                raise RuntimeError(f"GitHub check failed ({resp.status}): {body[:200]}")
            data = await resp.json()
    ok(f"GitHub connection verified \u2014 {data.get('full_name', repo)} ({data.get('stargazers_count', 0)} stars)")


async def validate_sarvam() -> None:
    from sarvam.tts import synthesize

    audio = await synthesize("test")
    if not audio:
        raise RuntimeError("Sarvam TTS returned no audio bytes.")
    ok("Sarvam API verified")


async def validate_openai() -> None:
    client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
    response = await client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL_MINI", "gpt-4o-mini"),
        messages=[{"role": "user", "content": "say ok"}],
        max_tokens=5,
    )
    text = response.choices[0].message.content or ""
    if "ok" not in text.lower():
        raise RuntimeError(f"OpenAI check returned an unexpected response: {text!r}")
    ok("OpenAI API verified")


def create_directories() -> None:
    MODULES_DIR.mkdir(parents=True, exist_ok=True)
    ok("Directory structure ready")


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


async def run_indexer() -> None:
    from indexer.indexer import MASTER_PATH, run_full_index

    modules_seen: dict[str, int] = {}

    def progress(event: str, **payload) -> None:
        if event == "fetch_tree_start":
            step("Fetching file tree from GitHub...")
        elif event == "filtered":
            modules = payload.get("modules", {})
            modules_seen.update({name: len(files) for name, files in modules.items()})
            step(
                f"Filtered to {payload.get('total_files', 0)} relevant files "
                f"across {payload.get('total_modules', 0)} modules"
            )
        elif event == "module_start":
            step(f"Indexing module: {payload.get('module')} ({payload.get('file_count', 0)} files)...")
        elif event == "master_start":
            step("Generating master index...")
        elif event == "dependency_map_start":
            step("Building dependency map...")
            step("Analyzing codebase health...")

    success = await run_full_index(progress_callback=progress)
    if not success:
        raise RuntimeError("Full indexer returned failure.")

    total_files = sum(modules_seen.values())
    ok(f"Index complete \u2014 {len(modules_seen)} modules, {total_files} files")
    master_text = MASTER_PATH.read_text(encoding="utf-8") if MASTER_PATH.exists() else ""
    ok(f"Master index: {estimate_tokens(master_text)} tokens")


async def init_database() -> None:
    from db.database import init_db

    await init_db()
    ok("Database initialized")


def readiness_check() -> bool:
    checks = [
        ("index/master.md", INDEX_DIR / "master.md"),
        ("index/metadata.json", INDEX_DIR / "metadata.json"),
        ("index/dependency_map.json", INDEX_DIR / "dependency_map.json"),
        ("index/health_report.json", INDEX_DIR / "health_report.json"),
    ]
    all_ok = True
    for label, path in checks:
        exists = path.exists()
        print(f"[{CHECK if exists else CROSS}] {label}")
        all_ok = all_ok and exists

    module_files = list(MODULES_DIR.glob("*.md")) if MODULES_DIR.exists() else []
    print(f"[{CHECK if module_files else CROSS}] index/modules/ contains at least one module")
    all_ok = all_ok and bool(module_files)
    return all_ok


async def main() -> int:
    started = time.perf_counter()
    try:
        clear_generated_state()
        validate_env()
        await validate_github()
        await validate_sarvam()
        await validate_openai()
        create_directories()
        await run_indexer()
        await init_database()

        if readiness_check():
            print(BAR)
            print("  Scope IS READY FOR DEMO")
            print("  Run: uvicorn main:app --reload --port 8000")
            print("  Open: http://localhost:8000")
            print(BAR)
            return 0

        fail("Readiness check failed. Re-run python demo_reset.py after fixing the missing files above.")
        return 1
    except Exception as exc:
        fail(str(exc))
        return 1
    finally:
        print(f"Completed in {time.perf_counter() - started:.1f}s")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
