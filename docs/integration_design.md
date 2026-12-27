# One-Page Integration Design: Shramii Booking Platform

This document outlines how the Shramii Multi-Agent Repair Operations System integrates with an existing home-services booking platform without modifying core booking logic.

## 1. Integration Architecture

The existing platform remains the system of record for customer orders and billing. Shramii attaches as an **operations orchestration layer** communicating over versioned REST APIs and signed webhooks.

## 2. REST APIs

| Method | Endpoint | Purpose | Auth |
| --- | --- | --- | --- |
| `POST` | `/api/v1/visits/sync` | Ingest tomorrow's scheduled visits, technicians, and waiting list | Bearer JWT / API key |
| `POST` | `/api/v1/calls/{booking_id}/simulate` | Submit an IVR key or customer reply into the LangGraph workflow | Bearer JWT |
| `GET` | `/api/v1/schedule?date=YYYY-MM-DD` | Retrieve final technician schedule grouped by technician | Bearer JWT |
| `GET` | `/api/v1/escalations?status=open` | Fetch urgent/unclear cases requiring human supervisor action | Bearer JWT |
| `POST` | `/api/v1/escalations/{id}/resolve` | Record supervisor resolution and resume booking workflow | Bearer JWT |

All mutating endpoints accept an `Idempotency-Key` header persisted in `call_responses.idempotency_key` to prevent duplicate processing during network retries.

## 3. Outbound Webhooks

Events emitted to the booking platform (signed via `X-Shramii-Signature` HMAC-SHA256):

- `visit.confirmed` — Customer confirmed visit and details were captured.
- `visit.cancelled` — Customer cancelled; slot released and waiting-list candidate promoted (if eligible).
- `visit.rescheduled` — Booking moved to a validated open technician slot.
- `visit.escalation_required` — Safety-critical issue or unlisted repair price requires human outreach.
- `customer.dnc_updated` — Customer opted out; platform must suppress future automated calls/SMS.

## 4. Database Mapping

| Existing Platform Table | Shramii Store | Sync Pattern |
| --- | --- | --- |
| `orders` / `bookings` | PostgreSQL `visits` | Nightly batch sync + webhook delta updates |
| `users` | PostgreSQL `customers` | Synced with `dnc_status` flag write-back |
| `field_agents` | PostgreSQL `technicians` | Daily roster sync |
| `waitlist_requests` | PostgreSQL `waiting_list` | Real-time append when slot requested is full |
| *(none — unstructured)* | MongoDB `call_transcripts`, `extracted_details`, `decision_logs`, `human_escalations` | Written exclusively by Shramii |

## 5. Failure Handling & Reliability

- **Retry Policy**: Webhook deliveries retry with exponential backoff (5s, 30s, 2m, 10m, max 5 attempts), then move to a dead-letter queue for manual replay.
- **Duplicate Request Protection**: Unique `idempotency_key` in PostgreSQL rejects duplicate IVR events; `UNIQUE (technician_id, visit_date, time_slot)` prevents double booking inside transactions.
- **LLM / API Outages**: Calls fail loudly with structured error logs in MongoDB. Safety-critical keywords still trigger immediate human escalation via deterministic rules.
- **Database Unavailability**: Health checks surface PostgreSQL/MongoDB status in the operations dashboard; failed transactions roll back atomically without leaving partial schedule state.
