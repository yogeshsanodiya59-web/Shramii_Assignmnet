from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

LanguageType = Literal["English", "Hindi", "Hinglish", "Unknown"]
UrgencyType = Literal["normal", "urgent", "critical"]
CallActionType = Literal[
    "press_1",
    "press_2",
    "press_3",
    "invalid",
    "no_answer",
    "dnc",
]


class RepairDetails(BaseModel):
    """Structured repair details extracted from Hindi, English, or Hinglish responses."""

    appliance: Optional[str] = Field(
        default=None,
        description="Appliance type such as AC, Washing Machine, Refrigerator, Microwave, Geyser, RO Purifier. Null if not stated.",
    )
    problem: Optional[str] = Field(
        default=None,
        description="Reported issue in concise English. Null if not stated.",
    )
    landmark: Optional[str] = Field(
        default=None,
        description="Nearby address landmark provided by the customer. Null if not stated.",
    )
    preferred_slot: Optional[str] = Field(
        default=None,
        description=(
            "Exact preferred time slot ONLY if unambiguous and mapped to one of "
            "'09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00'. "
            "Leave null for vague phrases like 'after lunch', 'sometime tomorrow', or 'maybe evening'."
        ),
    )
    language: LanguageType = Field(
        default="Unknown",
        description="Detected customer language: English, Hindi, Hinglish, or Unknown.",
    )
    urgency: UrgencyType = Field(
        default="normal",
        description="Urgency level. Use 'critical' for burning smell, smoke, sparks, electric shock, or gas leak.",
    )
    missing_fields: list[str] = Field(
        default_factory=list,
        description="Subset of ['appliance', 'problem', 'landmark', 'preferred_slot'] that are missing or ambiguous.",
    )
    needs_human: bool = Field(
        default=False,
        description="True when safety-critical, ambiguous after clarification, or customer requests an unknown price/policy.",
    )
    wants_to_cancel_or_reschedule: bool = Field(
        default=False,
        description="True if customer says they will not be home, wants to cancel, or wants to reschedule.",
    )
    is_price_or_faq_question: bool = Field(
        default=False,
        description="True if the message asks a service policy, FAQ, warranty, or repair pricing question.",
    )
    clarification_question: Optional[str] = Field(
        default=None,
        description="Short, polite question asking only for the missing or ambiguous fields.",
    )
    summary_note: Optional[str] = Field(
        default=None,
        description="Brief operational note summarizing any edge case such as safety risk or reversal.",
    )


class RagAnswer(BaseModel):
    """Grounded answer produced from the local FAQ and price list."""

    question: str
    answer: str
    found_in_kb: bool
    needs_human: bool
    sources: list[str] = Field(default_factory=list)
    retrieved_chunks: list[str] = Field(default_factory=list)


class SchedulingDecision(BaseModel):
    """Deterministic scheduling decision produced by the Decision Agent."""

    decision: Literal[
        "assigned",
        "cancelled",
        "rescheduled",
        "reschedule_needed",
        "waitlist_filled",
        "alternative_offered",
        "pending_retry",
        "pending_no_answer",
        "dnc_blocked",
        "escalated_human",
        "clarification_needed",
        "faq_answered",
    ]
    decision_reason: str
    assigned_technician_id: Optional[str] = None
    assigned_technician_name: Optional[str] = None
    assigned_slot: Optional[str] = None
    offered_alternatives: list[dict[str, str]] = Field(default_factory=list)
    waitlist_fill: Optional[dict[str, str]] = None
    needs_human: bool = False
    escalation_reason: Optional[str] = None
