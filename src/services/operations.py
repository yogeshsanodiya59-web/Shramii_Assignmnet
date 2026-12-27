from __future__ import annotations

import hashlib
from typing import Any, Optional

from src.config import get_active_llm_label, get_settings, is_langsmith_enabled, is_llm_configured
from src.db.mongo import MongoError, MongoRepository
from src.db.postgres import DatabaseError, PostgresRepository
from src.graph.state import ShramiiGraphState
from src.graph.workflow import run_workflow
from src.rag.knowledge_base import answer_from_knowledge_base, load_raw_knowledge_documents


class OperationsService:
    """Single modular entry point used by the Streamlit dashboard and tests."""

    def __init__(
        self,
        pg: Optional[PostgresRepository] = None,
        mongo: Optional[MongoRepository] = None,
    ):
        self.settings = get_settings()
        self.pg = pg or PostgresRepository()
        self.mongo = mongo or MongoRepository()

    def system_status(self) -> dict[str, Any]:
        pg_ok, pg_msg = self.pg.health_check()
        mongo_ok, mongo_msg = self.mongo.health_check()
        return {
            "postgres": {"ok": pg_ok, "message": pg_msg},
            "mongo": {"ok": mongo_ok, "message": mongo_msg},
            "llm": {
                "ok": is_llm_configured(),
                "message": (
                    f"Configured ({get_active_llm_label()})"
                    if is_llm_configured()
                    else "GOOGLE_API_KEY (or OPENAI_API_KEY) not configured in .env"
                ),
            },
            "langsmith": {
                "ok": is_langsmith_enabled(),
                "message": (
                    f"Tracing active (project: {self.settings.langsmith_project})"
                    if is_langsmith_enabled()
                    else "LANGSMITH_API_KEY not configured or tracing disabled"
                ),
            },
        }

    def initialize_databases(self, force_reset: bool = False) -> dict[str, Any]:
        self.pg.init_schema()
        seeded = self.pg.seed_sample_data(force_reset=force_reset)
        return {"seeded": seeded, "service_date": self.settings.service_date}

    def _build_idempotency_key(self, booking_id: str, call_response: str, detail_message: Optional[str]) -> str:
        payload = f"{booking_id}|{call_response.strip()}|{(detail_message or '').strip()}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]

    def process_customer_interaction(
        self,
        booking_id: str,
        call_response: str,
        detail_message: Optional[str] = None,
        allow_duplicate: bool = True,
    ) -> dict[str, Any]:
        """Run the full LangGraph multi-agent workflow and persist outputs to PostgreSQL & MongoDB."""
        visit = self.pg.get_visit(booking_id)
        if not visit:
            raise DatabaseError(f"Booking '{booking_id}' not found in PostgreSQL.")

        technicians = self.pg.list_technicians()
        occupied_slots = self.pg.list_occupied_slots(visit["visit_date"])
        waiting_list = self.pg.list_waiting_list(status="waiting")

        initial_state: ShramiiGraphState = {
            "customer_id": visit["customer_id"],
            "booking_id": visit["booking_id"],
            "customer_name": visit["customer_name"],
            "appliance": visit["appliance"],
            "reported_issue": visit.get("reported_issue"),
            "landmark": visit.get("landmark"),
            "visit_date": visit["visit_date"],
            "scheduled_slot": visit["scheduled_slot"],
            "dnc_status": bool(visit.get("dnc_status", False)),
            "call_response": call_response,
            "detail_message": detail_message,
            "call_status": visit["status"],
            "technicians": technicians,
            "occupied_slots": occupied_slots,
            "waiting_list": waiting_list,
            "transcript": [],
            "executed_nodes": [],
        }

        final_state, run_id = run_workflow(
            initial_state,
            run_name=f"shramii-{booking_id}-{call_response[:16].strip() or 'no_answer'}",
            tags=["shramii", booking_id],
        )

        # Persist operational state updates in PostgreSQL.
        decision = final_state.get("decision", "pending_retry")
        decision_reason = final_state.get("decision_reason", "Processed customer response.")
        extracted = final_state.get("extracted_details") or {}
        call_action = final_state.get("call_action", "invalid")

        response_type_map = {
            "press_1": "confirmed",
            "press_2": "cancelled",
            "press_3": "reschedule",
            "invalid": "invalid",
            "no_answer": "no_answer",
            "dnc": "dnc",
            "free_text": "detail_followup",
        }
        idem_key = (
            None
            if allow_duplicate
            else self._build_idempotency_key(booking_id, call_response, detail_message)
        )
        self.pg.record_call_response(
            booking_id=booking_id,
            customer_id=visit["customer_id"],
            raw_input=detail_message or call_response or "[no_answer]",
            response_type=response_type_map.get(call_action, "detail_followup"),
            agent_reply=final_state.get("agent_reply", ""),
            idempotency_key=idem_key,
        )

        if decision == "dnc_blocked":
            if not visit.get("dnc_status"):
                self.pg.mark_dnc(visit["customer_id"], booking_id, decision_reason)
        elif decision == "cancelled":
            released = self.pg.cancel_and_release_slot(booking_id, decision_reason)
            waitlist_fill = final_state.get("waitlist_fill")
            if waitlist_fill:
                slot_to_fill = released["time_slot"] if released else waitlist_fill["time_slot"]
                tech_id = released["technician_id"] if released else waitlist_fill["technician_id"]
                self.pg.promote_waitlist_entry(
                    waitlist_id=waitlist_fill["waitlist_id"],
                    technician_id=tech_id,
                    visit_date=visit["visit_date"],
                    time_slot=slot_to_fill,
                    decision_reason=(
                        f"Promoted from waiting list {waitlist_fill['waitlist_id']} "
                        f"to fill slot released by {booking_id}."
                    ),
                )
        elif decision in {"assigned", "rescheduled"}:
            self.pg.assign_technician_slot(
                booking_id=booking_id,
                technician_id=final_state["assigned_technician_id"],
                visit_date=visit["visit_date"],
                time_slot=final_state["assigned_slot"],
                decision_reason=decision_reason,
            )
            self.pg.update_visit_status(
                booking_id=booking_id,
                status="assigned",
                decision_reason=decision_reason,
                preferred_slot=final_state.get("assigned_slot"),
                reported_issue=extracted.get("problem"),
                landmark=extracted.get("landmark"),
                customer_id=visit["customer_id"],
                assigned_technician_id=final_state["assigned_technician_id"],
            )
        elif decision == "escalated_human":
            self.pg.update_visit_status(
                booking_id=booking_id,
                status="escalated_human",
                decision_reason=decision_reason,
                reported_issue=extracted.get("problem"),
                landmark=extracted.get("landmark"),
                customer_id=visit["customer_id"],
            )
        elif decision in {"pending_no_answer", "pending_retry"}:
            self.pg.update_visit_status(
                booking_id=booking_id,
                status=decision,
                decision_reason=decision_reason,
            )
        else:
            # clarification_needed / alternative_offered / faq_answered
            self.pg.update_visit_status(
                booking_id=booking_id,
                status=final_state.get("call_status") or visit["status"],
                decision_reason=decision_reason,
                preferred_slot=final_state.get("preferred_slot"),
                reported_issue=extracted.get("problem"),
                landmark=extracted.get("landmark"),
                customer_id=visit["customer_id"],
            )

        # Persist unstructured logs, transcripts, JSON & escalations in MongoDB.
        mongo_warning: Optional[str] = None
        try:
            self.mongo.save_transcript(
                booking_id=booking_id,
                customer_id=visit["customer_id"],
                transcript=final_state.get("transcript", []),
                call_status=final_state.get("call_status", visit["status"]),
                langsmith_run_id=run_id if is_langsmith_enabled() else None,
            )
            if extracted:
                self.mongo.save_extracted_details(
                    booking_id=booking_id,
                    customer_id=visit["customer_id"],
                    raw_message=detail_message or call_response,
                    extracted_json=extracted,
                    langsmith_run_id=run_id if is_langsmith_enabled() else None,
                )
            self.mongo.save_decision_log(
                booking_id=booking_id,
                customer_id=visit["customer_id"],
                agent_name=" -> ".join(final_state.get("executed_nodes", [])),
                decision=decision,
                decision_reason=decision_reason,
                status="warning" if final_state.get("error") else "ok",
                metadata={
                    "offered_alternatives": final_state.get("offered_alternatives", []),
                    "waitlist_fill": final_state.get("waitlist_fill"),
                },
                langsmith_run_id=run_id if is_langsmith_enabled() else None,
                error=final_state.get("error"),
            )
            if final_state.get("needs_human"):
                severity = "critical" if extracted.get("urgency") == "critical" else "high"
                self.mongo.save_human_escalation(
                    booking_id=booking_id,
                    customer_id=visit["customer_id"],
                    reason=final_state.get("escalation_reason") or decision_reason,
                    severity=severity,
                    transcript=final_state.get("transcript", []),
                    extracted_json=extracted,
                    langsmith_run_id=run_id if is_langsmith_enabled() else None,
                )
        except MongoError as exc:
            mongo_warning = str(exc)

        return {
            **dict(final_state),
            "langsmith_run_id": run_id if is_langsmith_enabled() else None,
            "mongo_warning": mongo_warning,
        }

    def query_knowledge_base(self, question: str) -> dict[str, Any]:
        rag = answer_from_knowledge_base(question)
        return rag.model_dump()

    def get_knowledge_base_documents(self) -> list[dict[str, str]]:
        return load_raw_knowledge_documents(self.settings.knowledge_base_dir)
