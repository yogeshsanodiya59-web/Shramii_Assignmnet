from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from typing import Any, Generator, Optional

from database.seed_data import CUSTOMERS, TECHNICIANS, VISITS, WAITING_LIST
from src.config import STANDARD_TIME_SLOTS, get_postgres_dsn, get_settings


class DatabaseError(RuntimeError):
    """Raised when a PostgreSQL operation fails."""


def _import_psycopg2():
    try:
        import psycopg2
        import psycopg2.extras

        return psycopg2, psycopg2.extras
    except ImportError as exc:
        raise DatabaseError(
            "psycopg2-binary is not installed. Run `pip install -r requirements.txt`."
        ) from exc


class PostgresRepository:
    """Transactional repository for Shramii's structured operational data."""

    def __init__(self, dsn: Optional[str] = None, service_date: Optional[str] = None):
        settings = get_settings()
        self.dsn = dsn or get_postgres_dsn(settings)
        self.service_date = service_date or settings.service_date
        self.schema_sql_path = settings.schema_sql_path

    @contextmanager
    def _connection(self) -> Generator[Any, None, None]:
        psycopg2, _ = _import_psycopg2()
        conn = None
        try:
            conn = psycopg2.connect(self.dsn, connect_timeout=5)
            yield conn
            conn.commit()
        except psycopg2.Error as exc:
            if conn is not None:
                conn.rollback()
            raise DatabaseError(f"PostgreSQL error: {exc.pgerror or str(exc).strip()}") from exc
        finally:
            if conn is not None:
                conn.close()

    def health_check(self) -> tuple[bool, str]:
        try:
            with self._connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
                    cur.fetchone()
            return True, "Connected"
        except DatabaseError as exc:
            return False, str(exc)

    def _ensure_database_exists(self) -> None:
        """Create the target PostgreSQL database if it does not exist yet."""
        psycopg2, _ = _import_psycopg2()
        from psycopg2 import sql

        settings = get_settings()
        target_db = settings.postgres_db
        conn = None
        try:
            conn = psycopg2.connect(
                host=settings.postgres_host,
                port=settings.postgres_port,
                dbname="postgres",
                user=settings.postgres_user,
                password=settings.postgres_password,
                connect_timeout=5,
            )
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s;", (target_db,))
                if cur.fetchone() is None:
                    cur.execute(
                        sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target_db))
                    )
        except psycopg2.Error as exc:
            raise DatabaseError(f"PostgreSQL error while creating database '{target_db}': {exc.pgerror or str(exc).strip()}") from exc
        finally:
            if conn is not None:
                conn.close()

    def init_schema(self) -> None:
        self._ensure_database_exists()
        sql_text = self.schema_sql_path.read_text(encoding="utf-8")
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql_text)

    def seed_sample_data(self, force_reset: bool = False) -> dict[str, int]:
        """Seed 10 visits, 3 technicians, and 4 waiting-list customers idempotently."""
        visit_date = date.fromisoformat(self.service_date)
        with self._connection() as conn:
            with conn.cursor() as cur:
                if force_reset:
                    cur.execute("TRUNCATE TABLE technician_schedule, call_responses, waiting_list, visits, technicians, customers RESTART IDENTITY CASCADE;")

                for tech in TECHNICIANS:
                    cur.execute(
                        """
                        INSERT INTO technicians (technician_id, full_name, phone, specialty, service_zone)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (technician_id) DO NOTHING;
                        """,
                        (tech["technician_id"], tech["full_name"], tech["phone"], tech["specialty"], tech["service_zone"]),
                    )

                for cust in CUSTOMERS:
                    cur.execute(
                        """
                        INSERT INTO customers (customer_id, full_name, phone, address, landmark, preferred_language)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (customer_id) DO NOTHING;
                        """,
                        (
                            cust["customer_id"],
                            cust["full_name"],
                            cust["phone"],
                            cust["address"],
                            cust["landmark"],
                            cust["preferred_language"],
                        ),
                    )

                for visit in VISITS:
                    cur.execute(
                        """
                        INSERT INTO visits (booking_id, customer_id, appliance, reported_issue, visit_date, scheduled_slot)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (booking_id) DO NOTHING;
                        """,
                        (
                            visit["booking_id"],
                            visit["customer_id"],
                            visit["appliance"],
                            visit["reported_issue"],
                            visit_date,
                            visit["scheduled_slot"],
                        ),
                    )

                for wl in WAITING_LIST:
                    cur.execute(
                        """
                        INSERT INTO waiting_list (waitlist_id, customer_id, appliance, reported_issue, landmark, requested_date, preferred_slot, priority)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (waitlist_id) DO NOTHING;
                        """,
                        (
                            wl["waitlist_id"],
                            wl["customer_id"],
                            wl["appliance"],
                            wl["reported_issue"],
                            wl["landmark"],
                            visit_date,
                            wl["preferred_slot"],
                            wl["priority"],
                        ),
                    )

        return {
            "technicians": len(TECHNICIANS),
            "customers": len(CUSTOMERS),
            "visits": len(VISITS),
            "waiting_list": len(WAITING_LIST),
        }

    def list_visits(self) -> list[dict[str, Any]]:
        _, extras = _import_psycopg2()
        with self._connection() as conn:
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        v.booking_id,
                        v.customer_id,
                        c.full_name AS customer_name,
                        c.phone,
                        c.address,
                        c.landmark,
                        c.preferred_language,
                        c.dnc_status,
                        v.appliance,
                        v.reported_issue,
                        v.visit_date::text AS visit_date,
                        v.scheduled_slot,
                        v.preferred_slot,
                        v.status,
                        v.assigned_technician_id,
                        t.full_name AS assigned_technician_name,
                        v.decision_reason,
                        v.updated_at::text AS updated_at
                    FROM visits v
                    JOIN customers c ON c.customer_id = v.customer_id
                    LEFT JOIN technicians t ON t.technician_id = v.assigned_technician_id
                    ORDER BY v.booking_id;
                    """
                )
                return [dict(row) for row in cur.fetchall()]

    def get_visit(self, booking_id: str) -> Optional[dict[str, Any]]:
        _, extras = _import_psycopg2()
        with self._connection() as conn:
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        v.booking_id,
                        v.customer_id,
                        c.full_name AS customer_name,
                        c.phone,
                        c.address,
                        c.landmark,
                        c.preferred_language,
                        c.dnc_status,
                        v.appliance,
                        v.reported_issue,
                        v.visit_date::text AS visit_date,
                        v.scheduled_slot,
                        v.preferred_slot,
                        v.status,
                        v.assigned_technician_id,
                        t.full_name AS assigned_technician_name,
                        v.decision_reason
                    FROM visits v
                    JOIN customers c ON c.customer_id = v.customer_id
                    LEFT JOIN technicians t ON t.technician_id = v.assigned_technician_id
                    WHERE v.booking_id = %s;
                    """,
                    (booking_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def list_technicians(self) -> list[dict[str, Any]]:
        _, extras = _import_psycopg2()
        with self._connection() as conn:
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT technician_id, full_name, phone, specialty, service_zone, is_active
                    FROM technicians
                    WHERE is_active = TRUE
                    ORDER BY technician_id;
                    """
                )
                return [dict(row) for row in cur.fetchall()]

    def list_waiting_list(self, status: Optional[str] = None) -> list[dict[str, Any]]:
        _, extras = _import_psycopg2()
        with self._connection() as conn:
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cur:
                if status:
                    cur.execute(
                        """
                        SELECT w.*, c.full_name AS customer_name, c.phone, c.dnc_status,
                               w.requested_date::text AS requested_date
                        FROM waiting_list w
                        JOIN customers c ON c.customer_id = w.customer_id
                        WHERE w.status = %s
                        ORDER BY w.priority ASC, w.waitlist_id ASC;
                        """,
                        (status,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT w.*, c.full_name AS customer_name, c.phone, c.dnc_status,
                               w.requested_date::text AS requested_date
                        FROM waiting_list w
                        JOIN customers c ON c.customer_id = w.customer_id
                        ORDER BY w.status ASC, w.priority ASC, w.waitlist_id ASC;
                        """
                    )
                return [dict(row) for row in cur.fetchall()]

    def list_occupied_slots(self, visit_date: Optional[str] = None) -> list[dict[str, Any]]:
        _, extras = _import_psycopg2()
        target_date = visit_date or self.service_date
        with self._connection() as conn:
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ts.schedule_id,
                        ts.technician_id,
                        t.full_name AS technician_name,
                        ts.visit_date::text AS visit_date,
                        ts.time_slot,
                        ts.booking_id,
                        ts.waitlist_id,
                        ts.slot_status,
                        ts.decision_reason,
                        c.full_name AS customer_name,
                        v.appliance,
                        v.reported_issue
                    FROM technician_schedule ts
                    JOIN technicians t ON t.technician_id = ts.technician_id
                    LEFT JOIN visits v ON v.booking_id = ts.booking_id
                    LEFT JOIN customers c ON c.customer_id = v.customer_id
                    WHERE ts.visit_date = %s AND ts.slot_status = 'occupied'
                    ORDER BY ts.technician_id, ts.time_slot;
                    """,
                    (target_date,),
                )
                return [dict(row) for row in cur.fetchall()]

    def get_schedule_grouped_by_technician(self, visit_date: Optional[str] = None) -> list[dict[str, Any]]:
        """Execute the grouped-by-technician schedule SQL query."""
        _, extras = _import_psycopg2()
        target_date = visit_date or self.service_date
        with self._connection() as conn:
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        t.technician_id,
                        t.full_name AS technician_name,
                        t.specialty,
                        t.service_zone,
                        %s::date AS visit_date,
                        COALESCE(
                            JSON_AGG(
                                JSON_BUILD_OBJECT(
                                    'time_slot', ts.time_slot,
                                    'booking_id', ts.booking_id,
                                    'waitlist_id', ts.waitlist_id,
                                    'customer_name', c.full_name,
                                    'appliance', v.appliance,
                                    'problem', v.reported_issue,
                                    'slot_status', ts.slot_status,
                                    'decision_reason', ts.decision_reason
                                )
                                ORDER BY ts.time_slot
                            ) FILTER (WHERE ts.schedule_id IS NOT NULL),
                            '[]'::json
                        ) AS assigned_slots
                    FROM technicians t
                    LEFT JOIN technician_schedule ts
                        ON ts.technician_id = t.technician_id
                        AND ts.visit_date = %s::date
                        AND ts.slot_status = 'occupied'
                    LEFT JOIN visits v
                        ON v.booking_id = ts.booking_id
                    LEFT JOIN customers c
                        ON c.customer_id = v.customer_id
                    WHERE t.is_active = TRUE
                    GROUP BY t.technician_id, t.full_name, t.specialty, t.service_zone
                    ORDER BY t.technician_id;
                    """,
                    (target_date, target_date),
                )
                return [dict(row) for row in cur.fetchall()]

    def record_call_response(
        self,
        booking_id: str,
        customer_id: str,
        raw_input: str,
        response_type: str,
        agent_reply: str,
        idempotency_key: Optional[str] = None,
    ) -> bool:
        """Persist a call response. Returns False if duplicate idempotency_key already existed."""
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO call_responses (booking_id, customer_id, idempotency_key, raw_input, response_type, agent_reply)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (idempotency_key) DO NOTHING;
                    """,
                    (booking_id, customer_id, idempotency_key, raw_input, response_type, agent_reply),
                )
                return cur.rowcount > 0

    def list_call_responses(self, booking_id: Optional[str] = None) -> list[dict[str, Any]]:
        _, extras = _import_psycopg2()
        with self._connection() as conn:
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cur:
                if booking_id:
                    cur.execute(
                        """
                        SELECT response_id, booking_id, customer_id, raw_input, response_type, agent_reply, created_at::text AS created_at
                        FROM call_responses
                        WHERE booking_id = %s
                        ORDER BY created_at DESC;
                        """,
                        (booking_id,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT response_id, booking_id, customer_id, raw_input, response_type, agent_reply, created_at::text AS created_at
                        FROM call_responses
                        ORDER BY created_at DESC
                        LIMIT 100;
                        """
                    )
                return [dict(row) for row in cur.fetchall()]

    def mark_dnc(self, customer_id: str, booking_id: str, reason: str) -> None:
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE customers
                    SET dnc_status = TRUE, dnc_reason = %s, dnc_updated_at = NOW()
                    WHERE customer_id = %s;
                    """,
                    (reason, customer_id),
                )
                cur.execute(
                    """
                    UPDATE visits
                    SET status = 'dnc_blocked', decision_reason = %s, updated_at = NOW()
                    WHERE booking_id = %s;
                    """,
                    (reason, booking_id),
                )

    def update_visit_status(
        self,
        booking_id: str,
        status: str,
        decision_reason: str,
        preferred_slot: Optional[str] = None,
        reported_issue: Optional[str] = None,
        landmark: Optional[str] = None,
        customer_id: Optional[str] = None,
        assigned_technician_id: Optional[str] = None,
    ) -> None:
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE visits
                    SET status = %s,
                        decision_reason = %s,
                        preferred_slot = COALESCE(%s, preferred_slot),
                        reported_issue = COALESCE(%s, reported_issue),
                        assigned_technician_id = COALESCE(%s, assigned_technician_id),
                        updated_at = NOW()
                    WHERE booking_id = %s;
                    """,
                    (status, decision_reason, preferred_slot, reported_issue, assigned_technician_id, booking_id),
                )
                if landmark and customer_id:
                    cur.execute(
                        "UPDATE customers SET landmark = %s WHERE customer_id = %s;",
                        (landmark, customer_id),
                    )

    def assign_technician_slot(
        self,
        booking_id: str,
        technician_id: str,
        visit_date: str,
        time_slot: str,
        decision_reason: str,
        waitlist_id: Optional[str] = None,
    ) -> None:
        """Atomically assign a booking to a technician-slot. Enforces DB unique constraint."""
        psycopg2, _ = _import_psycopg2()
        with self._connection() as conn:
            with conn.cursor() as cur:
                try:
                    # Remove any prior slot held by this booking so rescheduling moves cleanly.
                    cur.execute("DELETE FROM technician_schedule WHERE booking_id = %s;", (booking_id,))
                    cur.execute(
                        """
                        INSERT INTO technician_schedule
                            (technician_id, visit_date, time_slot, booking_id, waitlist_id, slot_status, decision_reason)
                        VALUES (%s, %s::date, %s, %s, %s, 'occupied', %s);
                        """,
                        (technician_id, visit_date, time_slot, booking_id, waitlist_id, decision_reason),
                    )
                    cur.execute(
                        """
                        UPDATE visits
                        SET status = 'assigned',
                            scheduled_slot = %s,
                            preferred_slot = %s,
                            assigned_technician_id = %s,
                            decision_reason = %s,
                            updated_at = NOW()
                        WHERE booking_id = %s;
                        """,
                        (time_slot, time_slot, technician_id, decision_reason, booking_id),
                    )
                except psycopg2.errors.UniqueViolation as exc:
                    raise DatabaseError(
                        f"Duplicate booking prevented: {technician_id} is already booked for {visit_date} ({time_slot})."
                    ) from exc

    def cancel_and_release_slot(self, booking_id: str, decision_reason: str) -> Optional[dict[str, str]]:
        """Cancel a visit and release its technician slot if one was occupied."""
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM technician_schedule
                    WHERE booking_id = %s
                    RETURNING technician_id, visit_date::text, time_slot;
                    """,
                    (booking_id,),
                )
                released = cur.fetchone()
                cur.execute(
                    """
                    UPDATE visits
                    SET status = 'cancelled',
                        assigned_technician_id = NULL,
                        decision_reason = %s,
                        updated_at = NOW()
                    WHERE booking_id = %s;
                    """,
                    (decision_reason, booking_id),
                )
                if released:
                    return {
                        "technician_id": released[0],
                        "visit_date": released[1],
                        "time_slot": released[2],
                    }
                return None

    def promote_waitlist_entry(
        self,
        waitlist_id: str,
        technician_id: str,
        visit_date: str,
        time_slot: str,
        decision_reason: str,
    ) -> str:
        """Promote a waiting-list customer into a newly created visit and occupy the released slot."""
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT customer_id, appliance, reported_issue, landmark
                    FROM waiting_list
                    WHERE waitlist_id = %s AND status = 'waiting'
                    FOR UPDATE;
                    """,
                    (waitlist_id,),
                )
                row = cur.fetchone()
                if not row:
                    raise DatabaseError(f"Waitlist entry {waitlist_id} is not available for promotion.")
                customer_id, appliance, issue, landmark = row
                new_booking_id = f"BK-{waitlist_id.replace('WL-', '90')}"

                cur.execute(
                    """
                    INSERT INTO visits
                        (booking_id, customer_id, appliance, reported_issue, visit_date, scheduled_slot, preferred_slot, status, assigned_technician_id, decision_reason)
                    VALUES (%s, %s, %s, %s, %s::date, %s, %s, 'assigned', %s, %s)
                    ON CONFLICT (booking_id) DO UPDATE
                    SET status = 'assigned',
                        scheduled_slot = EXCLUDED.scheduled_slot,
                        preferred_slot = EXCLUDED.preferred_slot,
                        assigned_technician_id = EXCLUDED.assigned_technician_id,
                        decision_reason = EXCLUDED.decision_reason,
                        updated_at = NOW();
                    """,
                    (new_booking_id, customer_id, appliance, issue, visit_date, time_slot, time_slot, technician_id, decision_reason),
                )
                if landmark:
                    cur.execute("UPDATE customers SET landmark = %s WHERE customer_id = %s;", (landmark, customer_id))
                cur.execute(
                    """
                    INSERT INTO technician_schedule
                        (technician_id, visit_date, time_slot, booking_id, waitlist_id, slot_status, decision_reason)
                    VALUES (%s, %s::date, %s, %s, %s, 'occupied', %s);
                    """,
                    (technician_id, visit_date, time_slot, new_booking_id, waitlist_id, decision_reason),
                )
                cur.execute(
                    """
                    UPDATE waiting_list
                    SET status = 'promoted', promoted_booking_id = %s
                    WHERE waitlist_id = %s;
                    """,
                    (new_booking_id, waitlist_id),
                )
                return new_booking_id

    def get_dashboard_metrics(self) -> dict[str, Any]:
        visits = self.list_visits()
        techs = self.list_technicians()
        occupied = self.list_occupied_slots()
        total_capacity = len(techs) * len(STANDARD_TIME_SLOTS)

        counts = {
            "total_bookings": len(visits),
            "confirmed": sum(1 for v in visits if v["status"] in {"confirmed", "assigned"}),
            "cancelled": sum(1 for v in visits if v["status"] == "cancelled"),
            "pending": sum(1 for v in visits if v["status"] in {"scheduled", "pending_no_answer", "pending_retry", "reschedule_requested"}),
            "escalated": sum(1 for v in visits if v["status"] == "escalated_human"),
            "dnc": sum(1 for v in visits if v["status"] == "dnc_blocked"),
            "total_slots": total_capacity,
            "occupied_slots": len(occupied),
            "available_slots": max(total_capacity - len(occupied), 0),
        }
        return counts
