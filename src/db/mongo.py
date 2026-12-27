from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from src.config import get_settings


class MongoError(RuntimeError):
    """Raised when a MongoDB operation fails."""


def _import_pymongo():
    try:
        from pymongo import DESCENDING, MongoClient
        from pymongo.errors import PyMongoError

        return MongoClient, DESCENDING, PyMongoError
    except ImportError as exc:
        raise MongoError(
            "pymongo is not installed. Run `pip install -r requirements.txt`."
        ) from exc


class MongoRepository:
    """Document store for call transcripts, extracted JSON, agent logs, and escalations."""

    def __init__(self, uri: Optional[str] = None, db_name: Optional[str] = None):
        settings = get_settings()
        self.uri = uri or settings.mongo_uri
        self.db_name = db_name or settings.mongo_db

    def _get_db(self):
        MongoClient, _, PyMongoError = _import_pymongo()
        try:
            client = MongoClient(self.uri, serverSelectionTimeoutMS=3000)
            client.admin.command("ping")
            return client[self.db_name]
        except PyMongoError as exc:
            raise MongoError(f"MongoDB connection error: {exc}") from exc

    def health_check(self) -> tuple[bool, str]:
        try:
            self._get_db()
            return True, "Connected"
        except MongoError as exc:
            return False, str(exc)

    def _utc_now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def save_transcript(
        self,
        booking_id: str,
        customer_id: str,
        transcript: list[dict[str, str]],
        call_status: str,
        langsmith_run_id: Optional[str] = None,
    ) -> str:
        db = self._get_db()
        doc = {
            "booking_id": booking_id,
            "customer_id": customer_id,
            "call_status": call_status,
            "transcript": transcript,
            "langsmith_run_id": langsmith_run_id,
            "updated_at": self._utc_now(),
        }
        result = db.call_transcripts.insert_one(doc)
        return str(result.inserted_id)

    def save_extracted_details(
        self,
        booking_id: str,
        customer_id: str,
        raw_message: str,
        extracted_json: dict[str, Any],
        langsmith_run_id: Optional[str] = None,
    ) -> str:
        db = self._get_db()
        doc = {
            "booking_id": booking_id,
            "customer_id": customer_id,
            "raw_message": raw_message,
            "extracted_json": extracted_json,
            "needs_human": bool(extracted_json.get("needs_human", False)),
            "langsmith_run_id": langsmith_run_id,
            "created_at": self._utc_now(),
        }
        result = db.extracted_details.insert_one(doc)
        return str(result.inserted_id)

    def save_decision_log(
        self,
        booking_id: str,
        customer_id: str,
        agent_name: str,
        decision: str,
        decision_reason: str,
        status: str = "ok",
        metadata: Optional[dict[str, Any]] = None,
        langsmith_run_id: Optional[str] = None,
        error: Optional[str] = None,
    ) -> str:
        db = self._get_db()
        doc = {
            "booking_id": booking_id,
            "customer_id": customer_id,
            "agent_name": agent_name,
            "decision": decision,
            "decision_reason": decision_reason,
            "status": status,
            "error": error,
            "metadata": metadata or {},
            "langsmith_run_id": langsmith_run_id,
            "created_at": self._utc_now(),
        }
        result = db.decision_logs.insert_one(doc)
        return str(result.inserted_id)

    def save_human_escalation(
        self,
        booking_id: str,
        customer_id: str,
        reason: str,
        severity: str,
        transcript: list[dict[str, str]],
        extracted_json: Optional[dict[str, Any]] = None,
        langsmith_run_id: Optional[str] = None,
    ) -> str:
        db = self._get_db()
        doc = {
            "booking_id": booking_id,
            "customer_id": customer_id,
            "reason": reason,
            "severity": severity,
            "needs_human": True,
            "resolved": False,
            "resolution_note": None,
            "resolved_at": None,
            "transcript": transcript,
            "extracted_json": extracted_json or {},
            "langsmith_run_id": langsmith_run_id,
            "created_at": self._utc_now(),
        }
        result = db.human_escalations.insert_one(doc)
        return str(result.inserted_id)

    def get_human_escalations(self, include_resolved: bool = False) -> list[dict[str, Any]]:
        """Query MongoDB for cases requiring human intervention."""
        _, DESCENDING, _ = _import_pymongo()
        db = self._get_db()
        query = {"needs_human": True} if include_resolved else {"needs_human": True, "resolved": False}
        cursor = db.human_escalations.find(query).sort("created_at", DESCENDING)
        results = []
        for doc in cursor:
            doc["_id"] = str(doc["_id"])
            results.append(doc)
        return results

    def resolve_escalation(self, escalation_id: str, resolution_note: str) -> bool:
        from bson import ObjectId

        db = self._get_db()
        result = db.human_escalations.update_one(
            {"_id": ObjectId(escalation_id)},
            {
                "$set": {
                    "resolved": True,
                    "resolution_note": resolution_note,
                    "resolved_at": self._utc_now(),
                }
            },
        )
        return result.modified_count > 0

    def list_extracted_details(self, limit: int = 50) -> list[dict[str, Any]]:
        _, DESCENDING, _ = _import_pymongo()
        db = self._get_db()
        cursor = db.extracted_details.find().sort("created_at", DESCENDING).limit(limit)
        results = []
        for doc in cursor:
            doc["_id"] = str(doc["_id"])
            results.append(doc)
        return results

    def list_decision_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        _, DESCENDING, _ = _import_pymongo()
        db = self._get_db()
        cursor = db.decision_logs.find().sort("created_at", DESCENDING).limit(limit)
        results = []
        for doc in cursor:
            doc["_id"] = str(doc["_id"])
            results.append(doc)
        return results
