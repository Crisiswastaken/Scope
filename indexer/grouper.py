"""Group filtered files into logical modules by top-level directory."""

from typing import List, Dict


def group_files(filtered_files: list[dict]) -> dict[str, list[str]]:
    """Group files into logical modules based on top-level directory.

    Files in the root directory go into a "root" module.
    Files in subdirectories are grouped by their top-level directory name.

    Args:
        filtered_files: List of {path, sha, type} dicts.

    Returns:
        Dict mapping module_name -> list of file paths.
    """
    modules: Dict[str, List[str]] = {}

    for file_info in filtered_files:
        path = file_info["path"]
        parts = path.split("/")

        if len(parts) == 1:
            # Root-level file
            module = "root"
        else:
            # Group by top-level directory
            module = parts[0]

        if module not in modules:
            modules[module] = []
        modules[module].append(path)

    return modules