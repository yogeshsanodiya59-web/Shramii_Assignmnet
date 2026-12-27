from __future__ import annotations

from typing import Any

from src.config import STANDARD_TIME_SLOTS, get_chat_llm
from src.models import RepairDetails
from src.rag.knowledge_base import answer_from_knowledge_base

SAFETY_KEYWORDS = (
    "burning smell",
    "burn smell",
    "smoke",
    "spark",
    "electric shock",
    "shock",
    "gas leak",
    "short circuit",
    "jalne ki",
    "dhua",
    "sparks",
    "fire",
    "जलने",
    "धुआं",
    "करंट",
    "स्पार्क",
)

REVERSAL_KEYWORDS = (
    "not be home",
    "won't be home",
    "wont be home",
    "not at home",
    "not available",
    "out of town",
    "ghar par nahi",
    "ghar pe nahi",
    "nahi rahunga",
    "nahi rahungi",
    "reschedule",
    "cancel my",
    "घर पर नहीं",
)


def detect_safety_risk(text: str) -> bool:
    lower = text.lower()
    return any(keyword in lower for keyword in SAFETY_KEYWORDS)


def detect_reversal(text: str) -> bool:
    lower = text.lower()
    return any(keyword in lower for keyword in REVERSAL_KEYWORDS)


def _extract_details_with_llm(customer_message: str, known_context: dict[str, Any]) -> RepairDetails:
    llm = get_chat_llm(temperature=0.0).with_structured_output(RepairDetails)
    system_prompt = (
        "You are Shramii's Detail Agent for an Indian home appliance repair company. "
        "Extract structured repair details from Hindi, English, or Hinglish customer text.\n\n"
        "Strict rules:\n"
        "1. NEVER invent missing information. Leave fields null if not clearly stated.\n"
        f"2. Map preferred_slot ONLY to one of: {', '.join(STANDARD_TIME_SLOTS)}. "
        "If the customer says something vague like 'after lunch', 'maybe evening', or 'sometime tomorrow', "
        "leave preferred_slot=null and add 'preferred_slot' to missing_fields.\n"
        "3. Detect safety-critical issues (burning smell, smoke, sparks, electric shock, gas leak) and set "
        "urgency='critical' and needs_human=true.\n"
        "4. If the customer previously confirmed but now says they won't be home or wants another time, "
        "set wants_to_cancel_or_reschedule=true.\n"
        "5. If the customer asks a repair price, warranty, or service policy question, set is_price_or_faq_question=true.\n"
        "6. Populate missing_fields with any of ['appliance', 'problem', 'landmark', 'preferred_slot'] still missing "
        "after combining with the known booking context, and craft one short clarification_question."
    )
    user_prompt = (
        f"Known booking context:\n"
        f"- Appliance: {known_context.get('appliance')}\n"
        f"- Existing reported issue: {known_context.get('reported_issue')}\n"
        f"- Existing landmark: {known_context.get('landmark')}\n"
        f"- Current call status: {known_context.get('call_status')}\n\n"
        f"Customer message:\n{customer_message}"
    )
    return llm.invoke(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
    )


def run_detail_agent(state: dict[str, Any]) -> dict[str, Any]:
    """Agent 2: Extracts structured details, handles clarifications, safety risks, reversals, and RAG QA."""
    transcript = list(state.get("transcript", []))
    customer_message = str(state.get("detail_message") or state.get("call_response") or "").strip()

    # No free-text details supplied yet (e.g., immediately after pressing 1 or 3).
    if not customer_message or customer_message.lower() in {"1", "3", "press 1", "press 3"}:
        return {
            "missing_fields": ["problem", "landmark", "preferred_slot"],
            "agent_reply": state.get("agent_reply")
            or "Please share your appliance problem, nearby landmark, and preferred time slot.",
        }

    if state.get("detail_message"):
        transcript.append({"speaker": "customer", "message": customer_message})

    safety_risk = detect_safety_risk(customer_message)
    reversal_detected = detect_reversal(customer_message)

    try:
        extracted = _extract_details_with_llm(customer_message, state)
    except Exception as exc:
        # Surface LLM/API failures explicitly and escalate safely when critical.
        if safety_risk:
            reply = (
                "SAFETY ALERT: Please turn off the appliance and main power switch immediately. "
                "Your case has been escalated to a human supervisor right away."
            )
            transcript.append({"speaker": "detail_agent", "message": reply})
            return {
                "extracted_details": {
                    "appliance": state.get("appliance"),
                    "problem": customer_message,
                    "landmark": state.get("landmark"),
                    "preferred_slot": None,
                    "language": "Unknown",
                    "urgency": "critical",
                    "missing_fields": [],
                    "needs_human": True,
                },
                "needs_human": True,
                "escalation_reason": "Safety-critical issue reported (possible burning/smoke/shock/gas leak).",
                "agent_reply": reply,
                "error": f"LLM extraction unavailable ({exc}); deterministic safety guardrail escalated the case.",
                "transcript": transcript,
            }
        raise

    # Enforce deterministic safety & reversal guardrails so LLM can never miss them.
    if safety_risk:
        extracted.urgency = "critical"
        extracted.needs_human = True
        extracted.summary_note = "Safety-critical keyword detected; immediate human escalation triggered."

    if reversal_detected:
        extracted.wants_to_cancel_or_reschedule = True

    extracted_dict = extracted.model_dump()

    # Handle price / FAQ questions via RAG strictly grounded in local docs.
    if extracted.is_price_or_faq_question and not safety_risk:
        rag_result = answer_from_knowledge_base(customer_message)
        transcript.append({"speaker": "detail_agent", "message": rag_result.answer})
        return {
            "extracted_details": extracted_dict,
            "rag_result": rag_result.model_dump(),
            "needs_human": rag_result.needs_human,
            "escalation_reason": (
                "Requested repair price/policy is not listed in the local knowledge base."
                if rag_result.needs_human
                else None
            ),
            "agent_reply": rag_result.answer,
            "missing_fields": extracted.missing_fields,
            "transcript": transcript,
        }

    if safety_risk:
        reply = (
            "Safety Alert: Please switch off the appliance and main power immediately and do not use it. "
            "I am escalating this to our human operations supervisor right away."
        )
        transcript.append({"speaker": "detail_agent", "message": reply})
        return {
            "extracted_details": extracted_dict,
            "needs_human": True,
            "escalation_reason": f"Safety-critical report: {extracted.problem or customer_message}",
            "preferred_slot": extracted.preferred_slot or state.get("preferred_slot"),
            "missing_fields": extracted.missing_fields,
            "agent_reply": reply,
            "transcript": transcript,
        }

    new_call_status = state.get("call_status", "confirmed")
    if extracted.wants_to_cancel_or_reschedule:
        new_call_status = "reschedule_requested"

    if not extracted.preferred_slot:
        clarification = extracted.clarification_question or (
            "Could you please confirm a specific time slot tomorrow: "
            f"{', '.join(STANDARD_TIME_SLOTS)}?"
        )
        if extracted.wants_to_cancel_or_reschedule:
            clarification = (
                "No problem — I have reversed your earlier confirmation and marked your visit for rescheduling. "
                f"Which time slot works best for you ({', '.join(STANDARD_TIME_SLOTS)})?"
            )
        transcript.append({"speaker": "detail_agent", "message": clarification})
        return {
            "extracted_details": extracted_dict,
            "call_status": new_call_status,
            "preferred_slot": None,
            "missing_fields": list(dict.fromkeys([*extracted.missing_fields, "preferred_slot"])),
            "needs_human": False,
            "agent_reply": clarification,
            "transcript": transcript,
        }

    reply = (
        f"Got it! Details recorded for {extracted.appliance or state.get('appliance')} "
        f"(preferred slot: {extracted.preferred_slot}). Checking technician availability now."
    )
    transcript.append({"speaker": "detail_agent", "message": reply})
    return {
        "extracted_details": extracted_dict,
        "call_status": new_call_status,
        "preferred_slot": extracted.preferred_slot,
        "missing_fields": extracted.missing_fields,
        "needs_human": extracted.needs_human,
        "escalation_reason": extracted.summary_note if extracted.needs_human else None,
        "agent_reply": reply,
        "transcript": transcript,
    }
