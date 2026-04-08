"""
Tool definitions (JSON schemas for Claude) and execution handlers.

All tool handlers receive the raw input dict from Claude, plus references to
the calendar service, CRM service, and the active CallSession.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from config import ON_CALL_TECH_NAME, ON_CALL_TECH_PHONE

if TYPE_CHECKING:
    from agent.session import CallSession
    from integrations.calendar_service import CalendarService
    from integrations.crm_service import CRMService


# ── Tool JSON schemas (passed to Claude) ──────────────────────────────────────

TOOL_SCHEMAS: list[dict] = [
    {
        "name": "get_available_slots",
        "description": (
            "Retrieve open appointment time slots for scheduling a service visit. "
            "Always call this before presenting scheduling options to the customer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {
                    "type": "string",
                    "description": "Date to start searching from, in YYYY-MM-DD format. Use today's date.",
                },
                "days": {
                    "type": "integer",
                    "description": "Number of business days to look ahead (default 3).",
                    "default": 3,
                },
            },
            "required": ["start_date"],
        },
    },
    {
        "name": "book_appointment",
        "description": (
            "Book a service appointment for the customer using an available slot ID "
            "returned by get_available_slots. Confirm all details with the customer "
            "before calling this."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "slot_id": {
                    "type": "string",
                    "description": "The slot_id from get_available_slots.",
                },
                "customer_name": {"type": "string"},
                "phone": {"type": "string"},
                "address": {
                    "type": "string",
                    "description": "Full service address including city and zip.",
                },
                "issue_description": {
                    "type": "string",
                    "description": "Brief description of the plumbing problem.",
                },
                "urgency": {
                    "type": "string",
                    "enum": ["emergency", "urgent", "standard"],
                    "description": (
                        "emergency = active flooding/no water/sewage; "
                        "urgent = significant issue needs next-day service; "
                        "standard = routine repair or maintenance."
                    ),
                },
            },
            "required": [
                "slot_id",
                "customer_name",
                "phone",
                "address",
                "issue_description",
                "urgency",
            ],
        },
    },
    {
        "name": "save_customer_info",
        "description": (
            "Save or update the customer's contact information in the CRM. "
            "Call this before ending every call."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "phone": {"type": "string"},
                "address": {"type": "string"},
                "email": {
                    "type": "string",
                    "description": "Optional email address.",
                },
                "notes": {
                    "type": "string",
                    "description": "Any helpful notes about the customer or property.",
                },
            },
            "required": ["name", "phone", "address"],
        },
    },
    {
        "name": "log_call_summary",
        "description": (
            "Record a summary of this call in the CRM. "
            "Call this before ending every call."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string"},
                "phone": {"type": "string"},
                "issue_summary": {
                    "type": "string",
                    "description": "One or two sentence summary of the caller's issue.",
                },
                "resolution": {
                    "type": "string",
                    "description": "What was done — e.g., appointment scheduled, transferred to emergency line, etc.",
                },
                "appointment_booked": {"type": "boolean"},
                "follow_up_needed": {
                    "type": "boolean",
                    "description": "True if someone from the office needs to follow up.",
                },
                "notes": {
                    "type": "string",
                    "description": "Any additional notes for the office team.",
                },
            },
            "required": [
                "customer_name",
                "phone",
                "issue_summary",
                "resolution",
                "appointment_booked",
            ],
        },
    },
    {
        "name": "get_on_call_technician",
        "description": (
            "Get the name and contact information for the technician currently "
            "on call for emergency service. Use this for true emergencies."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "transfer_to_emergency",
        "description": (
            "Transfer this call to the on-call emergency technician for immediate "
            "assistance. Use only for genuine emergencies after getting the tech info."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "tech_name": {
                    "type": "string",
                    "description": "Name of the on-call tech (from get_on_call_technician).",
                },
                "situation_summary": {
                    "type": "string",
                    "description": "Brief summary of the emergency to relay to the tech.",
                },
            },
            "required": ["tech_name", "situation_summary"],
        },
    },
    {
        "name": "end_call",
        "description": (
            "Gracefully end the call after all business has been completed. "
            "Always save customer info and log the call before calling this."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "farewell": {
                    "type": "string",
                    "description": "Warm farewell message to say to the customer.",
                },
            },
            "required": ["farewell"],
        },
    },
]


# ── Tool execution ─────────────────────────────────────────────────────────────

def execute_tool(
    name: str,
    tool_input: dict,
    session: "CallSession",
    calendar: "CalendarService",
    crm: "CRMService",
) -> str:
    """
    Route a tool call to the appropriate handler.
    Returns a string result to pass back to Claude as a tool_result.
    Also sets session.pending_action for special flow control (transfer/end).
    """
    handlers = {
        "get_available_slots": lambda: _get_available_slots(tool_input, calendar),
        "book_appointment": lambda: _book_appointment(tool_input, session, calendar),
        "save_customer_info": lambda: _save_customer_info(tool_input, session, crm),
        "log_call_summary": lambda: _log_call_summary(tool_input, session, crm),
        "get_on_call_technician": lambda: _get_on_call_technician(),
        "transfer_to_emergency": lambda: _transfer_to_emergency(tool_input, session),
        "end_call": lambda: _end_call(tool_input, session),
    }

    handler = handlers.get(name)
    if handler is None:
        return f"Unknown tool: {name}"
    try:
        return handler()
    except Exception as exc:
        return f"Tool error: {exc}"


# ── Handlers ───────────────────────────────────────────────────────────────────

def _get_available_slots(tool_input: dict, calendar: "CalendarService") -> str:
    start_date = tool_input.get("start_date", date.today().isoformat())
    days = int(tool_input.get("days", 3))
    slots = calendar.get_available_slots(start_date, days)
    if not slots:
        return "No available slots found for the requested period."
    # Use the calendar's formatter if available (MockCalendarService has one)
    if hasattr(calendar, "format_slots_for_display"):
        return calendar.format_slots_for_display(slots)  # type: ignore[attr-defined]
    # Fallback plain text
    lines = [
        f"[{s.slot_id}] {s.day_name} {s.date} {s.start_time}–{s.end_time} with {s.technician}"
        for s in slots
    ]
    return "\n".join(lines)


def _book_appointment(
    tool_input: dict, session: "CallSession", calendar: "CalendarService"
) -> str:
    appt = calendar.book_appointment(
        slot_id=tool_input["slot_id"],
        customer_name=tool_input["customer_name"],
        phone=tool_input["phone"],
        address=tool_input["address"],
        issue_description=tool_input["issue_description"],
        urgency=tool_input["urgency"],
    )
    if appt is None:
        return (
            "That time slot is no longer available. Please call get_available_slots "
            "again and offer the customer another option."
        )
    # Store in session so we can reference it later
    session.booked_appointment = appt
    return (
        f"Appointment confirmed!\n"
        f"Confirmation number: {appt.confirmation_number}\n"
        f"Date: {appt.day_name if hasattr(appt, 'day_name') else appt.date}, "
        f"{appt.start_time}–{appt.end_time}\n"
        f"Technician: {appt.technician}\n"
        f"Address: {appt.address}"
    )


def _save_customer_info(
    tool_input: dict, session: "CallSession", crm: "CRMService"
) -> str:
    customer = crm.save_customer(
        name=tool_input["name"],
        phone=tool_input["phone"],
        address=tool_input["address"],
        email=tool_input.get("email", ""),
        notes=tool_input.get("notes", ""),
    )
    session.customer_id = customer.customer_id
    session.customer_name = tool_input["name"]
    return f"Customer saved. ID: {customer.customer_id}"


def _log_call_summary(
    tool_input: dict, session: "CallSession", crm: "CRMService"
) -> str:
    log = crm.log_call(
        call_sid=session.call_sid,
        caller_phone=session.caller_phone,
        customer_name=tool_input["customer_name"],
        issue_summary=tool_input["issue_summary"],
        resolution=tool_input["resolution"],
        appointment_booked=tool_input["appointment_booked"],
        follow_up_needed=tool_input.get("follow_up_needed", False),
        notes=tool_input.get("notes", ""),
    )
    # If a service ticket should be created alongside the log
    if session.customer_id and session.booked_appointment:
        appt = session.booked_appointment
        crm.create_service_ticket(
            customer_id=session.customer_id,
            customer_name=tool_input["customer_name"],
            phone=tool_input["phone"],
            address=appt.address,
            issue_description=tool_input["issue_summary"],
            urgency=appt.urgency,
            appointment_id=appt.appointment_id,
            notes=tool_input.get("notes", ""),
        )
    return f"Call logged. Log ID: {log.log_id}"


def _get_on_call_technician() -> str:
    return (
        f"On-call technician: {ON_CALL_TECH_NAME}\n"
        f"Phone: {ON_CALL_TECH_PHONE}\n"
        "This technician is available right now for emergency dispatch."
    )


def _transfer_to_emergency(tool_input: dict, session: "CallSession") -> str:
    tech_name = tool_input["tech_name"]
    session.pending_action = "transfer"
    session.transfer_to = ON_CALL_TECH_PHONE
    return (
        f"Ready to transfer to {tech_name} at {ON_CALL_TECH_PHONE}. "
        "Tell the customer you are connecting them now."
    )


def _end_call(tool_input: dict, session: "CallSession") -> str:
    session.pending_action = "end"
    session.farewell_message = tool_input.get("farewell", "Thank you for calling. Goodbye!")
    return "Call ending sequence initiated."
