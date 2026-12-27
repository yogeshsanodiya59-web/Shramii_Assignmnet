from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from src.config import ConfigurationError, get_chat_llm, get_embeddings, get_settings
from src.models import RagAnswer


class _GroundedResponse(BaseModel):
    answer: str = Field(
        description=(
            "Answer grounded strictly in the provided knowledge base context. "
            "If the requested price, policy, or information is NOT explicitly stated in the context, "
            "clearly state that the information is unavailable and that the request will be escalated to a human supervisor."
        )
    )
    found_in_kb: bool = Field(
        description="True ONLY if the exact requested answer/price/policy is explicitly present in the context."
    )


def load_raw_knowledge_documents(kb_dir: Optional[Path] = None) -> list[dict[str, str]]:
    """Read raw markdown files from the local knowledge base directory."""
    directory = kb_dir or get_settings().knowledge_base_dir
    docs: list[dict[str, str]] = []
    for path in sorted(directory.glob("*.md")):
        docs.append({"source": path.name, "content": path.read_text(encoding="utf-8")})
    return docs


def _build_chunks(kb_dir: Path):
    from langchain_core.documents import Document
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=500,
        chunk_overlap=80,
        separators=["\n## ", "\n\n", "\n", " "],
    )
    raw_docs = load_raw_knowledge_documents(kb_dir)
    documents = [
        Document(page_content=d["content"], metadata={"source": d["source"]})
        for d in raw_docs
    ]
    return splitter.split_documents(documents)


@lru_cache(maxsize=1)
def _build_vector_store(kb_dir_str: str):
    from langchain_community.vectorstores import FAISS

    chunks = _build_chunks(Path(kb_dir_str))
    if not chunks:
        raise ConfigurationError(f"No markdown documents found in {kb_dir_str}.")
    embeddings = get_embeddings()
    return FAISS.from_documents(chunks, embeddings)


def answer_from_knowledge_base(question: str, k: int = 3) -> RagAnswer:
    """Retrieve relevant FAQ/price chunks and generate a strictly grounded answer."""
    settings = get_settings()
    vector_store = _build_vector_store(str(settings.knowledge_base_dir))
    retrieved_docs = vector_store.similarity_search(question, k=k)

    context_blocks = [
        f"[Source: {doc.metadata.get('source', 'unknown')}]\n{doc.page_content}"
        for doc in retrieved_docs
    ]
    context_text = "\n\n---\n\n".join(context_blocks)
    sources = sorted({str(doc.metadata.get("source", "unknown")) for doc in retrieved_docs})

    llm = get_chat_llm(temperature=0.0).with_structured_output(_GroundedResponse)
    system_prompt = (
        "You are Shramii's support knowledge assistant. "
        "Answer ONLY using the provided FAQ and price list context. "
        "Do NOT invent, estimate, or extrapolate prices, warranties, or policies. "
        "If the context says an item is not listed or does not explicitly contain the requested price/policy, "
        "set found_in_kb=false and politely inform the customer that a human supervisor will follow up."
    )
    result = llm.invoke(
        [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"Knowledge Base Context:\n{context_text}\n\nCustomer Question: {question}",
            },
        ]
    )

    return RagAnswer(
        question=question,
        answer=result.answer,
        found_in_kb=result.found_in_kb,
        needs_human=not result.found_in_kb,
        sources=sources,
        retrieved_chunks=[doc.page_content for doc in retrieved_docs],
    )
