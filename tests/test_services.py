"""
Unit tests for the mock calendar and CRM services.
These run without an Anthropic API key — they test the tool layer only.

Run:
    pip install pytest
    pytest tests/
"""

from datetime import date

from integrations.calendar_service import MockCalendarService
from integrations.crm_service import MockCRMService


# ── Calendar tests ─────────────────────────────────────────────────────────────

class TestMockCalendarService:
    def setup_method(self):
        self.calendar = MockCalendarService(seed=1)

    def test_get_available_slots_returns_results(self):
        today = date.today().isoformat()
        slots = self.calendar.get_available_slots(today, days=3)
        assert len(slots) > 0, "Expected at least one available slot"

    def test_slots_are_on_weekdays(self):
        today = date.today().isoformat()
        slots = self.calendar.get_available_slots(today, days=5)
        for slot in slots:
            d = date.fromisoformat(slot.date)
            assert d.weekday() < 5, f"Slot on weekend: {slot.date}"

    def test_slot_ids_are_unique(self):
        today = date.today().isoformat()
        slots = self.calendar.get_available_slots(today, days=5)
        ids = [s.slot_id for s in slots]
        assert len(ids) == len(set(ids)), "Duplicate slot IDs found"

    def test_book_appointment_marks_slot_unavailable(self):
        today = date.today().isoformat()
        slots = self.calendar.get_available_slots(today, days=3)
        assert slots, "No slots to book"
        slot = slots[0]

        appt = self.calendar.book_appointment(
            slot_id=slot.slot_id,
            customer_name="Test Customer",
            phone="+16515551234",
            address="123 Test St, Eagan, MN 55122",
            issue_description="Leaky faucet",
            urgency="standard",
        )
        assert appt is not None
        assert appt.confirmation_number.startswith("PLM-")

        # Slot should no longer appear in available
        remaining = self.calendar.get_available_slots(today, days=3)
        assert all(s.slot_id != slot.slot_id for s in remaining), (
            "Booked slot still appears as available"
        )

    def test_book_unavailable_slot_returns_none(self):
        result = self.calendar.book_appointment(
            slot_id="nonexistent-slot-id",
            customer_name="Test",
            phone="+16515551234",
            address="123 Test St, Eagan, MN",
            issue_description="Test",
            urgency="standard",
        )
        assert result is None

    def test_format_slots_for_display(self):
        today = date.today().isoformat()
        slots = self.calendar.get_available_slots(today, days=2)
        text = self.calendar.format_slots_for_display(slots)
        assert "AM" in text or "PM" in text
        assert len(text) > 0


# ── CRM tests ──────────────────────────────────────────────────────────────────

class TestMockCRMService:
    def setup_method(self):
        self.crm = MockCRMService()  # No persistence

    def test_save_and_retrieve_customer(self):
        customer = self.crm.save_customer(
            name="Jane Smith",
            phone="+16515555555",
            address="456 Oak Ave, Eagan, MN 55122",
        )
        assert customer.customer_id.startswith("CUST-")

        found = self.crm.find_customer_by_phone("+16515555555")
        assert found is not None
        assert found.name == "Jane Smith"

    def test_update_existing_customer(self):
        self.crm.save_customer("Old Name", "+16515556666", "Old Address")
        updated = self.crm.save_customer("New Name", "+16515556666", "New Address")
        found = self.crm.find_customer_by_phone("+16515556666")
        assert found.name == "New Name"
        assert found.address == "New Address"

    def test_unknown_phone_returns_none(self):
        result = self.crm.find_customer_by_phone("+16515559999")
        assert result is None

    def test_log_call(self):
        log = self.crm.log_call(
            call_sid="CAtest123",
            caller_phone="+16515557777",
            customer_name="Bob Jones",
            issue_summary="Kitchen sink drain clog",
            resolution="Appointment scheduled for Tuesday 8 AM",
            appointment_booked=True,
        )
        assert log.log_id.startswith("LOG-")
        assert log.appointment_booked is True

    def test_create_service_ticket(self):
        customer = self.crm.save_customer("Alice", "+16515558888", "789 Elm St")
        ticket = self.crm.create_service_ticket(
            customer_id=customer.customer_id,
            customer_name="Alice",
            phone="+16515558888",
            address="789 Elm St, Eagan, MN",
            issue_description="Water heater not heating",
            urgency="urgent",
        )
        assert ticket.ticket_id.startswith("TKT-")
        history = self.crm.get_service_history(customer.customer_id)
        assert len(history) == 1
        assert history[0].urgency == "urgent"

    def test_phone_normalization(self):
        self.crm.save_customer("Carol", "6515559999", "101 Pine St")
        found = self.crm.find_customer_by_phone("(651) 555-9999")
        assert found is not None
        assert found.name == "Carol"
