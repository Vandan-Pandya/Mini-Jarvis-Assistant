"""Idempotent seed script to register Cypher's local tasks in PostgreSQL."""

from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from central_server.database.connection import Base, SessionLocal, engine
from central_server.database.models import Category, Parameter, Permission, Script

CATEGORIES: list[dict[str, str]] = [
    {
        "name": "File Management",
        "description": "Operations for inspecting, creating, and opening Desktop folders.",
    },
    {
        "name": "Browser",
        "description": "Operations for opening websites in the user's browser.",
    },
]

SCRIPTS: list[dict[str, Any]] = [
    {
        "id": "open_folder",
        "script_name": "Open Desktop Folder",
        "description": "Open an existing folder on the user's Desktop (or inside Projects) in File Explorer.",
        "category": "File Management",
        "module_path": "local_agent.tasks",
        "function_name": "open_folder",
        "is_enabled": True,
        "permission": {
            "is_allowed": True,
            "requires_confirmation": False,
            "risk_level": "low",
            "notes": "Read-only navigation inside Desktop.",
        },
        "parameters": [
            {
                "parameter_name": "folder_name",
                "data_type": "string",
                "is_required": True,
                "description": "Folder name or relative path from Desktop, e.g. 'Projects/questions' or 'DSA'.",
                "default_value": None,
            }
        ],
    },
    {
        "id": "list_folders",
        "script_name": "List Desktop Folders",
        "description": "List subfolders on the user's Desktop or inside a Desktop subfolder.",
        "category": "File Management",
        "module_path": "local_agent.tasks",
        "function_name": "list_folders",
        "is_enabled": True,
        "permission": {
            "is_allowed": True,
            "requires_confirmation": False,
            "risk_level": "low",
            "notes": "Read-only directory listing.",
        },
        "parameters": [
            {
                "parameter_name": "parent_folder",
                "data_type": "string",
                "is_required": False,
                "description": "Subfolder name like 'Projects', or empty for Desktop root.",
                "default_value": "",
            }
        ],
    },
    {
        "id": "create_folder",
        "script_name": "Create Desktop Folder",
        "description": "Create a new folder on the user's Desktop.",
        "category": "File Management",
        "module_path": "local_agent.tasks",
        "function_name": "create_folder",
        "is_enabled": True,
        "permission": {
            "is_allowed": True,
            "requires_confirmation": True,
            "risk_level": "medium",
            "notes": "Modifies filesystem inside Desktop.",
        },
        "parameters": [
            {
                "parameter_name": "folder_name",
                "data_type": "string",
                "is_required": True,
                "description": "Relative folder path to create, e.g. 'College_work' or 'Projects/demo'.",
                "default_value": None,
            }
        ],
    },
    {
        "id": "open_url",
        "script_name": "Open Website URL",
        "description": "Open a website URL in the default browser.",
        "category": "Browser",
        "module_path": "local_agent.tasks",
        "function_name": "open_url",
        "is_enabled": True,
        "permission": {
            "is_allowed": True,
            "requires_confirmation": False,
            "risk_level": "low",
            "notes": "Launches http/https URL in browser.",
        },
        "parameters": [
            {
                "parameter_name": "url",
                "data_type": "string",
                "is_required": True,
                "description": "Full URL starting with https:// or http://.",
                "default_value": None,
            }
        ],
    },
]


def seed_database(db: Session) -> None:
    """Insert or update categories, scripts, parameters, and permissions."""
    category_map: dict[str, Category] = {}

    for cat_data in CATEGORIES:
        category = db.scalar(select(Category).where(Category.name == cat_data["name"]))
        if category is None:
            category = Category(**cat_data)
            db.add(category)
            db.flush()
        else:
            category.description = cat_data["description"]
        category_map[category.name] = category

    for item in SCRIPTS:
        category = category_map[item["category"]]
        script = db.get(Script, item["id"])
        if script is None:
            script = Script(
                id=item["id"],
                script_name=item["script_name"],
                description=item["description"],
                category_id=category.id,
                module_path=item["module_path"],
                function_name=item["function_name"],
                is_enabled=item["is_enabled"],
            )
            db.add(script)
            db.flush()
        else:
            script.script_name = item["script_name"]
            script.description = item["description"]
            script.category_id = category.id
            script.module_path = item["module_path"]
            script.function_name = item["function_name"]

        perm_data: dict[str, Any] = item["permission"]
        perm = db.scalar(select(Permission).where(Permission.script_id == script.id))
        if perm is None:
            db.add(
                Permission(
                    script_id=script.id,
                    is_allowed=perm_data["is_allowed"],
                    requires_confirmation=perm_data["requires_confirmation"],
                    risk_level=perm_data["risk_level"],
                    notes=perm_data["notes"],
                )
            )
        else:
            perm.is_allowed = perm_data["is_allowed"]
            perm.requires_confirmation = perm_data["requires_confirmation"]
            perm.risk_level = perm_data["risk_level"]
            perm.notes = perm_data["notes"]

        params_list: list[dict[str, Any]] = item["parameters"]
        for p_data in params_list:
            param = db.scalar(
                select(Parameter).where(
                    Parameter.script_id == script.id,
                    Parameter.parameter_name == p_data["parameter_name"],
                )
            )
            if param is None:
                db.add(
                    Parameter(
                        script_id=script.id,
                        parameter_name=p_data["parameter_name"],
                        data_type=p_data["data_type"],
                        is_required=p_data["is_required"],
                        description=p_data["description"],
                        default_value=p_data["default_value"],
                    )
                )
            else:
                param.data_type = p_data["data_type"]
                param.is_required = p_data["is_required"]
                param.description = p_data["description"]
                param.default_value = p_data["default_value"]

    db.commit()


def main() -> None:
    """Ensure tables exist and seed the default local task registry."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db)
    print("Cypher script registry seeded successfully!")


if __name__ == "__main__":
    main()
