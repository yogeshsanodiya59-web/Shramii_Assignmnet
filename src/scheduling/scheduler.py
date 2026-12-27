from __future__ import annotations

from typing import Any, Optional

from src.config import STANDARD_TIME_SLOTS
from src.models import SchedulingDecision


def _tech_supports_appliance(technician: dict[str, Any], appliance: str) -> bool:
    specialty = technician.get("specialty", "").lower()
    return appliance.lower() in specialty


def _occupied_set(occupied_slots: list[dict[str, Any]]) -> set[tuple[str, str]]:
    return {
        (row["technician_id"], row["time_slot"])
        for row in occupied_slots
        if row.get("slot_status", "occupied") == "occupied"
    }


def find_available_technician(
    technicians: list[dict[str, Any]],
    occupied_slots: list[dict[str, Any]],
    appliance: str,
    requested_slot: str,
    exclude_booking_id: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Return the best free technician for a slot, preferring specialty match."""
    busy = {
        (row["technician_id"], row["time_slot"])
        for row in occupied_slots
        if row.get("slot_status", "occupied") == "occupied"
        and (exclude_booking_id is None or row.get("booking_id") != exclude_booking_id)
    }

    candidates = [t for t in technicians if t.get("is_active", True) and (t["technician_id"], requested_slot) not in busy]
    if not candidates:
        return None

    # Deterministic priority: specialty match first, then lowest current workload, then technician_id.
    workload: dict[str, int] = {}
    for row in occupied_slots:
        if row.get("slot_status", "occupied") == "occupied" and row.get("booking_id") != exclude_booking_id:
            workload[row["technician_id"]] = workload.get(row["technician_id"], 0) + 1

    candidates.sort(
        key=lambda t: (
            0 if _tech_supports_appliance(t, appliance) else 1,
            workload.get(t["technician_id"], 0),
            t["technician_id"],
        )
    )
    return candidates[0]


def suggest_alternative_slots(
    technicians: list[dict[str, Any]],
    occupied_slots: list[dict[str, Any]],
    appliance: str,
    requested_slot: str,
    exclude_booking_id: Optional[str] = None,
) -> list[dict[str, str]]:
    """List free alternative slots when the requested slot is completely full."""
    alternatives: list[dict[str, str]] = []
    for slot in STANDARD_TIME_SLOTS:
        if slot == requested_slot:
            continue
        tech = find_available_technician(
            technicians,
            occupied_slots,
            appliance=appliance,
            requested_slot=slot,
            exclude_booking_id=exclude_booking_id,
        )
        if tech:
            alternatives.append(
                {
                    "time_slot": slot,
                    "technician_id": tech["technician_id"],
                    "technician_name": tech["full_name"],
                }
            )
    return alternatives


def find_waitlist_candidate(
    waiting_list: list[dict[str, Any]],
    released_slot: str,
    technician: dict[str, Any],
) -> Optional[dict[str, Any]]:
    """Pick the highest-priority eligible waiting-list customer for a released slot."""
    eligible = [
        w
        for w in waiting_list
        if w.get("status") == "waiting"
        and not w.get("dnc_status", False)
        and w.get("preferred_slot") == released_slot
    ]
    if not eligible:
        return None

    eligible.sort(
        key=lambda w: (
            0 if _tech_supports_appliance(technician, w.get("appliance", "")) else 1,
            int(w.get("priority", 5)),
            w.get("waitlist_id", ""),
        )
    )
    return eligible[0]


def decide_assignment(
    booking_id: str,
    appliance: str,
    requested_slot: str,
    technicians: list[dict[str, Any]],
    occupied_slots: list[dict[str, Any]],
    is_reschedule: bool = False,
) -> SchedulingDecision:
    """Pure deterministic decision for assigning a confirmed or rescheduled visit."""
    if requested_slot not in STANDARD_TIME_SLOTS:
        return SchedulingDecision(
            decision="clarification_needed",
            decision_reason=(
                f"Requested slot '{requested_slot}' is not a valid slot. "
                f"Choose one of {', '.join(STANDARD_TIME_SLOTS)}."
            ),
            needs_human=False,
        )

    tech = find_available_technician(
        technicians,
        occupied_slots,
        appliance=appliance,
        requested_slot=requested_slot,
        exclude_booking_id=booking_id,
    )
    if tech:
        action = "rescheduled" if is_reschedule else "assigned"
        specialty_note = "specialty match" if _tech_supports_appliance(tech, appliance) else "general availability"
        return SchedulingDecision(
            decision=action,
            decision_reason=(
                f"{action.capitalize()} {booking_id} ({appliance}) to {tech['full_name']} "
                f"for {requested_slot} based on {specialty_note} and open slot."
            ),
            assigned_technician_id=tech["technician_id"],
            assigned_technician_name=tech["full_name"],
            assigned_slot=requested_slot,
            needs_human=False,
        )

    alternatives = suggest_alternative_slots(
        technicians,
        occupied_slots,
        appliance=appliance,
        requested_slot=requested_slot,
        exclude_booking_id=booking_id,
    )
    if alternatives:
        alt_list = ", ".join(f"{a['time_slot']} ({a['technician_name']})" for a in alternatives[:2])
        return SchedulingDecision(
            decision="alternative_offered",
            decision_reason=(
                f"Requested slot {requested_slot} is full across all technicians; "
                f"offered alternatives: {alt_list}."
            ),
            offered_alternatives=alternatives,
            needs_human=False,
        )

    return SchedulingDecision(
        decision="escalated_human",
        decision_reason=f"No technician slots remain available for {booking_id}; escalated for manual scheduling.",
        needs_human=True,
        escalation_reason="All technician slots are occupied for tomorrow.",
    )
