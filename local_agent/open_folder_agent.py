"""Local Qwen 1.7B helper that resolves a subfolder under Desktop/Projects
and outputs PowerShell commands for the user to run manually.
"""

from pathlib import Path
from ollama import chat
from pydantic import BaseModel

MODEL = "qwen3:1.7b"


class FolderSelection(BaseModel):
    """Structured output returned by Qwen 1.7B."""

    folder_name: str
    found: bool


def get_projects_dir() -> Path:
    """Return the Desktop/Projects directory (supports OneDrive Desktop)."""
    home = Path.home()
    candidates = [
        home / "OneDrive" / "Desktop" / "Projects",
        home / "Desktop" / "Projects",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError(
        "Could not find 'Projects' folder on Desktop or OneDrive\\Desktop."
    )


def list_subfolders(projects_dir: Path) -> list[str]:
    """Return sorted names of direct subdirectories inside Projects."""
    return sorted(p.name for p in projects_dir.iterdir() if p.is_dir())


def resolve_folder_with_qwen(user_request: str, available_folders: list[str]) -> FolderSelection:
    """Ask Qwen 1.7B to match the user's request to an existing folder name."""
    folder_list = "\n".join(f"- {name}" for name in available_folders)
    system_prompt = (
        "You match a user's request to one exact folder name from the provided list.\n"
        "Rules:\n"
        "1. Pick ONLY from the available folders list (exact spelling/casing).\n"
        "2. Match case-insensitively or by partial/natural phrasing if unambiguous.\n"
        "3. If no folder matches, set found=false and folder_name=''."
    )
    user_prompt = (
        f"Available folders inside Projects:\n{folder_list}\n\n"
        f"User request: {user_request}"
    )

    response = chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        think=False,
        format=FolderSelection.model_json_schema(),
        options={"num_ctx": 2048, "temperature": 0.0},
    )
    return FolderSelection.model_validate_json(response.message.content)


def validate_folder_path(projects_dir: Path, folder_name: str) -> Path | None:
    """Ensure the chosen folder is a direct child directory of projects_dir."""
    if not folder_name:
        return None
    base = projects_dir.resolve()
    target = (base / folder_name).resolve()
    if target.parent != base or not target.is_dir():
        return None
    return target


def print_powershell_commands(folder_path: Path) -> None:
    """Print simple PowerShell commands instead of executing them."""
    path_str = str(folder_path)
    print("\nRun any of these PowerShell commands:")
    print(f'  Open in Explorer : Invoke-Item "{path_str}"')
    print(f'  Go to folder     : Set-Location "{path_str}"')
    print(f'  List contents    : Get-ChildItem "{path_str}"')


def main() -> None:
    """Interactive loop that matches a Projects subfolder and prints PowerShell commands."""
    projects_dir = get_projects_dir()
    subfolders = list_subfolders(projects_dir)

    print(f"Projects directory: {projects_dir}")
    print(f"Available folders : {', '.join(subfolders)}")
    print("Type a folder name or request (or 'exit' to quit).\n")

    while True:
        user_input = input("Folder / Prompt: ").strip()
        if not user_input:
            continue
        if user_input.lower() == "exit":
            break

        try:
            selection = resolve_folder_with_qwen(user_input, subfolders)
        except Exception as exc:
            print(f"Error talking to Ollama ({MODEL}): {exc}\n")
            continue

        if not selection.found:
            print(f"No matching folder found in {projects_dir.name}.\n")
            continue

        validated_path = validate_folder_path(projects_dir, selection.folder_name)
        if validated_path is None:
            print(f"Blocked invalid folder path: '{selection.folder_name}'\n")
            continue

        print_powershell_commands(validated_path)
        print()


if __name__ == "__main__":
    main()
