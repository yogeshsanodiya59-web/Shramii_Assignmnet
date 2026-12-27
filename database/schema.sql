-- Shramii Repair Operations System - PostgreSQL Schema
-- Stores structured operational state with strict relational & slot integrity constraints.

CREATE TABLE IF NOT EXISTS customers (
    customer_id VARCHAR(20) PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    address TEXT NOT NULL,
    landmark VARCHAR(200),
    preferred_language VARCHAR(20) NOT NULL DEFAULT 'English'
        CHECK (preferred_language IN ('English', 'Hindi', 'Hinglish')),
    dnc_status BOOLEAN NOT NULL DEFAULT FALSE,
    dnc_reason TEXT,
    dnc_updated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS technicians (
    technician_id VARCHAR(20) PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    specialty VARCHAR(120) NOT NULL,
    service_zone VARCHAR(80) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS visits (
    booking_id VARCHAR(20) PRIMARY KEY,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    appliance VARCHAR(80) NOT NULL,
    reported_issue TEXT,
    visit_date DATE NOT NULL,
    scheduled_slot VARCHAR(20) NOT NULL
        CHECK (scheduled_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    preferred_slot VARCHAR(20)
        CHECK (preferred_slot IS NULL OR preferred_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    status VARCHAR(30) NOT NULL DEFAULT 'scheduled'
        CHECK (status IN (
            'scheduled',
            'confirmed',
            'cancelled',
            'reschedule_requested',
            'assigned',
            'pending_no_answer',
            'pending_retry',
            'dnc_blocked',
            'escalated_human'
        )),
    assigned_technician_id VARCHAR(20) REFERENCES technicians(technician_id),
    decision_reason TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS waiting_list (
    waitlist_id VARCHAR(20) PRIMARY KEY,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    appliance VARCHAR(80) NOT NULL,
    reported_issue TEXT NOT NULL,
    landmark VARCHAR(200),
    requested_date DATE NOT NULL,
    preferred_slot VARCHAR(20) NOT NULL
        CHECK (preferred_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    priority INT NOT NULL DEFAULT 1 CHECK (priority BETWEEN 1 AND 5),
    status VARCHAR(20) NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'promoted', 'cancelled')),
    promoted_booking_id VARCHAR(20) REFERENCES visits(booking_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS call_responses (
    response_id SERIAL PRIMARY KEY,
    booking_id VARCHAR(20) NOT NULL REFERENCES visits(booking_id) ON DELETE CASCADE,
    customer_id VARCHAR(20) NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    idempotency_key VARCHAR(120) UNIQUE,
    raw_input TEXT NOT NULL,
    response_type VARCHAR(25) NOT NULL
        CHECK (response_type IN (
            'confirmed',
            'cancelled',
            'reschedule',
            'invalid',
            'no_answer',
            'dnc',
            'detail_followup'
        )),
    agent_reply TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS technician_schedule (
    schedule_id SERIAL PRIMARY KEY,
    technician_id VARCHAR(20) NOT NULL REFERENCES technicians(technician_id) ON DELETE CASCADE,
    visit_date DATE NOT NULL,
    time_slot VARCHAR(20) NOT NULL
        CHECK (time_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    booking_id VARCHAR(20) UNIQUE REFERENCES visits(booking_id) ON DELETE SET NULL,
    waitlist_id VARCHAR(20) REFERENCES waiting_list(waitlist_id) ON DELETE SET NULL,
    slot_status VARCHAR(20) NOT NULL DEFAULT 'occupied'
        CHECK (slot_status IN ('occupied', 'released', 'blocked')),
    decision_reason TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Database-level protection against duplicate technician bookings for the same date & slot.
    CONSTRAINT uq_technician_date_slot UNIQUE (technician_id, visit_date, time_slot)
);

CREATE INDEX IF NOT EXISTS idx_visits_date_status ON visits(visit_date, status);
CREATE INDEX IF NOT EXISTS idx_call_responses_booking ON call_responses(booking_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_waiting_list_status_slot ON waiting_list(status, requested_date, preferred_slot, priority);
CREATE INDEX IF NOT EXISTS idx_schedule_date_tech ON technician_schedule(visit_date, technician_id, time_slot);

-- Required query: List tomorrow's schedule grouped by technician.
-- Replace CURRENT_DATE + 1 with a parameterized date in application code.
/*
SELECT
    t.technician_id,
    t.full_name AS technician_name,
    t.specialty,
    ts.visit_date,
    JSON_AGG(
        JSON_BUILD_OBJECT(
            'time_slot', ts.time_slot,
            'booking_id', ts.booking_id,
            'customer_name', c.full_name,
            'appliance', v.appliance,
            'problem', v.reported_issue,
            'slot_status', ts.slot_status,
            'decision_reason', ts.decision_reason
        )
        ORDER BY ts.time_slot
    ) AS assigned_slots
FROM technicians t
LEFT JOIN technician_schedule ts
    ON ts.technician_id = t.technician_id
    AND ts.visit_date = CURRENT_DATE + 1
    AND ts.slot_status = 'occupied'
LEFT JOIN visits v
    ON v.booking_id = ts.booking_id
LEFT JOIN customers c
    ON c.customer_id = v.customer_id
WHERE t.is_active = TRUE
GROUP BY t.technician_id, t.full_name, t.specialty, ts.visit_date
ORDER BY t.technician_id;
*/
