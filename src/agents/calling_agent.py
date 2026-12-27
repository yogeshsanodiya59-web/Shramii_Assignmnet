from __future__ import annotations

import re
from typing import Any

from src.config import CALL_GREETING_MESSAGE

DNC_PATTERNS = (
    "do not call",
    "don't call",
    "dont call",
    "stop calling",
    "mat call karo",
    "call mat karo",
    "dnc",
)


def _normalize_input(raw_input: str) -> str:
    text = (raw_input or "").strip().lower()
    if not text:
        return "no_answer"
    if any(pattern in text for pattern in DNC_PATTERNS):
        return "dnc"
    if text in {"no_answer", "no answer", "missed", "unanswered"}:
        return "no_answer"
    if text in {"1", "press 1", "confirm", "yes"}:
        return "press_1"
    if text in {"2", "press 2", "cancel"}:
        return "press_2"
    if text in {"3", "press 3", "reschedule"}:
        return "press_3"
    if re.fullmatch(r"\d+", text):
        return "invalid"
    # Allow direct free-text follow-ups on an existing confirmed/rescheduling visit.
    return "free_text"


def run_calling_agent(state: dict[str, Any]) -> dict[str, Any]:
    """Agent 1: Simulates IVR call handling and routes customer responses."""
    transcript = list(state.get("transcript", []))
    raw_input = str(state.get("call_response", "")).strip()
    dnc_existing = bool(state.get("dnc_status", False))

    if dnc_existing:
        reply = "Call blocked: this customer is marked Do Not Call (DNC)."
        transcript.append({"speaker": "system", "message": reply})
        return {
            "call_action": "dnc",
            "call_status": "dnc_blocked",
            "agent_reply": reply,
            "decision": "dnc_blocked",
            "decision_reason": "Customer has active DNC status; outbound call blocked.",
            "transcript": transcript,
        }

    if not transcript:
        transcript.append({"speaker": "calling_agent", "message": CALL_GREETING_MESSAGE})

    transcript.append({"speaker": "customer", "message": raw_input or "[No Answer]"})
    action = _normalize_input(raw_input)

    if action == "dnc":
        reply = "Understood. We have added you to our Do Not Call list and will not call you again."
        status = "dnc_blocked"
        reason = "Customer requested Do Not Call; persisted DNC status and blocked future calls."
    elif action == "press_1":
        reply = (
            "Thank you for confirming your visit for tomorrow. "
            "Please share your appliance problem, nearby address landmark, and preferred time slot "
            "(09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00)."
        )
        status = "confirmed"
        reason = "Customer pressed 1 to confirm; forwarded to Detail Agent."
    elif action == "press_2":
        reply = "Your booking has been cancelled and the technician slot has been released."
        status = "cancelled"
        reason = "Customer pressed 2 to cancel; forwarded to Decision Agent to release slot."
    elif action == "press_3":
        reply = (
            "Sure, let's reschedule your visit. "
            "Please tell us your preferred time slot (09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00), "
            "appliance issue, and address landmark."
        )
        status = "reschedule_requested"
        reason = "Customer pressed 3 to reschedule; forwarded to Detail Agent."
    elif action == "no_answer":
        reply = "No answer recorded. Visit marked as pending for follow-up."
        status = "pending_no_answer"
        reason = "Customer did not answer the simulated call; marked pending."
    elif action == "free_text":
        # Customer sent a Hindi/English/Hinglish follow-up directly to the Detail Agent.
        reply = "Forwarding customer message to Detail Agent."
        status = state.get("call_status") or "confirmed"
        reason = "Follow-up free-text received; forwarded to Detail Agent."
    else:
        reply = (
            f"'{raw_input}' is not a valid option. "
            "Please press 1 to confirm, 2 to cancel, or 3 to reschedule."
        )
        status = "pending_retry"
        reason = f"Invalid keypad input '{raw_input}'; requested retry."

    transcript.append({"speaker": "calling_agent", "message": reply})

    return {
        "call_action": action,
        "call_status": status,
        "agent_reply": reply,
        "decision_reason": reason,
        "transcript": transcript,
    }
