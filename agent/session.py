"""
Call session state — one instance per active phone call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


@dataclass
class CallSession:
    """Holds all state for a single active phone call."""

    call_sid: str                          # Twilio CallSid
    caller_phone: str                      # Caller's phone number from Twilio

    # Conversation history passed to Claude on every turn
    messages: list[dict[str, Any]] = field(default_factory=list)

    # Customer info collected during the call
    customer_id: Optional[str] = None
    customer_name: str = ""

    # Appointment booked this call (set by book_appointment tool)
    booked_appointment: Any = None          # Appointment dataclass or None

    # Flow control flags set by tools
    pending_action: str = "continue"        # "continue" | "end" | "transfer"
    transfer_to: Optional[str] = None       # Phone number to transfer to
    farewell_message: str = ""

    # Silence / no-input tracking
    no_input_count: int = 0
    max_no_input: int = 3

    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def reset_action(self) -> None:
        """Clear the pending action after it has been handled."""
        self.pending_action = "continue"
        self.transfer_to = None


class SessionStore:
    """
    In-memory store for active call sessions, keyed by Twilio CallSid.

    For production with multiple workers, replace this with a Redis-backed
    implementation using the same interface.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, CallSession] = {}

    def create(self, call_sid: str, caller_phone: str) -> CallSession:
        session = CallSession(call_sid=call_sid, caller_phone=caller_phone)
        self._sessions[call_sid] = session
        return session

    def get(self, call_sid: str) -> Optional[CallSession]:
        return self._sessions.get(call_sid)

    def get_or_create(self, call_sid: str, caller_phone: str = "") -> CallSession:
        session = self._sessions.get(call_sid)
        if session is None:
            session = self.create(call_sid, caller_phone)
        return session

    def delete(self, call_sid: str) -> None:
        self._sessions.pop(call_sid, None)

    def __len__(self) -> int:
        return len(self._sessions)
