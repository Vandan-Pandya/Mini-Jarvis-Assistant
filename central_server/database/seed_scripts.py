"""Idempotent seed script that syncs Cypher's TASK_REGISTRY into PostgreSQL.

Task metadata lives solely in local_agent/tasks.py (TASK_REGISTRY) so database
rows never drift out of sync with the local handlers.
"""

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from central_server.database.connection import Base, SessionLocal, engine
from central_server.database.models import Category, Parameter, Permission, Script
from local_agent.tasks import TASK_REGISTRY

CATEGORY_DESCRIPTIONS: dict[str, str] = {
    "File Management": "Operations for inspecting, creating, and opening Desktop folders.",
    "Browser": "Operations for opening websites in the user's browser.",
}


def seed_database(db: Session, reset_permissions: bool = False) -> None:
    """Insert or update categories, scripts, parameters, and permissions from TASK_REGISTRY.

    Preserves existing runtime toggles (Script.is_enabled, Permission.is_allowed,
    Permission.requires_confirmation) unless reset_permissions=True.
    """
    category_map: dict[str, Category] = {}

    category_names = sorted({spec.category for spec in TASK_REGISTRY.values()})
    for name in category_names:
        description = CATEGORY_DESCRIPTIONS.get(name)
        category = db.scalar(select(Category).where(Category.name == name))
        if category is None:
            category = Category(name=name, description=description)
            db.add(category)
            db.flush()
        else:
            category.description = description
        category_map[name] = category

    for spec in TASK_REGISTRY.values():
        category = category_map[spec.category]
        script = db.get(Script, spec.script_id)
        if script is None:
            script = Script(
                id=spec.script_id,
                script_name=spec.script_name,
                description=spec.description,
                category_id=category.id,
                is_enabled=spec.is_enabled,
            )
            db.add(script)
            db.flush()
        else:
            script.script_name = spec.script_name
            script.description = spec.description
            script.category_id = category.id

        perm = db.scalar(select(Permission).where(Permission.script_id == script.id))
        if perm is None:
            db.add(
                Permission(
                    script_id=script.id,
                    is_allowed=spec.is_allowed,
                    requires_confirmation=spec.requires_confirmation,
                    risk_level=spec.risk_level,
                    notes=spec.permission_notes,
                )
            )
        elif reset_permissions:
            perm.is_allowed = spec.is_allowed
            perm.requires_confirmation = spec.requires_confirmation
            perm.risk_level = spec.risk_level
            perm.notes = spec.permission_notes
        else:
            # Preserve runtime policy choices (is_allowed, requires_confirmation)
            perm.risk_level = spec.risk_level
            perm.notes = spec.permission_notes

        for p_spec in spec.parameter_specs:
            param = db.scalar(
                select(Parameter).where(
                    Parameter.script_id == script.id,
                    Parameter.parameter_name == p_spec.name,
                )
            )
            if param is None:
                db.add(
                    Parameter(
                        script_id=script.id,
                        parameter_name=p_spec.name,
                        data_type=p_spec.data_type,
                        is_required=p_spec.is_required,
                        description=p_spec.description,
                        default_value=p_spec.default_value,
                    )
                )
            else:
                param.data_type = p_spec.data_type
                param.is_required = p_spec.is_required
                param.description = p_spec.description
                param.default_value = p_spec.default_value

    db.commit()


def main(reset_permissions: bool = False) -> None:
    """Ensure tables exist and seed the default local task registry."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db, reset_permissions=reset_permissions)
    if reset_permissions:
        print("Cypher script registry seeded and permissions reset to defaults!")
    else:
        print("Cypher script registry seeded successfully (existing permission policies preserved)!")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Sync TASK_REGISTRY metadata into PostgreSQL."
    )
    parser.add_argument(
        "--reset-permissions",
        action="store_true",
        help="Reset existing Permission rows back to TASK_REGISTRY defaults.",
    )
    args = parser.parse_args()
    main(reset_permissions=args.reset_permissions)
