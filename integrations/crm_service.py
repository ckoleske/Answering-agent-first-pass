"""
CRM Service — abstract interface + mock implementation.

Swap MockCRMService for a real integration (ServiceTitan, Housecall Pro,
Salesforce, etc.) by implementing the CRMService base class.
"""

from __future__ import annotations

import json
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional


# ── Data models ────────────────────────────────────────────────────────────────

@dataclass
class Customer:
    customer_id: str
    name: str
    phone: str
    address: str
    email: str = ""
    notes: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    service_count: int = 0


@dataclass
class ServiceTicket:
    ticket_id: str
    customer_id: str
    customer_name: str
    phone: str
    address: str
    issue_description: str
    urgency: str                  # "emergency" | "urgent" | "standard"
    status: str = "open"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    appointment_id: str = ""
    notes: str = ""


@dataclass
class CallLog:
    log_id: str
    call_sid: str
    caller_phone: str
    customer_name: str
    issue_summary: str
    resolution: str
    appointment_booked: bool
    follow_up_needed: bool
    notes: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


# ── Abstract interface ─────────────────────────────────────────────────────────

class CRMService(ABC):
    """Interface that any real CRM integration must implement."""

    @abstractmethod
    def find_customer_by_phone(self, phone: str) -> Optional[Customer]:
        """Return existing customer or None."""

    @abstractmethod
    def save_customer(
        self,
        name: str,
        phone: str,
        address: str,
        email: str = "",
        notes: str = "",
    ) -> Customer:
        """Create or update a customer record. Returns the saved Customer."""

    @abstractmethod
    def create_service_ticket(
        self,
        customer_id: str,
        customer_name: str,
        phone: str,
        address: str,
        issue_description: str,
        urgency: str,
        appointment_id: str = "",
        notes: str = "",
    ) -> ServiceTicket:
        """Create a new service ticket. Returns the created ServiceTicket."""

    @abstractmethod
    def log_call(
        self,
        call_sid: str,
        caller_phone: str,
        customer_name: str,
        issue_summary: str,
        resolution: str,
        appointment_booked: bool,
        follow_up_needed: bool = False,
        notes: str = "",
    ) -> CallLog:
        """Log a completed call. Returns the CallLog."""

    @abstractmethod
    def get_service_history(self, customer_id: str) -> list[ServiceTicket]:
        """Return past service tickets for a customer."""


# ── Mock implementation ────────────────────────────────────────────────────────

class MockCRMService(CRMService):
    """
    In-memory CRM for development and testing.

    Data is stored in memory and optionally persisted to a local JSON file
    between runs (set persist_path to a file path to enable).
    """

    def __init__(self, persist_path: Optional[str] = None):
        self._customers: dict[str, Customer] = {}   # customer_id → Customer
        self._phone_index: dict[str, str] = {}      # phone → customer_id
        self._tickets: dict[str, ServiceTicket] = {}
        self._call_logs: list[CallLog] = []
        self._persist_path = persist_path

        if persist_path:
            self._load(persist_path)

    # ── CRMService impl ────────────────────────────────────────────────────────

    def find_customer_by_phone(self, phone: str) -> Optional[Customer]:
        normalized = self._normalize_phone(phone)
        cid = self._phone_index.get(normalized)
        return self._customers.get(cid) if cid else None

    def save_customer(
        self,
        name: str,
        phone: str,
        address: str,
        email: str = "",
        notes: str = "",
    ) -> Customer:
        normalized = self._normalize_phone(phone)
        existing_id = self._phone_index.get(normalized)

        if existing_id and existing_id in self._customers:
            # Update existing record
            c = self._customers[existing_id]
            c.name = name
            c.address = address
            if email:
                c.email = email
            if notes:
                c.notes = notes
        else:
            # Create new record
            c = Customer(
                customer_id=f"CUST-{uuid.uuid4().hex[:8].upper()}",
                name=name,
                phone=normalized,
                address=address,
                email=email,
                notes=notes,
            )
            self._customers[c.customer_id] = c
            self._phone_index[normalized] = c.customer_id

        self._persist()
        return c

    def create_service_ticket(
        self,
        customer_id: str,
        customer_name: str,
        phone: str,
        address: str,
        issue_description: str,
        urgency: str,
        appointment_id: str = "",
        notes: str = "",
    ) -> ServiceTicket:
        ticket = ServiceTicket(
            ticket_id=f"TKT-{uuid.uuid4().hex[:8].upper()}",
            customer_id=customer_id,
            customer_name=customer_name,
            phone=self._normalize_phone(phone),
            address=address,
            issue_description=issue_description,
            urgency=urgency,
            appointment_id=appointment_id,
            notes=notes,
        )
        self._tickets[ticket.ticket_id] = ticket

        # Increment customer service count
        if customer_id in self._customers:
            self._customers[customer_id].service_count += 1

        self._persist()
        return ticket

    def log_call(
        self,
        call_sid: str,
        caller_phone: str,
        customer_name: str,
        issue_summary: str,
        resolution: str,
        appointment_booked: bool,
        follow_up_needed: bool = False,
        notes: str = "",
    ) -> CallLog:
        log = CallLog(
            log_id=f"LOG-{uuid.uuid4().hex[:8].upper()}",
            call_sid=call_sid,
            caller_phone=self._normalize_phone(caller_phone),
            customer_name=customer_name,
            issue_summary=issue_summary,
            resolution=resolution,
            appointment_booked=appointment_booked,
            follow_up_needed=follow_up_needed,
            notes=notes,
        )
        self._call_logs.append(log)
        self._persist()
        return log

    def get_service_history(self, customer_id: str) -> list[ServiceTicket]:
        return [t for t in self._tickets.values() if t.customer_id == customer_id]

    # ── Helpers ────────────────────────────────────────────────────────────────

    @staticmethod
    def _normalize_phone(phone: str) -> str:
        """Strip formatting; keep only digits and leading +."""
        digits = "".join(c for c in phone if c.isdigit())
        return f"+1{digits[-10:]}" if len(digits) >= 10 else phone

    def _persist(self) -> None:
        if not self._persist_path:
            return
        data = {
            "customers": {k: asdict(v) for k, v in self._customers.items()},
            "phone_index": self._phone_index,
            "tickets": {k: asdict(v) for k, v in self._tickets.items()},
            "call_logs": [asdict(l) for l in self._call_logs],
        }
        with open(self._persist_path, "w") as f:
            json.dump(data, f, indent=2)

    def _load(self, path: str) -> None:
        try:
            with open(path) as f:
                data = json.load(f)
            self._customers = {k: Customer(**v) for k, v in data.get("customers", {}).items()}
            self._phone_index = data.get("phone_index", {})
            self._tickets = {k: ServiceTicket(**v) for k, v in data.get("tickets", {}).items()}
            self._call_logs = [CallLog(**l) for l in data.get("call_logs", [])]
        except (FileNotFoundError, json.JSONDecodeError):
            pass  # Start fresh if no file or parse error

    def summary(self) -> str:
        return (
            f"CRM: {len(self._customers)} customers, "
            f"{len(self._tickets)} tickets, "
            f"{len(self._call_logs)} call logs"
        )
