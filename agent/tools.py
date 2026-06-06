"""PM Agent tool definitions and executors."""

import os
from pathlib import Path


INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
MODULES_DIR = INDEX_DIR / "modules"


def get_module_detail(module_name: str) -> str:
    """Fetch deep technical context for a specific codebase module.

    Args:
        module_name: The module name to fetch detail for.

    Returns:
        Markdown content of the module detail file, or an error message.
    """
    path = MODULES_DIR / f"{module_name}.md"
    if not path.exists():
        available = list_available_modules()
        return (
            f"No module detail found for '{module_name}'.\n"
            f"Available modules: {', '.join(available) if available else '(none)'}"
        )
    return path.read_text(encoding="utf-8")


def list_available_modules() -> list[str]:
    """List all available module names."""
    if not MODULES_DIR.exists():
        return []
    return sorted(
        p.stem for p in MODULES_DIR.glob("*.md")
    )


# OpenAI tool definition for the PM Agent
TOOL_DEFINITION = {
    "type": "function",
    "function": {
        "name": "get_module_detail",
        "description": (
            "Fetch deep technical context for a specific codebase module. "
            "Call this before making any judgment about a request that touches "
            "a specific module. Available modules are listed in the master index."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "module_name": {
                    "type": "string",
                    "description": "The module name to fetch detail for (e.g. 'auth', 'routes', 'services')",
                }
            },
            "required": ["module_name"],
        },
    },
}

TOOLS = [TOOL_DEFINITION]