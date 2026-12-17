"""Interactive runner for the Cypher local agent (verifies owner, plans, executes)."""

import getpass

from central_server.config import OWNER_NAME
from central_server.services.owner_auth import verify_passcode
from local_agent.executor import execute_plan
from local_agent.planner import MODEL, create_execution_plan
from local_agent.tasks import TASK_REGISTRY

MAX_AUTH_ATTEMPTS = 3


def verify_owner_session() -> bool:
    """Ask the person at the laptop to confirm they are the owner before unlocking."""
    print(f"Identity Check — Verify you are {OWNER_NAME} to unlock Cypher.")
    for attempt in range(1, MAX_AUTH_ATTEMPTS + 1):
        entered = getpass.getpass(
            f"Enter Cypher passcode ({attempt}/{MAX_AUTH_ATTEMPTS}): "
        )
        if verify_passcode(entered):
            print(f"Verified! Welcome back, {OWNER_NAME}.\n")
            return True
        print("Incorrect passcode.")

    print("Access denied. Cypher will not execute tasks without owner verification.")
    return False


def print_report(report: dict) -> None:
    """Print a structured completion summary."""
    print("\n--- Completion Report ---")
    for item in report["completed"]:
        print(f"  [OK]   Step {item['step_id']} ({item['script_id']}): {item['output']}")
    for item in report["failed"]:
        print(f"  [FAIL] Step {item['step_id']} ({item['script_id']}): {item['error']}")
    for item in report["skipped"]:
        reason = item.get("reason", "Skipped")
        print(f"  [SKIP] Step {item['step_id']} ({item['script_id']}): {reason}")
    if "message" in report:
        print(f"  Note: {report['message']}")
    print("-------------------------\n")


def main() -> None:
    """Verify the owner on startup, then run the interactive prompt -> plan -> execute loop."""
    if not verify_owner_session():
        return

    print(f"Cypher Local Agent (Planner: {MODEL})")
    print(f"Registered tasks: {', '.join(TASK_REGISTRY.keys())}")
    print("Type a command (or 'exit' to quit).\n")

    while True:
        user_input = input("You: ").strip()
        if not user_input:
            continue
        if user_input.lower() == "exit":
            break

        try:
            plan = create_execution_plan(user_input)
        except Exception as exc:
            print(f"Planner error: {exc}\n")
            continue

        print("\nPlanned steps:")
        if not plan.steps:
            print(f"  (none) — {plan.cannot_handle_reason}\n")
            continue

        for step in plan.steps:
            print(f"  {step.step_id}. {step.script_id}({step.parameters})")

        report = execute_plan(plan)
        print_report(report)


if __name__ == "__main__":
    main()
