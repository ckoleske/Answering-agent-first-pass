"""
Calendar / Scheduling Service — abstract interface + mock implementation.

Swap MockCalendarService for a real integration (Google Calendar, ServiceTitan
scheduling, Housecall Pro, etc.) by implementing the CalendarService base class.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional
import random


# ── Data models ────────────────────────────────────────────────────────────────

@dataclass
class TimeSlot:
    slot_id: str
    date: str              # YYYY-MM-DD
    day_name: str          # e.g. "Tuesday"
    start_time: str        # e.g. "8:00 AM"
    end_time: str          # e.g. "10:00 AM"
    technician: str
    available: bool = True


@dataclass
class Appointment:
    appointment_id: str
    confirmation_number: str
    customer_name: str
    phone: str
    address: str
    issue_description: str
    urgency: str
    date: str
    start_time: str
    end_time: str
    technician: str
    status: str = "scheduled"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    notes: str = ""


# ── Abstract interface ─────────────────────────────────────────────────────────

class CalendarService(ABC):
    """Interface that any real calendar/scheduling integration must implement."""

    @abstractmethod
    def get_available_slots(
        self, start_date: str, days: int = 3
    ) -> list[TimeSlot]:
        """
        Return available time slots starting from start_date for `days` days.
        start_date format: YYYY-MM-DD
        """

    @abstractmethod
    def book_appointment(
        self,
        slot_id: str,
        customer_name: str,
        phone: str,
        address: str,
        issue_description: str,
        urgency: str,
        notes: str = "",
    ) -> Optional[Appointment]:
        """
        Book an available slot. Returns the Appointment on success, None if
        the slot is no longer available.
        """

    @abstractmethod
    def cancel_appointment(self, appointment_id: str) -> bool:
        """Cancel an appointment. Returns True on success."""

    @abstractmethod
    def get_appointments(
        self, date: Optional[str] = None
    ) -> list[Appointment]:
        """Return all (or date-filtered) appointments."""


# ── Mock implementation ────────────────────────────────────────────────────────

_TECHNICIANS = ["Mike Johnson", "Sarah Williams", "Tom Chen"]

# 2-hour appointment windows throughout the workday
_SLOT_WINDOWS = [
    ("8:00 AM", "10:00 AM"),
    ("10:00 AM", "12:00 PM"),
    ("12:00 PM", "2:00 PM"),
    ("2:00 PM", "4:00 PM"),
    ("4:00 PM", "6:00 PM"),
]


class MockCalendarService(CalendarService):
    """
    In-memory scheduling service for development and testing.

    Generates realistic availability for the next several business days.
    Approximately 40% of slots are pre-booked to simulate a real schedule.
    """

    def __init__(self, seed: int = 42):
        self._appointments: dict[str, Appointment] = {}   # appointment_id → Appointment
        self._slots: dict[str, TimeSlot] = {}             # slot_id → TimeSlot
        self._rng = random.Random(seed)
        self._generate_slots_for_next_days(14)            # Pre-generate 2 weeks

    # ── CalendarService impl ───────────────────────────────────────────────────

    def get_available_slots(
        self, start_date: str, days: int = 3
    ) -> list[TimeSlot]:
        try:
            start = date.fromisoformat(start_date)
        except ValueError:
            start = date.today()

        # Ensure future slots are generated
        self._generate_slots_for_next_days(
            (start - date.today()).days + days + 7
        )

        results: list[TimeSlot] = []
        for offset in range(days + 7):          # Search extra days to cover weekends
            check_date = start + timedelta(days=offset)
            if check_date.weekday() >= 5:       # Skip Saturday/Sunday
                continue
            for slot in self._slots.values():
                if slot.date == check_date.isoformat() and slot.available:
                    results.append(slot)
            if len({s.date for s in results}) >= days:
                break

        return sorted(results, key=lambda s: (s.date, s.start_time))

    def book_appointment(
        self,
        slot_id: str,
        customer_name: str,
        phone: str,
        address: str,
        issue_description: str,
        urgency: str,
        notes: str = "",
    ) -> Optional[Appointment]:
        slot = self._slots.get(slot_id)
        if not slot or not slot.available:
            return None

        slot.available = False
        appt = Appointment(
            appointment_id=f"APT-{uuid.uuid4().hex[:8].upper()}",
            confirmation_number=f"PLM-{uuid.uuid4().hex[:6].upper()}",
            customer_name=customer_name,
            phone=phone,
            address=address,
            issue_description=issue_description,
            urgency=urgency,
            date=slot.date,
            start_time=slot.start_time,
            end_time=slot.end_time,
            technician=slot.technician,
            notes=notes,
        )
        self._appointments[appt.appointment_id] = appt
        return appt

    def cancel_appointment(self, appointment_id: str) -> bool:
        appt = self._appointments.get(appointment_id)
        if not appt:
            return False
        appt.status = "cancelled"
        # Re-open the slot
        for slot in self._slots.values():
            if (
                slot.date == appt.date
                and slot.start_time == appt.start_time
                and slot.technician == appt.technician
            ):
                slot.available = True
                break
        return True

    def get_appointments(
        self, date: Optional[str] = None
    ) -> list[Appointment]:
        appts = list(self._appointments.values())
        if date:
            appts = [a for a in appts if a.date == date]
        return sorted(appts, key=lambda a: (a.date, a.start_time))

    # ── Slot generation ────────────────────────────────────────────────────────

    def _generate_slots_for_next_days(self, total_days: int) -> None:
        """Generate time slots for all weekdays in the given range."""
        today = date.today()
        for offset in range(total_days):
            check_date = today + timedelta(days=offset)
            if check_date.weekday() >= 5:  # Skip weekends
                continue
            date_str = check_date.isoformat()
            day_name = check_date.strftime("%A")
            for tech in _TECHNICIANS:
                for start_time, end_time in _SLOT_WINDOWS:
                    sid = f"{date_str}_{start_time.replace(':', '').replace(' ', '')}_{tech[:2].upper()}"
                    if sid in self._slots:
                        continue
                    # ~40% of existing slots are pre-booked
                    available = self._rng.random() > 0.4
                    self._slots[sid] = TimeSlot(
                        slot_id=sid,
                        date=date_str,
                        day_name=day_name,
                        start_time=start_time,
                        end_time=end_time,
                        technician=tech,
                        available=available,
                    )

    def format_slots_for_display(self, slots: list[TimeSlot]) -> str:
        """Return a human-readable summary of available slots for Claude."""
        if not slots:
            return "No available slots found in the requested range."

        lines: list[str] = []
        current_date = ""
        for slot in slots:
            if slot.date != current_date:
                current_date = slot.date
                d = date.fromisoformat(slot.date)
                lines.append(f"\n{slot.day_name}, {d.strftime('%B %d')}:")
            lines.append(
                f"  - [{slot.slot_id}] {slot.start_time}–{slot.end_time} "
                f"with {slot.technician}"
            )
        return "\n".join(lines).strip()
