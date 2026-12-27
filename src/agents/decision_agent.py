from __future__ import annotations

from typing import Any

from src.scheduling.scheduler import decide_assignment, find_waitlist_candidate


def run_decision_agent(state: dict[str, Any]) -> dict[str, Any]:
    """Agent 3: Executes deterministic scheduling decisions and builds one-line explanations."""
    transcript = list(state.get("transcript", []))
    booking_id = str(state["booking_id"])
    appliance = str(state.get("extracted_details", {}).get("appliance") or state.get("appliance") or "Appliance")
    call_action = state.get("call_action")
    call_status = state.get("call_status")
    technicians = state.get("technicians", [])
    occupied_slots = state.get("occupied_slots", [])
    waiting_list = state.get("waiting_list", [])

    # Safety-critical or KB-fallback escalations take highest priority.
    if state.get("needs_human"):
        reason = state.get("escalation_reason") or "Unclear or urgent case requires human intervention."
        return {
            "decision": "escalated_human",
            "decision_reason": f"Escalated {booking_id} to human supervisor: {reason}",
            "needs_human": True,
            "escalation_reason": reason,
            "transcript": transcript,
        }

    # Handle RAG answer that did NOT require escalation.
    if state.get("rag_result") and not state["rag_result"].get("needs_human"):
        return {
            "decision": "faq_answered",
            "decision_reason": f"Answered customer question for {booking_id} directly from local knowledge base.",
            "needs_human": False,
            "transcript": transcript,
        }

    # Handle cancellation + optional waitlist backfill.
    if call_action == "press_2" or call_status == "cancelled":
        released_slot = state.get("scheduled_slot")
        released_tech = None
        for row in occupied_slots:
            if row.get("booking_id") == booking_id:
                released_slot = row.get("time_slot")
                released_tech = next(
                    (t for t in technicians if t["technician_id"] == row["technician_id"]),
                    None,
                )
                break

        waitlist_fill = None
        reason = f"Cancelled {booking_id} and released slot {released_slot}."
        if released_slot and technicians:
            candidate_tech = released_tech or technicians[0]
            candidate_wl = find_waitlist_candidate(waiting_list, released_slot, candidate_tech)
            if candidate_wl:
                waitlist_fill = {
                    "waitlist_id": candidate_wl["waitlist_id"],
                    "customer_name": candidate_wl.get("customer_name", candidate_wl["customer_id"]),
                    "technician_id": candidate_tech["technician_id"],
                    "technician_name": candidate_tech["full_name"],
                    "time_slot": released_slot,
                }
                reason = (
                    f"Cancelled {booking_id} and released {released_slot}; "
                    f"matched waiting-list {candidate_wl['waitlist_id']} ({waitlist_fill['customer_name']}) "
                    f"with {candidate_tech['full_name']}."
                )

        return {
            "decision": "cancelled",
            "decision_reason": reason,
            "waitlist_fill": waitlist_fill,
            "needs_human": False,
            "transcript": transcript,
        }

    # Missing/ambiguous preferred slot -> stay in clarification state without assigning.
    preferred_slot = state.get("preferred_slot")
    if not preferred_slot:
        reason = (
            f"Waiting for customer to clarify a valid time slot for {booking_id}."
            if state.get("extracted_details")
            else state.get("decision_reason") or f"Awaiting details for {booking_id}."
        )
        return {
            "decision": "clarification_needed",
            "decision_reason": reason,
            "needs_human": False,
            "transcript": transcript,
        }

    # Deterministic assignment / reschedule check.
    is_reschedule = call_status == "reschedule_requested" or call_action == "press_3"
    result = decide_assignment(
        booking_id=booking_id,
        appliance=appliance,
        requested_slot=preferred_slot,
        technicians=technicians,
        occupied_slots=occupied_slots,
        is_reschedule=is_reschedule,
    )

    if result.decision == "alternative_offered":
        alt_text = ", ".join(f"{a['time_slot']} ({a['technician_name']})" for a in result.offered_alternatives[:2])
        reply = (
            f"Sorry, {preferred_slot} is fully booked across all technicians. "
            f"Available alternatives for tomorrow: {alt_text}. Which slot would you prefer?"
        )
        transcript.append({"speaker": "decision_agent", "message": reply})
    elif result.decision in {"assigned", "rescheduled"}:
        reply = (
            f"Confirmed! {result.assigned_technician_name} is assigned for your "
            f"{appliance} visit tomorrow at {result.assigned_slot}."
        )
        transcript.append({"speaker": "decision_agent", "message": reply})
    else:
        reply = state.get("agent_reply") or result.decision_reason

    return {
        "decision": result.decision,
        "decision_reason": result.decision_reason,
        "assigned_technician_id": result.assigned_technician_id,
        "assigned_technician_name": result.assigned_technician_name,
        "assigned_slot": result.assigned_slot,
        "offered_alternatives": result.offered_alternatives,
        "needs_human": result.needs_human,
        "escalation_reason": result.escalation_reason,
        "agent_reply": reply,
        "transcript": transcript,
    }
