"""Pre-written local tasks that the Cypher local agent is allowed to execute.

The LLM never executes code or shell commands directly; it can only choose
from the registered script_ids in TASK_REGISTRY.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
import os
import webbrowser


@dataclass(frozen=True)
class ParameterSpec:
    """Metadata for a single task parameter (single source of truth for runtime and DB seeding)."""

    name: str
    data_type: str
    description: str
    is_required: bool = True
    default_value: str | None = None


@dataclass(frozen=True)
class TaskSpec:
    """Metadata and callable handler for a registered local task."""

    script_id: str
    script_name: str
    category: str
    description: str
    parameter_specs: tuple[ParameterSpec, ...]
    requires_confirmation: bool
    handler: Callable[..., str]
    is_enabled: bool = True
    is_allowed: bool = True
    risk_level: str = "low"
    permission_notes: str | None = None

    @property
    def parameters(self) -> dict[str, str]:
        """Return parameter descriptions keyed by parameter name for planner/executor."""
        return {
            p.name: (
                f"{p.data_type} — {p.description}"
                if p.is_required
                else f"{p.data_type} (optional) — {p.description}"
            )
            for p in self.parameter_specs
        }

    @property
    def required(self) -> tuple[str, ...]:
        """Return names of required parameters."""
        return tuple(p.name for p in self.parameter_specs if p.is_required)


def get_desktop_dir() -> Path:
    """Return the user's Desktop directory (preferring OneDrive Desktop if present)."""
    home = Path.home()
    for candidate in (home / "OneDrive" / "Desktop", home / "Desktop"):
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("Could not locate Desktop directory.")


def resolve_desktop_path(relative_path: str) -> Path:
    """Resolve a relative path inside Desktop and block any traversal outside it."""
    desktop = get_desktop_dir().resolve()
    cleaned = relative_path.strip().strip("\"'")
    if not cleaned or Path(cleaned).is_absolute():
        raise ValueError(f"Path must be a relative path inside Desktop: '{relative_path}'")

    target = (desktop / cleaned).resolve()
    if not target.is_relative_to(desktop):
        raise ValueError(f"Access denied outside Desktop: '{relative_path}'")
    return target


def find_desktop_folder(folder_name: str) -> Path:
    """Locate an existing folder on Desktop (with case-insensitive & 1-level fallback)."""
    desktop = get_desktop_dir().resolve()
    cleaned = folder_name.strip().strip("\"'")
    if not cleaned:
        raise ValueError("folder_name cannot be empty.")

    # 1. Exact relative path inside Desktop (e.g. "Cypher_backend" or "Projects/questions")
    direct = resolve_desktop_path(cleaned)
    if direct.is_dir():
        return direct

    # 2. Case-insensitive match on Desktop or 1 level inside Desktop subfolders
    needle = cleaned.lower()
    matches: list[Path] = []
    for entry in desktop.iterdir():
        if not entry.is_dir():
            continue
        if entry.name.lower() == needle:
            matches.append(entry)
        for sub in entry.iterdir():
            if sub.is_dir() and sub.name.lower() == needle:
                matches.append(sub)

    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        options = ", ".join(str(m.relative_to(desktop)) for m in matches)
        raise ValueError(f"Multiple folders match '{folder_name}': {options}")

    raise FileNotFoundError(f"Folder '{folder_name}' not found on Desktop.")


def open_folder(folder_name: str) -> str:
    """Open an existing folder on Desktop in Windows File Explorer."""
    target = find_desktop_folder(folder_name)
    os.startfile(target)
    return f"Opened folder in Explorer: {target}"


def list_folders(parent_folder: str | None = "") -> str:
    """List folders on Desktop or inside a specific subfolder on Desktop."""
    cleaned = (parent_folder or "").strip()
    base = find_desktop_folder(cleaned) if cleaned else get_desktop_dir()
    folders = sorted(p.name for p in base.iterdir() if p.is_dir())
    if not folders:
        return f"No subfolders found in {base}"
    return f"Folders in {base.name}: {', '.join(folders)}"


def create_folder(folder_name: str) -> str:
    """Create a new folder inside Desktop."""
    target = resolve_desktop_path(folder_name)
    if target.exists():
        return f"Folder already exists: {target}"
    target.mkdir(parents=True, exist_ok=False)
    return f"Created folder: {target}"


def open_url(url: str) -> str:
    """Open an http/https URL in the default web browser."""
    cleaned = url.strip()
    if not cleaned.startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")
    webbrowser.open(cleaned)
    return f"Opened URL in browser: {cleaned}"


TASK_REGISTRY: dict[str, TaskSpec] = {
    "open_folder": TaskSpec(
        script_id="open_folder",
        script_name="Open Desktop Folder",
        category="File Management",
        description="Open an existing folder on the user's Desktop (or inside Projects) in File Explorer.",
        parameter_specs=(
            ParameterSpec(
                name="folder_name",
                data_type="string",
                description="Folder name or relative path from Desktop, e.g. 'Projects/questions' or 'DSA'.",
                is_required=True,
            ),
        ),
        requires_confirmation=False,
        risk_level="low",
        permission_notes="Read-only navigation inside Desktop.",
        handler=open_folder,
    ),
    "list_folders": TaskSpec(
        script_id="list_folders",
        script_name="List Desktop Folders",
        category="File Management",
        description="List subfolders on the user's Desktop or inside a Desktop subfolder.",
        parameter_specs=(
            ParameterSpec(
                name="parent_folder",
                data_type="string",
                description="Subfolder name like 'Projects', or empty for Desktop root.",
                is_required=False,
                default_value="",
            ),
        ),
        requires_confirmation=False,
        risk_level="low",
        permission_notes="Read-only directory listing.",
        handler=list_folders,
    ),
    "create_folder": TaskSpec(
        script_id="create_folder",
        script_name="Create Desktop Folder",
        category="File Management",
        description="Create a new folder on the user's Desktop.",
        parameter_specs=(
            ParameterSpec(
                name="folder_name",
                data_type="string",
                description="Relative folder path to create, e.g. 'College_work' or 'Projects/demo'.",
                is_required=True,
            ),
        ),
        requires_confirmation=True,
        risk_level="medium",
        permission_notes="Modifies filesystem inside Desktop.",
        handler=create_folder,
    ),
    "open_url": TaskSpec(
        script_id="open_url",
        script_name="Open Website URL",
        category="Browser",
        description="Open a website URL in the default browser.",
        parameter_specs=(
            ParameterSpec(
                name="url",
                data_type="string",
                description="Full URL starting with https:// or http://.",
                is_required=True,
            ),
        ),
        requires_confirmation=False,
        risk_level="low",
        permission_notes="Launches http/https URL in browser.",
        handler=open_url,
    ),
}
