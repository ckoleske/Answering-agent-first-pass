"""
CLI demo — test the agent from your terminal without Twilio.

Usage:
    python demo.py

This simulates a phone call by running the agent's conversation loop in your
terminal. Type what a caller would say; the agent responds as it would on a
real after-hours call.

Requirements:
    ANTHROPIC_API_KEY must be set in your .env file or environment.
"""

import os
import sys
import textwrap

# Ensure project root is on the path when running directly
sys.path.insert(0, os.path.dirname(__file__))

from agent.agent import PlumbingAgent
from agent.session import CallSession
from integrations.calendar_service import MockCalendarService
from integrations.crm_service import MockCRMService


def print_agent(text: str, width: int = 72) -> None:
    print()
    print("  \033[36mAgent:\033[0m", end=" ")
    wrapped = textwrap.fill(text, width=width - 9, subsequent_indent=" " * 9)
    print(wrapped)
    print()


def print_banner() -> None:
    print("\033[1m" + "=" * 72 + "\033[0m")
    print("\033[1m  Eagan Plumbing Co. — After-Hours Agent  (CLI Demo)\033[0m")
    print("\033[1m" + "=" * 72 + "\033[0m")
    print("  Type what a caller would say and press Enter.")
    print("  Type  \033[33mquit\033[0m  or  \033[33mexit\033[0m  to stop.")
    print("  Type  \033[33m/debug\033[0m  to toggle verbose session info.")
    print("-" * 72)


def main() -> None:
    print_banner()

    calendar = MockCalendarService()
    crm = MockCRMService(persist_path="crm_data.json")
    plumbing_agent = PlumbingAgent(calendar=calendar, crm=crm)

    session = CallSession(
        call_sid="demo-call-001",
        caller_phone="+16515559999",
    )

    debug_mode = False

    # ── Opening greeting ───────────────────────────────────────────────────────
    print("\n  \033[90m[Call connected...]\033[0m")
    try:
        result = plumbing_agent.start_call(session)
    except Exception as exc:
        print(f"\n  \033[31mError starting call: {exc}\033[0m")
        print("  Make sure ANTHROPIC_API_KEY is set and you have network access.")
        return

    print_agent(result["response_text"])

    if result["action"] != "continue":
        print(f"\n  \033[90m[Call ended: {result['action']}]\033[0m")
        return

    # ── Conversation loop ──────────────────────────────────────────────────────
    while True:
        try:
            user_input = input("  \033[32mYou:\033[0m  ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n  \033[90m[Demo interrupted]\033[0m")
            break

        if not user_input:
            continue

        if user_input.lower() in ("quit", "exit"):
            print("\n  \033[90m[Demo ended by user]\033[0m")
            break

        if user_input.lower() == "/debug":
            debug_mode = not debug_mode
            print(f"\n  \033[90m[Debug mode: {'ON' if debug_mode else 'OFF'}]\033[0m\n")
            continue

        if debug_mode:
            print(f"\n  \033[90m[Session: {len(session.messages)} messages | "
                  f"customer={session.customer_name or 'unknown'} | "
                  f"action={session.pending_action}]\033[0m")

        try:
            result = plumbing_agent.process_turn(session, user_input)
        except Exception as exc:
            print(f"\n  \033[31mError: {exc}\033[0m\n")
            continue

        print_agent(result["response_text"])

        action = result["action"]
        if action == "end":
            print("  \033[90m[Call ended gracefully]\033[0m")
            break
        elif action == "transfer":
            number = result.get("transfer_to", "emergency line")
            print(f"  \033[90m[Transferring call to {number}]\033[0m")
            break

    # ── Post-call summary ──────────────────────────────────────────────────────
    if hasattr(crm, "summary"):
        print(f"\n  \033[90m{crm.summary()}\033[0m")
    print("\n" + "-" * 72)
    print("  Demo complete. CRM data saved to crm_data.json (if any calls were logged).")
    print("=" * 72 + "\n")


if __name__ == "__main__":
    main()
