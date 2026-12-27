# Shramii – Intelligent Multi-Agent Repair Operations System

A modular monolithic AI operations system built with **Python, Streamlit, LangChain, LangGraph, PostgreSQL, MongoDB, RAG (FAISS + HuggingFace Embeddings), Groq (`openai/gpt-oss-120b`), and LangSmith** for simulating home appliance repair confirmations, extracting multilingual customer details, building technician schedules deterministically, and escalating urgent or ambiguous cases to a human.

## Scenario

- **10** customers scheduled for tomorrow
- **3** active technicians (`TECH-01`, `TECH-02`, `TECH-03`)
- **4** customers on the waiting list (`WL-01` to `WL-04`)
- **Text simulation only** (no Twilio/Exotel phone integration)

## Architecture

See [docs/architecture.md](docs/architecture.md) for the full architecture notes and [docs/integration_design.md](docs/integration_design.md) for the one-page booking platform integration design.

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

    SVC --> PG[("PostgreSQL\nStructured operational state")]
    SVC --> MG[("MongoDB\nTranscripts, JSON, logs, escalations")]
    A2 -.-> LS["LangSmith Tracing"]
    A3 -.-> LS
```

- **Modular Monolith**: `OperationsService` orchestrates the compiled LangGraph `StateGraph`, dual databases, and RAG behind a single Streamlit UI.
- **Deterministic Constraints**: The LLM extracts Hindi/English/Hinglish text into validated Pydantic JSON and synthesizes grounded RAG answers, but **cannot** override technician availability or `UNIQUE (technician_id, visit_date, time_slot)`.
- **Safety-First Escalation**: A deterministic keyword guardrail routes burning smell, smoke, sparks, electric shock, and gas leaks directly to `human_handoff` even if the LLM API fails.

```text
app.py                         # Enterprise Streamlit dashboard (7 required sections)
database/
  schema.sql                   # PostgreSQL DDL, UNIQUE slot constraint & grouped query
  seed_data.py                 # 10 visits, 3 technicians, 4 waiting-list entries
knowledge_base/
  faq.md                       # Appliance repair FAQs & policies
  price_list.md                # Mock residential repair price list (INR)
training_data/
  examples.jsonl               # Exactly 10 Hindi/English/Hinglish -> JSON examples
src/
  config.py                    # Environment settings, OpenAI & LangSmith helpers
  models.py                    # Pydantic schemas (RepairDetails, RagAnswer, SchedulingDecision)
  db/
    postgres.py                # Transactional PostgreSQL repository
    mongo.py                   # MongoDB repository (transcripts, JSON, logs, escalations)
  rag/
    knowledge_base.py          # Document loader, splitter, FAISS embeddings, grounded QA
  scheduling/
    scheduler.py               # Deterministic scheduling & waitlist rules
  agents/
    calling_agent.py           # Agent 1: IVR simulation & routing
    detail_agent.py            # Agent 2: Hindi/English/Hinglish extraction + safety + RAG
    decision_agent.py          # Agent 3: Schedule decisions & 1-line explanations
  graph/
    state.py                   # LangGraph shared TypedDict state
    workflow.py                # Compiled StateGraph with conditional edges & human_handoff
  services/
    operations.py              # Single orchestration facade
tests/
  test_scenarios.py            # Automated tests covering all 8 mandatory scenarios
```

## Why PostgreSQL AND MongoDB?

| Database | Data Stored | Why It Fits |
| --- | --- | --- |
| **PostgreSQL** | `customers`, `technicians`, `visits`, `waiting_list`, `call_responses`, `technician_schedule` | Needs ACID transactions, foreign keys, `CHECK` constraints, and database-level `UNIQUE (technician_id, visit_date, time_slot)` protection against double booking. |
| **MongoDB** | `call_transcripts`, `extracted_details`, `decision_logs`, `human_escalations` | Stores flexible, nested, evolving JSON documents (variable-length transcripts, extracted payloads, RAG citations, audit metadata) without rigid schema migrations. |

Sample MongoDB query to retrieve unresolved cases requiring human intervention:

```javascript
db.human_escalations.find(
  { needs_human: true, resolved: false }
).sort({ created_at: -1 });
```

Sample PostgreSQL query to list tomorrow's schedule grouped by technician is provided inside [database/schema.sql](database/schema.sql).

## Setup & Installation

### 1. Install Python dependencies

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy `.env.example` to `.env` and fill in your credentials:

```bash
copy .env.example .env
```

Required for live LLM extraction & RAG (default: free **Groq** + local HuggingFace embeddings):
- `LLM_PROVIDER=groq`
- `GROQ_API_KEY` (get one at [console.groq.com/keys](https://console.groq.com/keys))
- `GROQ_MODEL=openai/gpt-oss-120b`
- Optional alternatives supported in `src/config.py`: `LLM_PROVIDER=google` (`GOOGLE_API_KEY`) or `LLM_PROVIDER=openai` (`OPENAI_API_KEY`).

Required for LangSmith tracing:
- `LANGSMITH_TRACING=true`
- `LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com` (or `https://api.smith.langchain.com` / `https://eu.api.smith.langchain.com` depending on your LangSmith account region)
- `LANGSMITH_API_KEY`
- `LANGSMITH_PROJECT=shramii-repair-ops`

Required for databases:
- PostgreSQL (`POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`)
- MongoDB (`MONGO_URI`, `MONGO_DB`)

> **Tip:** If PostgreSQL and MongoDB are not installed locally, you can start them with Docker:
> ```bash
> docker run -d --name shramii-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=shramii_ops -p 5432:5432 postgres:16
> docker run -d --name shramii-mongo -p 27017:27017 mongo:7
> ```

### 3. Run the Streamlit Dashboard

```bash
streamlit run app.py
```

Click **Init / Seed DB** in the left sidebar on first launch to create the PostgreSQL schema and load the 10 visits, 3 technicians, and 4 waiting-list customers.

## Mandatory 8 Test Scenarios

Run the automated test suite:

```bash
pytest -v
```

| # | Scenario | Expected Behavior | Verification Path |
| --- | --- | --- | --- |
| 1 | Customer presses `7` | Invalid input explained, status `pending_retry`, prompt to retry | `calling_agent` -> `end_pending` |
| 2 | Customer does not answer | Saved as `pending_no_answer` | `calling_agent` -> `end_pending` |
| 3 | Presses `1`, later says won't be home | Reverses confirmation, marks `reschedule_requested`, asks for slot | `detail_agent` reversal guardrail |
| 4 | `"Come sometime after lunch, maybe"` | Leaves `preferred_slot=null`, asks clarification | `detail_agent` -> `decision_agent` (`clarification_needed`) |
| 5 | Requests an already-full slot | Deterministic scheduler offers available alternative slots | `decision_agent` (`alternative_offered`) |
| 6 | Reports a burning smell | Immediate safety escalation to `human_handoff` | `detail_agent` safety guardrail -> `human_handoff` |
| 7 | Asks an unknown repair price | RAG returns `found_in_kb=false`, escalates to human | `detail_agent` -> RAG -> `human_handoff` |
| 8 | `"Do not call me again"` | Persists `dnc_status=true`, blocks future calls | `calling_agent` -> `end_pending` (`dnc_blocked`) |

## LangSmith Tracing Note

LangSmith tracing is wired directly into `src/graph/workflow.py` (`run_id`, `run_name`, `tags`, `metadata`) and activated automatically when `LANGSMITH_TRACING=true` and a valid `LANGSMITH_API_KEY` are present in `.env`. Run IDs are displayed in the dashboard only when tracing is actually active; no trace URLs are fabricated.
