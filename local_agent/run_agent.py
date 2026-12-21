"""Interactive runner for the Cypher local agent (verifies owner, plans, executes)."""

import getpass
import time

from central_server.config import OWNER_NAME
from central_server.database.registry_service import (
    log_execution,
    save_message,
    update_execution_timings,
)
from central_server.services.owner_auth import verify_passcode
from local_agent.executor import execute_plan
from local_agent.planner import MODEL, create_execution_plan_with_metrics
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
    timings = report.get("timings_ms")
    if timings:
        parts = [
            f"db={timings['db_retrieval_ms']}ms" if timings.get("db_retrieval_ms") is not None else None,
            f"prompt={timings['prompt_build_ms']}ms" if timings.get("prompt_build_ms") is not None else None,
            f"llm={timings['llm_ms']}ms" if timings.get("llm_ms") is not None else None,
            f"validate={timings.get('validation_ms', 0)}ms",
            f"exec={timings.get('execution_ms', 0)}ms",
            f"total={timings['total_ms']}ms",
        ]
        print("  Timings: " + " | ".join(p for p in parts if p))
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

        t_command_start = time.perf_counter()
        message_id: int | None = None
        try:
            message_id = save_message(user_input)["id"]
        except Exception:
            pass

        try:
            plan, plan_timings = create_execution_plan_with_metrics(user_input)
        except Exception as exc:
            total_ms = int((time.perf_counter() - t_command_start) * 1000)
            try:
                log_execution(
                    script_id=None,
                    parameters={"prompt": user_input},
                    execution_status="failed",
                    summary=f"Failed: Planner unavailable — {exc}",
                    error_message=str(exc),
                    duration_ms=total_ms,
                    message_id=message_id,
                    timings={
                        "db_retrieval_ms": None,
                        "prompt_build_ms": None,
                        "llm_ms": None,
                        "planning_total_ms": None,
                        "validation_ms": 0,
                        "execution_ms": 0,
                        "total_ms": total_ms,
                    },
                )
            except Exception:
                pass
            print(f"Planner error: {exc} (total={total_ms}ms)\n")
            continue

        print("\nPlanned steps:")
        if not plan.steps:
            reason = plan.cannot_handle_reason or "No executable steps in plan."
            total_ms = int((time.perf_counter() - t_command_start) * 1000)
            timings = {
                **plan_timings,
                "validation_ms": 0,
                "execution_ms": 0,
                "total_ms": total_ms,
            }
            try:
                log_execution(
                    script_id=None,
                    parameters={"prompt": user_input},
                    execution_status="failed",
                    summary=f"Failed: No executable steps — {reason}",
                    error_message=reason,
                    duration_ms=total_ms,
                    message_id=message_id,
                    timings=timings,
                )
            except Exception:
                pass
            print(f"  (none) — {reason}")
            print(
                f"  Timings: db={timings['db_retrieval_ms']}ms | prompt={timings['prompt_build_ms']}ms | "
                f"llm={timings['llm_ms']}ms | total={total_ms}ms\n"
            )
            continue

        for step in plan.steps:
            print(f"  {step.step_id}. {step.script_id}({step.parameters})")

        report = execute_plan(plan, message_id=message_id)
        exec_timings = report.get("timings_ms", {})
        wait_ms = exec_timings.get("confirmation_wait_ms", 0)
        total_ms = max(0, int((time.perf_counter() - t_command_start) * 1000) - wait_ms)
        timings = {
            **plan_timings,
            "validation_ms": exec_timings.get("validation_ms", 0),
            "execution_ms": exec_timings.get("execution_ms", 0),
            "total_ms": total_ms,
        }
        report["timings_ms"] = timings
        try:
            update_execution_timings(report.get("log_ids", []), timings)
        except Exception:
            pass
        print_report(report)


if __name__ == "__main__":
    main()
