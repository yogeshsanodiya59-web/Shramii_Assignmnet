from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

STANDARD_TIME_SLOTS: tuple[str, ...] = (
    "09:00-11:00",
    "11:00-13:00",
    "14:00-16:00",
    "16:00-18:00",
)

CALL_GREETING_MESSAGE = (
    "Hello! Your appliance repair visit is scheduled for tomorrow. "
    "Press 1 to confirm, 2 to cancel, or 3 to reschedule."
)


class ConfigurationError(RuntimeError):
    """Raised when a required external credential or setting is missing."""


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    groq_api_key: Optional[str]
    groq_model: str
    google_api_key: Optional[str]
    gemini_model: str
    gemini_embedding_model: str
    openai_api_key: Optional[str]
    llm_model: str
    embedding_model: str

    langsmith_tracing: bool
    langsmith_api_key: Optional[str]
    langsmith_project: str
    langsmith_endpoint: str

    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str

    mongo_uri: str
    mongo_db: str

    service_date: str
    knowledge_base_dir: Path
    training_data_path: Path
    schema_sql_path: Path


def _default_tomorrow_iso() -> str:
    return (date.today() + timedelta(days=1)).isoformat()


def get_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env", override=True)
    raw_tracing = os.getenv("LANGSMITH_TRACING", os.getenv("LANGCHAIN_TRACING_V2", "false"))
    tracing_enabled = raw_tracing.strip().lower() in {"1", "true", "yes", "on"}
    langsmith_key = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY") or None
    langsmith_project = (
        os.getenv("LANGSMITH_PROJECT")
        or os.getenv("LANGCHAIN_PROJECT")
        or "shramii-repair-ops"
    )
    langsmith_endpoint = os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")

    if tracing_enabled and langsmith_key:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGSMITH_PROJECT"] = langsmith_project
        os.environ["LANGCHAIN_PROJECT"] = langsmith_project
        os.environ["LANGSMITH_ENDPOINT"] = langsmith_endpoint
        os.environ["LANGCHAIN_API_KEY"] = langsmith_key

    service_date = (os.getenv("SERVICE_DATE") or "").strip() or _default_tomorrow_iso()

    return Settings(
        llm_provider=(os.getenv("LLM_PROVIDER") or "groq").strip().lower(),
        groq_api_key=(os.getenv("GROQ_API_KEY") or "").strip() or None,
        groq_model=(os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b").strip(),
        google_api_key=(os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip() or None,
        gemini_model=(os.getenv("GEMINI_MODEL") or "gemini-2.0-flash").strip(),
        gemini_embedding_model=(os.getenv("GEMINI_EMBEDDING_MODEL") or "models/text-embedding-004").strip(),
        openai_api_key=(os.getenv("OPENAI_API_KEY") or "").strip() or None,
        llm_model=(os.getenv("LLM_MODEL") or "gpt-4o-mini").strip(),
        embedding_model=(os.getenv("EMBEDDING_MODEL") or "text-embedding-3-small").strip(),
        langsmith_tracing=tracing_enabled and bool(langsmith_key),
        langsmith_api_key=langsmith_key,
        langsmith_project=langsmith_project,
        langsmith_endpoint=langsmith_endpoint,
        postgres_host=(os.getenv("POSTGRES_HOST") or "localhost").strip(),
        postgres_port=int(os.getenv("POSTGRES_PORT") or "5432"),
        postgres_db=(os.getenv("POSTGRES_DB") or "shramii_ops").strip(),
        postgres_user=(os.getenv("POSTGRES_USER") or "postgres").strip(),
        postgres_password=(os.getenv("POSTGRES_PASSWORD") or "postgres").strip(),
        mongo_uri=(os.getenv("MONGO_URI") or "mongodb://localhost:27017").strip(),
        mongo_db=(os.getenv("MONGO_DB") or "shramii_ops").strip(),
        service_date=service_date,
        knowledge_base_dir=BASE_DIR / "knowledge_base",
        training_data_path=BASE_DIR / "training_data" / "examples.jsonl",
        schema_sql_path=BASE_DIR / "database" / "schema.sql",
    )


def get_postgres_dsn(settings: Optional[Settings] = None) -> str:
    s = settings or get_settings()
    return (
        f"host={s.postgres_host} port={s.postgres_port} "
        f"dbname={s.postgres_db} user={s.postgres_user} password={s.postgres_password}"
    )


def is_llm_configured() -> bool:
    s = get_settings()
    if s.llm_provider == "groq":
        key = s.groq_api_key
        return bool(key and not key.startswith("your_"))
    if s.llm_provider == "google":
        key = s.google_api_key
        return bool(key and not key.startswith("your_"))
    key = s.openai_api_key
    return bool(key and not key.startswith("your_"))


def get_active_llm_label() -> str:
    s = get_settings()
    if s.llm_provider == "groq":
        return f"Groq ({s.groq_model})"
    if s.llm_provider == "google":
        return f"Gemini ({s.gemini_model})"
    return f"OpenAI ({s.llm_model})"


def is_langsmith_enabled() -> bool:
    s = get_settings()
    return bool(s.langsmith_tracing and s.langsmith_api_key and not s.langsmith_api_key.startswith("your_"))


def get_chat_llm(temperature: float = 0.0):
    s = get_settings()
    if s.llm_provider == "groq":
        if not is_llm_configured():
            raise ConfigurationError(
                "GROQ_API_KEY is missing or still set to the placeholder value in .env. "
                "Add a Groq API key from https://console.groq.com/keys."
            )
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=s.groq_model,
            temperature=temperature,
            api_key=s.groq_api_key,
            timeout=30,
            max_retries=2,
        )

    if s.llm_provider == "google":
        if not is_llm_configured():
            raise ConfigurationError(
                "GOOGLE_API_KEY is missing or still set to the placeholder value in .env. "
                "Add a Gemini API key from https://aistudio.google.com/apikey."
            )
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=s.gemini_model,
            temperature=temperature,
            google_api_key=s.google_api_key,
            timeout=30,
            max_retries=2,
        )

    if not is_llm_configured():
        raise ConfigurationError(
            "OPENAI_API_KEY is missing or still set to the placeholder value in .env. "
            "Configure a valid OpenAI API key to run LLM extraction and RAG generation."
        )
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=s.llm_model,
        temperature=temperature,
        api_key=s.openai_api_key,
        timeout=30,
        max_retries=2,
    )


def get_embeddings():
    s = get_settings()
    if s.llm_provider == "groq":
        # Groq does not host an embeddings endpoint, so use free local HuggingFace embeddings.
        from langchain_community.embeddings import HuggingFaceEmbeddings

        return HuggingFaceEmbeddings(
            model_name="sentence-transformers/all-MiniLM-L6-v2",
        )

    if s.llm_provider == "google":
        if not is_llm_configured():
            raise ConfigurationError(
                "GOOGLE_API_KEY is missing or still set to the placeholder value in .env. "
                "Add a Gemini API key to build RAG embeddings."
            )
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        return GoogleGenerativeAIEmbeddings(
            model=s.gemini_embedding_model,
            google_api_key=s.google_api_key,
        )

    if not is_llm_configured():
        raise ConfigurationError(
            "OPENAI_API_KEY is missing or still set to the placeholder value in .env. "
            "Configure a valid OpenAI API key to build RAG embeddings."
        )
    from langchain_openai import OpenAIEmbeddings

    return OpenAIEmbeddings(
        model=s.embedding_model,
        api_key=s.openai_api_key,
    )
