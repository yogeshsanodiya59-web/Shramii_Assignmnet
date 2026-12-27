from __future__ import annotations

from typing import Any, Optional, TypedDict


class ShramiiGraphState(TypedDict, total=False):
    # Core identifiers & booking metadata
    customer_id: str
    booking_id: str
    customer_name: str
    appliance: str
    reported_issue: Optional[str]
    landmark: Optional[str]
    visit_date: str
    scheduled_slot: str
    dnc_status: bool

    # Inputs for current turn
    call_response: str
    detail_message: Optional[str]

    # Operational context injected from PostgreSQL
    technicians: list[dict[str, Any]]
    occupied_slots: list[dict[str, Any]]
    waiting_list: list[dict[str, Any]]

    # Calling Agent outputs
    call_action: str
    call_status: str

    # Conversation & Detail Agent outputs
    transcript: list[dict[str, str]]
    extracted_details: dict[str, Any]
    missing_fields: list[str]
    preferred_slot: Optional[str]
    rag_result: Optional[dict[str, Any]]

    # Decision Agent outputs
    assigned_technician_id: Optional[str]
    assigned_technician_name: Optional[str]
    assigned_slot: Optional[str]
    offered_alternatives: list[dict[str, str]]
    waitlist_fill: Optional[dict[str, str]]
    decision: str
    decision_reason: str

    # Human handoff & replies
    needs_human: bool
    escalation_reason: Optional[str]
    agent_reply: str
    error: Optional[str]
    executed_nodes: list[str]
