"""CLI entrypoint:  python -m mac_operator "open Safari and search for the weather"."""

from __future__ import annotations

import argparse
import os
import sys
import time

from dotenv import load_dotenv

from .agent import Agent, C


def _env_auto_approve() -> bool:
    return os.environ.get("OPERATOR_AUTO_APPROVE", "").strip().lower() in ("1", "true", "yes")


def build_approval_fn(auto_approve: bool):
    if auto_approve:
        return None  # no gating; agent runs unattended

    def ask(action: str, params: dict) -> str:
        prompt = (
            f"{C.YELLOW}Approve action '{action}'? "
            f"[Enter=yes / n=deny / q=quit]{C.RESET} "
        )
        answer = input(prompt).strip().lower()
        if answer == "q":
            print("Quitting.")
            sys.exit(0)
        return "deny" if answer == "n" else "approve"

    return ask


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(
        prog="mac_operator",
        description="A macOS computer-use agent powered by Claude.",
    )
    parser.add_argument("task", nargs="?", help="What you want the agent to do.")
    parser.add_argument(
        "--model",
        default=os.environ.get("OPERATOR_MODEL", "claude-sonnet-4-6"),
        help="Claude model to use (default: claude-sonnet-4-6).",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=int(os.environ.get("OPERATOR_MAX_STEPS", "40")),
        help="Maximum agent loop iterations.",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Auto-approve every action (UNATTENDED, riskier). "
        "Same as OPERATOR_AUTO_APPROVE=true in .env.",
    )
    args = parser.parse_args()
    auto_approve = args.yes or _env_auto_approve()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print(f"{C.RED}ANTHROPIC_API_KEY is not set. Copy .env.example to .env first.{C.RESET}")
        sys.exit(1)

    task = args.task or input("What should Operator do? ").strip()
    if not task:
        print("No task given.")
        sys.exit(1)

    if auto_approve:
        print(
            f"{C.RED}Running UNATTENDED with auto-approval. "
            f"Move the mouse to a screen corner to abort.{C.RESET}"
        )
    for n in (3, 2, 1):
        print(f"Starting in {n}... (switch to the screen you want controlled)", end="\r")
        time.sleep(1)
    print(" " * 70, end="\r")

    agent = Agent(
        model=args.model,
        max_steps=args.max_steps,
        approval_fn=build_approval_fn(auto_approve),
    )

    try:
        summary = agent.run(task)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(130)

    print(f"\n{C.GREEN}== Summary =={C.RESET}\n{summary}")


if __name__ == "__main__":
    main()
