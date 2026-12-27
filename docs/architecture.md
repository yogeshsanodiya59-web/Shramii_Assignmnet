# Shramii Multi-Agent Architecture

## System Overview

Shramii uses a **modular monolithic architecture** orchestrated by **LangGraph** with dual persistence:
- **PostgreSQL** for structured, transactional scheduling state and slot uniqueness guarantees.
- **MongoDB** for unstructured call transcripts, extracted JSON documents, decision logs, and human escalation queues.
- **Local RAG (FAISS + HuggingFace `sentence-transformers/all-MiniLM-L6-v2` Embeddings when using Groq; OpenAI/Gemini optional)** grounded on `knowledge_base/faq.md` and `knowledge_base/price_list.md`.
- **LangSmith** for execution tracing across agent transitions.

## LangGraph Execution Flow

```mermaid
flowchart TD
    UI["Streamlit Operations Dashboard"] --> SVC["OperationsService (Facade)"]
    SVC --> START(["START"])
    START --> A1["Agent 1: Calling Agent"]

    A1 -->|"Press 1 / Press 3 / Free-text"| A2["Agent 2: Detail Agent"]
    A1 -->|"Press 2 (Cancel)"| A3["Agent 3: Decision Agent"]
    A1 -->|"Invalid / No Answer / DNC"| EP["end_pending"]

    A2 -->|"FAQ / Price Question"| RAG["Local RAG (FAISS + KB)"]
    RAG --> A2

    A2 -->|"needs_human = true (Safety / Unknown Price)"| HH["human_handoff"]
    A2 -->|"needs_human = false"| A3

    A3 -->|"No slots available"| HH
    A3 -->|"Assigned / Cancelled / Alternative / Clarify"| END1(["END"])
    HH --> END1
    EP --> END1

    SVC --> PG[("PostgreSQL\nvisits, technicians, schedule,\nwaiting_list, call_responses")]
    SVC --> MG[("MongoDB\ntranscripts, extracted_json,\ndecision_logs, escalations")]
    A2 -.-> LS["LangSmith Tracing"]
    A3 -.-> LS
```

## Key Architectural Principles

1. **Deterministic Constraints Over LLM Autonomy**: The LLM handles language understanding (Hindi/English/Hinglish), Pydantic extraction, and RAG answer synthesis. It **cannot** override technician availability, slot capacity, or unique booking constraints.
2. **Database-Level Integrity**: `UNIQUE (technician_id, visit_date, time_slot)` in PostgreSQL prevents double booking even under concurrent updates.
3. **Safety-First Escalation**: A deterministic keyword guardrail catches burning smell, smoke, sparks, shock, and gas leaks in English, Hindi, and Hinglish even if an LLM call fails.
