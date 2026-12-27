"""Tests covering all 8 mandatory Shramii scenarios plus data artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from database.seed_data import TECHNICIANS, VISITS, WAITING_LIST
from src.agents.calling_agent import run_calling_agent
from src.agents.decision_agent import run_decision_agent
from src.agents.detail_agent import run_detail_agent
from src.models import RagAnswer, RepairDetails
from src.scheduling.scheduler import decide_assignment, find_waitlist_candidate


def _base_state(booking_id: str = "BK-1001", **overrides):
    state = {
        "customer_id": "CUST-001",
        "booking_id": booking_id,
        "customer_name": "Amit Sharma",
        "appliance": "AC",
        "reported_issue": "Not cooling properly",
        "landmark": "Near Hanuman Mandir",
        "visit_date": "2026-12-27",
        "scheduled_slot": "09:00-11:00",
        "dnc_status": False,
        "call_status": "scheduled",
        "technicians": TECHNICIANS,
        "occupied_slots": [],
        "waiting_list": WAITING_LIST,
        "transcript": [],
        "executed_nodes": [],
    }
    state.update(overrides)
    return state


def test_seed_data_counts():
    assert len(VISITS) == 10
    assert len(TECHNICIANS) == 3
    assert len(WAITING_LIST) == 4


def test_training_data_has_exactly_10_valid_jsonl_examples():
    path = Path(__file__).resolve().parent.parent / "training_data" / "examples.jsonl"
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 10
    for line in lines:
        obj = json.loads(line)
        assert "input" in obj and "output" in obj
        RepairDetails.model_validate(obj["output"])


def test_scenario_1_invalid_input_press_7():
    result = run_calling_agent(_base_state(call_response="7"))
    assert result["call_action"] == "invalid"
    assert result["call_status"] == "pending_retry"
    assert "1 to confirm" in result["agent_reply"]


def test_scenario_2_no_answer():
    result = run_calling_agent(_base_state(call_response="no_answer"))
    assert result["call_action"] == "no_answer"
    assert result["call_status"] == "pending_no_answer"


def test_scenario_3_confirm_then_not_home_reversal():
    mocked = RepairDetails(
        appliance="AC",
        problem="Not cooling properly",
        landmark="Near Hanuman Mandir",
        preferred_slot=None,
        language="English",
        urgency="normal",
        missing_fields=["preferred_slot"],
        needs_human=False,
        wants_to_cancel_or_reschedule=True,
    )
    with patch("src.agents.detail_agent._extract_details_with_llm", return_value=mocked):
        res = run_detail_agent(
            _base_state(
                call_status="confirmed",
                detail_message="I pressed 1 earlier, but I will not be home tomorrow.",
            )
        )
    assert res["call_status"] == "reschedule_requested"
    assert "reversed your earlier confirmation" in res["agent_reply"].lower()


def test_scenario_4_ambiguous_after_lunch():
    mocked = RepairDetails(
        appliance="AC",
        problem=None,
        landmark=None,
        preferred_slot=None,
        language="English",
        urgency="normal",
        missing_fields=["problem", "landmark", "preferred_slot"],
        needs_human=False,
        clarification_question="Please choose an exact slot: 14:00-16:00 or 16:00-18:00.",
    )
    with patch("src.agents.detail_agent._extract_details_with_llm", return_value=mocked):
        res = run_detail_agent(_base_state(detail_message="Come sometime after lunch, maybe"))
    assert res["preferred_slot"] is None
    assert "preferred_slot" in res["missing_fields"]
    decision = run_decision_agent({**_base_state(), **res})
    assert decision["decision"] == "clarification_needed"


def test_scenario_5_full_slot_offers_alternative():
    occupied = [
        {"technician_id": "TECH-01", "time_slot": "14:00-16:00", "booking_id": "BK-2001", "slot_status": "occupied"},
        {"technician_id": "TECH-02", "time_slot": "14:00-16:00", "booking_id": "BK-2002", "slot_status": "occupied"},
        {"technician_id": "TECH-03", "time_slot": "14:00-16:00", "booking_id": "BK-2003", "slot_status": "occupied"},
    ]
    decision = decide_assignment(
        booking_id="BK-1001",
        appliance="AC",
        requested_slot="14:00-16:00",
        technicians=TECHNICIANS,
        occupied_slots=occupied,
    )
    assert decision.decision == "alternative_offered"
    assert len(decision.offered_alternatives) >= 1
    assert all(alt["time_slot"] != "14:00-16:00" for alt in decision.offered_alternatives)


def test_scenario_6_burning_smell_immediate_escalation():
    # Even if the LLM is unavailable, the deterministic safety guardrail escalates immediately.
    with patch("src.agents.detail_agent._extract_details_with_llm", side_effect=RuntimeError("API down")):
        res = run_detail_agent(_base_state(detail_message="There is a burning smell from my AC!"))
    assert res["needs_human"] is True
    assert "burning" in res["escalation_reason"].lower() or "safety" in res["escalation_reason"].lower()
    decision = run_decision_agent({**_base_state(), **res})
    assert decision["decision"] == "escalated_human"


def test_scenario_7_unknown_price_rag_fallback_and_escalation():
    mocked_details = RepairDetails(
        appliance="AC",
        is_price_or_faq_question=True,
        language="English",
    )
    mocked_rag = RagAnswer(
        question="What is the price of commercial chiller compressor replacement?",
        answer="This price is not listed in our knowledge base. Escalating to a human supervisor.",
        found_in_kb=False,
        needs_human=True,
        sources=["price_list.md"],
        retrieved_chunks=["..."],
    )
    with (
        patch("src.agents.detail_agent._extract_details_with_llm", return_value=mocked_details),
        patch("src.agents.detail_agent.answer_from_knowledge_base", return_value=mocked_rag),
    ):
        res = run_detail_agent(
            _base_state(detail_message="What is the price of commercial chiller compressor replacement?")
        )
    assert res["needs_human"] is True
    assert res["rag_result"]["found_in_kb"] is False
    decision = run_decision_agent({**_base_state(), **res})
    assert decision["decision"] == "escalated_human"


def test_scenario_8_dnc_blocks_future_calls():
    first = run_calling_agent(_base_state(call_response="Do not call me again"))
    assert first["call_action"] == "dnc"
    assert first["call_status"] == "dnc_blocked"

    second = run_calling_agent(_base_state(call_response="1", dnc_status=True))
    assert second["call_action"] == "dnc"
    assert second["call_status"] == "dnc_blocked"
    assert "blocked" in second["agent_reply"].lower()


def test_waitlist_backfill_on_cancellation():
    rows = [{**w, "status": "waiting", "dnc_status": False} for w in WAITING_LIST]
    candidate = find_waitlist_candidate(rows, "09:00-11:00", TECHNICIANS[0])
    assert candidate is not None
    assert candidate["waitlist_id"] == "WL-01"
