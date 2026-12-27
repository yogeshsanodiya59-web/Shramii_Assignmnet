from __future__ import annotations

import json
import pandas as pd
import streamlit as st

from src.config import STANDARD_TIME_SLOTS, get_settings
from src.db.mongo import MongoError
from src.db.postgres import DatabaseError
from src.services.operations import OperationsService

st.set_page_config(
    page_title="Shramii Repair Operations",
    page_icon="🛠️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle enterprise SaaS styling (neutral surface, crisp borders, indigo accent).
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; max-width: 1280px; }
    .shramii-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 1rem 1.15rem;
        margin-bottom: 0.75rem;
    }
    .shramii-kpi-label {
        font-size: 0.78rem;
        font-weight: 600;
        color: #64748b;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        margin-bottom: 0.2rem;
    }
    .shramii-kpi-value {
        font-size: 1.65rem;
        font-weight: 700;
        color: #0f172a;
        line-height: 1.2;
    }
    .shramii-kpi-sub {
        font-size: 0.78rem;
        color: #64748b;
        margin-top: 0.2rem;
    }
    .badge {
        display: inline-block;
        padding: 0.16rem 0.5rem;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 600;
        border: 1px solid transparent;
    }
    .badge-ok { background: #ecfdf5; color: #065f46; border-color: #a7f3d0; }
    .badge-warn { background: #fffbeb; color: #92400e; border-color: #fde68a; }
    .badge-err { background: #fef2f2; color: #991b1b; border-color: #fecaca; }
    .badge-info { background: #eef2ff; color: #3730a3; border-color: #c7d2fe; }
    .badge-muted { background: #f1f5f9; color: #475569; border-color: #cbd5e1; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _service() -> OperationsService:
    return OperationsService()


def _kpi_card(label: str, value: str | int, subtitle: str = "") -> None:
    st.markdown(
        f"""
        <div class="shramii-card">
            <div class="shramii-kpi-label">{label}</div>
            <div class="shramii-kpi-value">{value}</div>
            <div class="shramii-kpi-sub">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _status_badge(status: str) -> str:
    if status in {"assigned", "confirmed", "Connected", "ok"}:
        cls = "badge-ok"
    elif status in {"cancelled", "escalated_human", "dnc_blocked", "critical"}:
        cls = "badge-err"
    elif status in {"pending_no_answer", "pending_retry", "reschedule_requested", "warning"}:
        cls = "badge-warn"
    elif status in {"scheduled"}:
        cls = "badge-info"
    else:
        cls = "badge-muted"
    return f'<span class="badge {cls}">{status}</span>'


def _render_sidebar(service: OperationsService) -> str:
    settings = get_settings()
    st.sidebar.title("Shramii Ops")
    st.sidebar.caption(f"Service Date: **{settings.service_date}**")

    section = st.sidebar.radio(
        "Navigation",
        [
            "Overview",
            "Customer Call Simulator",
            "Customer Details",
            "Technician Schedule",
            "Human Escalation",
            "Knowledge Base",
            "Execution Logs",
        ],
        label_visibility="collapsed",
    )

    st.sidebar.divider()
    st.sidebar.subheader("System Status")
    status = service.system_status()
    for key, label in [
        ("postgres", "PostgreSQL"),
        ("mongo", "MongoDB"),
        ("llm", "LLM"),
        ("langsmith", "LangSmith"),
    ]:
        ok = status[key]["ok"]
        dot = "🟢" if ok else "🔴"
        st.sidebar.markdown(f"{dot} **{label}**")
        st.sidebar.caption(status[key]["message"])

    st.sidebar.divider()
    col1, col2 = st.sidebar.columns(2)
    with col1:
        if st.button("Init / Seed DB", use_container_width=True):
            try:
                res = service.initialize_databases(force_reset=False)
                st.sidebar.success(f"Seeded {res['seeded']['visits']} visits.")
                st.rerun()
            except DatabaseError as exc:
                st.sidebar.error(str(exc))
    with col2:
        if st.button("Reset Demo", use_container_width=True):
            try:
                service.initialize_databases(force_reset=True)
                st.sidebar.success("Demo data reset.")
                st.rerun()
            except DatabaseError as exc:
                st.sidebar.error(str(exc))

    return section


def _render_overview(service: OperationsService) -> None:
    st.header("Operations Overview")
    st.caption("Live metrics queried directly from PostgreSQL and MongoDB.")

    try:
        metrics = service.pg.get_dashboard_metrics()
        visits = service.pg.list_visits()
        waitlist = service.pg.list_waiting_list()
    except DatabaseError as exc:
        st.error(f"PostgreSQL is not reachable. Start PostgreSQL and click 'Init / Seed DB'. Details: {exc}")
        return

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c1:
        _kpi_card("Total Bookings", metrics["total_bookings"], "Scheduled for tomorrow")
    with c2:
        _kpi_card("Confirmed / Assigned", metrics["confirmed"], "Active visits")
    with c3:
        _kpi_card("Cancelled", metrics["cancelled"], "Slots released")
    with c4:
        _kpi_card("Pending", metrics["pending"], "Awaiting reply/slot")
    with c5:
        _kpi_card("Human Escalations", metrics["escalated"], "Urgent or unclear")
    with c6:
        _kpi_card(
            "Tech Availability",
            f"{metrics['available_slots']}/{metrics['total_slots']}",
            f"{metrics['occupied_slots']} slots occupied",
        )

    st.subheader("Scheduled Visits")
    if visits:
        df = pd.DataFrame(visits)[
            [
                "booking_id",
                "customer_name",
                "appliance",
                "scheduled_slot",
                "status",
                "assigned_technician_name",
                "dnc_status",
                "decision_reason",
            ]
        ]
        st.dataframe(df, use_container_width=True, hide_index=True)

    st.subheader("Waiting List")
    if waitlist:
        wl_df = pd.DataFrame(waitlist)[
            [
                "waitlist_id",
                "customer_name",
                "appliance",
                "reported_issue",
                "preferred_slot",
                "priority",
                "status",
                "promoted_booking_id",
            ]
        ]
        st.dataframe(wl_df, use_container_width=True, hide_index=True)


def _render_call_simulator(service: OperationsService) -> None:
    st.header("Customer Call Simulator")
    st.caption("Text simulation of outbound IVR calls and multi-agent LangGraph execution.")

    try:
        visits = service.pg.list_visits()
    except DatabaseError as exc:
        st.error(f"PostgreSQL error: {exc}")
        return

    if not visits:
        st.info("No visits found. Click 'Init / Seed DB' in the sidebar.")
        return

    visit_map = {
        f"{v['booking_id']} — {v['customer_name']} ({v['appliance']}, {v['scheduled_slot']}) [{v['status']}]": v
        for v in visits
    }
    selected_label = st.selectbox("Select Customer Booking", list(visit_map.keys()))
    visit = visit_map[selected_label]

    col_info, col_sim = st.columns([1, 1.4])
    with col_info:
        st.markdown('<div class="shramii-card">', unsafe_allow_html=True)
        st.subheader(f"{visit['customer_name']} ({visit['booking_id']})")
        st.markdown(f"**Status:** {_status_badge(visit['status'])}", unsafe_allow_html=True)
        st.write(f"**Phone:** {visit['phone']}")
        st.write(f"**Appliance:** {visit['appliance']}")
        st.write(f"**Issue:** {visit.get('reported_issue') or '—'}")
        st.write(f"**Address:** {visit['address']}")
        st.write(f"**Landmark:** {visit.get('landmark') or '—'}")
        st.write(f"**Scheduled Slot:** `{visit['scheduled_slot']}`")
        st.write(f"**DNC Status:** {'🚫 Blocked' if visit['dnc_status'] else 'Allowed'}")
        st.markdown("</div>", unsafe_allow_html=True)

    with col_sim:
        st.subheader("Simulate Response")
        st.info(
            "Calling Agent Prompt:\n\n"
            "\"Hello! Your appliance repair visit is scheduled for tomorrow. "
            "Press 1 to confirm, 2 to cancel, or 3 to reschedule.\""
        )

        quick_cols = st.columns(5)
        action_input = None
        if quick_cols[0].button("Press 1 (Confirm)", use_container_width=True):
            action_input = "1"
        if quick_cols[1].button("Press 2 (Cancel)", use_container_width=True):
            action_input = "2"
        if quick_cols[2].button("Press 3 (Reschedule)", use_container_width=True):
            action_input = "3"
        if quick_cols[3].button("Invalid (Press 7)", use_container_width=True):
            action_input = "7"
        if quick_cols[4].button("No Answer", use_container_width=True):
            action_input = "no_answer"

        dnc_col, custom_col = st.columns([1, 2])
        with dnc_col:
            if st.button("Do Not Call (DNC)", use_container_width=True):
                action_input = "Do not call me again"
        with custom_col:
            custom_key = st.text_input("Or send free-text (Hindi / English / Hinglish)", key="sim_custom_input")
            send_custom = st.button("Run Workflow with Free-Text", type="primary")
            if send_custom and custom_key.strip():
                action_input = custom_key.strip()

        if action_input is not None:
            try:
                is_ivr = action_input in {"1", "2", "3", "7", "no_answer", "Do not call me again"}
                result = service.process_customer_interaction(
                    booking_id=visit["booking_id"],
                    call_response=action_input,
                    detail_message=None if is_ivr else action_input,
                )
                st.session_state["last_sim_result"] = result
                if result.get("mongo_warning"):
                    st.warning(f"Saved in PostgreSQL, but MongoDB logging failed: {result['mongo_warning']}")
                else:
                    st.success(f"Decision: {result.get('decision')} | Nodes: {' → '.join(result.get('executed_nodes', []))}")
            except Exception as exc:
                st.error(f"Workflow execution failed: {exc}")

    last = st.session_state.get("last_sim_result")
    if last and last.get("booking_id") == visit["booking_id"]:
        st.divider()
        st.subheader("Latest Execution Result")
        st.write(f"**Decision:** `{last.get('decision')}`")
        st.write(f"**Reason:** {last.get('decision_reason')}")
        if last.get("langsmith_run_id"):
            st.caption(f"LangSmith Run ID: `{last['langsmith_run_id']}`")
        if last.get("offered_alternatives"):
            st.warning(f"Alternative slots offered: {last['offered_alternatives']}")
        st.markdown("**Simulated Transcript**")
        for turn in last.get("transcript", []):
            st.markdown(f"- **{turn['speaker']}**: {turn['message']}")
        if last.get("extracted_details"):
            st.markdown("**Extracted Structured JSON**")
            st.json(last["extracted_details"])


def _render_customer_details(service: OperationsService) -> None:
    st.header("Customer Details Extraction")
    st.caption("Inspect Hindi, English, and Hinglish responses converted into validated Pydantic JSON.")

    try:
        visits = service.pg.list_visits()
    except DatabaseError as exc:
        st.error(f"PostgreSQL error: {exc}")
        return

    with st.expander("Test Detail Agent Extraction Live", expanded=True):
        visit_options = {f"{v['booking_id']} — {v['customer_name']} ({v['appliance']})": v["booking_id"] for v in visits}
        selected = st.selectbox("Booking", list(visit_options.keys()), key="detail_booking")
        msg = st.text_area(
            "Customer Message (Hindi / English / Hinglish)",
            placeholder="Example: AC cooling nahi kar raha hai, Hanuman Mandir ke paas, kal 2 se 4 baje aa jana.",
        )
        if st.button("Extract Details & Run Decision Agent", type="primary"):
            if not msg.strip():
                st.warning("Enter a customer message first.")
            else:
                try:
                    res = service.process_customer_interaction(
                        booking_id=visit_options[selected],
                        call_response="1",
                        detail_message=msg.strip(),
                    )
                    st.success(f"Decision: {res.get('decision')} — {res.get('decision_reason')}")
                    st.json(res.get("extracted_details") or {})
                    if res.get("missing_fields"):
                        st.info(f"Missing / ambiguous fields: {res['missing_fields']}")
                    st.write(f"**Agent Reply:** {res.get('agent_reply')}")
                except Exception as exc:
                    st.error(str(exc))

    st.subheader("Stored Extractions (MongoDB)")
    try:
        docs = service.mongo.list_extracted_details(limit=30)
        if not docs:
            st.info("No extracted detail documents saved yet.")
        for doc in docs:
            with st.expander(f"{doc['booking_id']} — {doc['raw_message'][:80]}"):
                st.write(f"**Created:** {doc.get('created_at')}")
                st.json(doc.get("extracted_json", {}))
    except MongoError as exc:
        st.warning(f"MongoDB unavailable: {exc}")


def _render_technician_schedule(service: OperationsService) -> None:
    st.header("Technician Schedule")
    st.caption("Tomorrow's schedule grouped by technician with unique database slot enforcement.")

    try:
        grouped = service.pg.get_schedule_grouped_by_technician()
    except DatabaseError as exc:
        st.error(f"PostgreSQL error: {exc}")
        return

    for tech in grouped:
        st.subheader(f"{tech['technician_name']} ({tech['technician_id']})")
        st.caption(f"Specialty: {tech['specialty']} | Zone: {tech['service_zone']}")
        assigned_map = {slot["time_slot"]: slot for slot in (tech.get("assigned_slots") or [])}

        cols = st.columns(len(STANDARD_TIME_SLOTS))
        for idx, slot_name in enumerate(STANDARD_TIME_SLOTS):
            with cols[idx]:
                if slot_name in assigned_map:
                    entry = assigned_map[slot_name]
                    st.markdown(
                        f"""
                        <div class="shramii-card" style="border-left: 4px solid #4f46e5;">
                            <div class="shramii-kpi-label">{slot_name} · OCCUPIED</div>
                            <div style="font-weight:600; color:#0f172a;">{entry.get('customer_name') or entry.get('booking_id')}</div>
                            <div style="font-size:0.84rem; color:#334155;">{entry.get('appliance') or ''} — {entry.get('problem') or ''}</div>
                            <div style="font-size:0.76rem; color:#64748b; margin-top:0.35rem;">{entry.get('decision_reason') or ''}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        f"""
                        <div class="shramii-card" style="border-left: 4px solid #10b981; background:#f8fafc;">
                            <div class="shramii-kpi-label">{slot_name} · AVAILABLE</div>
                            <div style="font-size:0.85rem; color:#475569;">Open for assignment</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )


def _render_human_escalation(service: OperationsService) -> None:
    st.header("Human Escalation Queue")
    st.caption("Urgent safety-critical cases, unknown RAG prices, and ambiguous bookings from MongoDB.")

    include_resolved = st.checkbox("Show resolved escalations", value=False)
    try:
        escalations = service.mongo.get_human_escalations(include_resolved=include_resolved)
    except MongoError as exc:
        st.error(f"MongoDB error: {exc}")
        return

    if not escalations:
        st.success("No open human escalations.")
        return

    for esc in escalations:
        header = f"[{esc.get('severity', 'high').upper()}] {esc['booking_id']} — {esc.get('reason', '')[:80]}"
        with st.expander(header, expanded=not esc.get("resolved", False)):
            st.write(f"**Customer ID:** {esc.get('customer_id')}")
            st.write(f"**Escalation Reason:** {esc.get('reason')}")
            st.write(f"**Created:** {esc.get('created_at')}")
            if esc.get("langsmith_run_id"):
                st.caption(f"LangSmith Run ID: `{esc['langsmith_run_id']}`")
            st.markdown("**Transcript**")
            for turn in esc.get("transcript", []):
                st.markdown(f"- **{turn['speaker']}**: {turn['message']}")
            if esc.get("extracted_json"):
                st.markdown("**Extracted JSON**")
                st.json(esc["extracted_json"])

            if not esc.get("resolved", False):
                note = st.text_input("Resolution note", key=f"note_{esc['_id']}")
                if st.button("Mark Resolved", key=f"resolve_{esc['_id']}"):
                    service.mongo.resolve_escalation(esc["_id"], note or "Reviewed by operations supervisor.")
                    st.success("Escalation marked resolved.")
                    st.rerun()
            else:
                st.info(f"Resolved: {esc.get('resolution_note')} ({esc.get('resolved_at')})")


def _render_knowledge_base(service: OperationsService) -> None:
    st.header("Knowledge Base & RAG")
    st.caption("Grounded Q&A using local FAQs and price list. Unlisted prices trigger human escalation.")

    q = st.text_input(
        "Test Customer Question",
        placeholder="Example: How much is an AC gas refill?  OR  What is the price of a commercial chiller compressor?",
    )
    if st.button("Ask RAG Assistant", type="primary"):
        if not q.strip():
            st.warning("Please enter a question.")
        else:
            try:
                res = service.query_knowledge_base(q.strip())
                st.markdown(f"**Answer:** {res['answer']}")
                if res["found_in_kb"]:
                    st.success(f"Grounded in KB sources: {', '.join(res['sources'])}")
                else:
                    st.warning("Not found in local KB — escalate to human supervisor.")
                with st.expander("Retrieved Chunks"):
                    for i, chunk in enumerate(res["retrieved_chunks"], 1):
                        st.markdown(f"**Chunk {i}**")
                        st.code(chunk)
            except Exception as exc:
                st.error(f"RAG query failed: {exc}")

    st.divider()
    for doc in service.get_knowledge_base_documents():
        with st.expander(doc["source"], expanded=False):
            st.markdown(doc["content"])


def _render_execution_logs(service: OperationsService) -> None:
    st.header("Execution Logs")
    st.caption("Agent execution history, decision explanations, errors, and LangSmith run references.")

    tab_mongo, tab_pg = st.tabs(["Agent Decision Logs (MongoDB)", "Call Responses (PostgreSQL)"])
    with tab_mongo:
        try:
            logs = service.mongo.list_decision_logs(limit=100)
            if logs:
                df = pd.DataFrame(
                    [
                        {
                            "created_at": l.get("created_at"),
                            "booking_id": l.get("booking_id"),
                            "agents": l.get("agent_name"),
                            "decision": l.get("decision"),
                            "status": l.get("status"),
                            "reason": l.get("decision_reason"),
                            "langsmith_run_id": l.get("langsmith_run_id") or "—",
                            "error": l.get("error") or "",
                        }
                        for l in logs
                    ]
                )
                st.dataframe(df, use_container_width=True, hide_index=True)
            else:
                st.info("No MongoDB decision logs recorded yet.")
        except MongoError as exc:
            st.warning(f"MongoDB unavailable: {exc}")

    with tab_pg:
        try:
            responses = service.pg.list_call_responses()
            if responses:
                st.dataframe(pd.DataFrame(responses), use_container_width=True, hide_index=True)
            else:
                st.info("No call responses recorded yet.")
        except DatabaseError as exc:
            st.warning(f"PostgreSQL unavailable: {exc}")


def main() -> None:
    service = _service()
    section = _render_sidebar(service)

    if section == "Overview":
        _render_overview(service)
    elif section == "Customer Call Simulator":
        _render_call_simulator(service)
    elif section == "Customer Details":
        _render_customer_details(service)
    elif section == "Technician Schedule":
        _render_technician_schedule(service)
    elif section == "Human Escalation":
        _render_human_escalation(service)
    elif section == "Knowledge Base":
        _render_knowledge_base(service)
    elif section == "Execution Logs":
        _render_execution_logs(service)


if __name__ == "__main__":
    main()
