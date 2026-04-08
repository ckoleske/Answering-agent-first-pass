"""
PlumbingAgent — the core reasoning loop.

Drives the Claude agentic loop for one turn of the conversation: receives the
caller's transcribed speech, runs Claude (with tool calls as needed), and
returns the text to speak back plus a flow-control action.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import anthropic

from agent.prompts import build_system_prompt
from agent.tools import TOOL_SCHEMAS, execute_tool
from config import CLAUDE_MODEL, MAX_RESPONSE_TOKENS

if TYPE_CHECKING:
    from agent.session import CallSession
    from integrations.calendar_service import CalendarService
    from integrations.crm_service import CRMService

logger = logging.getLogger(__name__)


class PlumbingAgent:
    """
    Manages the Claude conversation loop for after-hours plumbing calls.

    Each call to process_turn() handles one full exchange:
    - caller speaks → transcription → agent processes → response text to speak.

    Claude may make multiple tool calls within a single turn (e.g., check
    availability, then book an appointment). The loop continues until Claude
    produces an end_turn response.
    """

    # Max internal tool-call iterations per caller turn (safety guard)
    _MAX_TOOL_ITERATIONS = 8

    def __init__(
        self,
        calendar: "CalendarService",
        crm: "CRMService",
    ) -> None:
        self._client = anthropic.Anthropic()
        self._calendar = calendar
        self._crm = crm

    # ── Public API ─────────────────────────────────────────────────────────────

    def start_call(self, session: "CallSession") -> dict:
        """
        Generate the opening greeting for a new incoming call.
        Returns the same dict shape as process_turn().
        """
        return self.process_turn(
            session=session,
            user_input="[CALL_CONNECTED] The call has just connected. Please greet the caller warmly.",
        )

    def process_turn(self, session: "CallSession", user_input: str) -> dict:
        """
        Process one caller turn and return a response dict:

            {
                "response_text": str,       # Text to speak aloud
                "action":        str,       # "continue" | "end" | "transfer"
                "transfer_to":   str|None,  # Phone number if action == "transfer"
            }
        """
        # Append the caller's input to conversation history
        session.messages.append({"role": "user", "content": user_input})

        response_text = ""
        iterations = 0

        while iterations < self._MAX_TOOL_ITERATIONS:
            iterations += 1

            response = self._client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=MAX_RESPONSE_TOKENS,
                system=build_system_prompt(),
                tools=TOOL_SCHEMAS,
                messages=session.messages,
            )

            logger.debug(
                "Claude stop_reason=%s iterations=%d blocks=%d",
                response.stop_reason,
                iterations,
                len(response.content),
            )

            # Persist Claude's turn to history
            session.messages.append(
                {"role": "assistant", "content": response.content}
            )

            # Collect any text Claude produced
            for block in response.content:
                if block.type == "text" and block.text.strip():
                    response_text = block.text.strip()

            if response.stop_reason == "end_turn":
                break

            if response.stop_reason != "tool_use":
                # Unexpected stop — just return what we have
                logger.warning("Unexpected stop_reason: %s", response.stop_reason)
                break

            # Execute all tool calls and collect results
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                logger.info("Tool call: %s  input=%s", block.name, block.input)
                result = execute_tool(
                    name=block.name,
                    tool_input=block.input,
                    session=session,
                    calendar=self._calendar,
                    crm=self._crm,
                )
                logger.debug("Tool result: %s", result[:120])
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    }
                )

            session.messages.append({"role": "user", "content": tool_results})

            # If a special action was triggered by a tool, break out
            if session.pending_action in ("end", "transfer"):
                break

        # Determine what the app layer should do next
        action = session.pending_action  # "continue" | "end" | "transfer"
        transfer_to = session.transfer_to

        # Use the farewell message as the spoken text when ending
        if action == "end" and session.farewell_message and not response_text:
            response_text = session.farewell_message

        # Guard: never return empty speech
        if not response_text:
            response_text = "I apologize — I lost my train of thought. Could you please repeat that?"

        session.reset_action()

        return {
            "response_text": response_text,
            "action": action,
            "transfer_to": transfer_to,
        }
