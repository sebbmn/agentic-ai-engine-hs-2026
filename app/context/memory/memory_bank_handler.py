"""Memory bank handler – wraps ADK VertexAiMemoryBankService for the application.

Memory backends:
    VertexAiMemoryBankService  Agent Platform Memory Bank (default). An LLM extracts
                               facts from conversations; persistent, shared by all
                               Cloud Run instances, searched by similarity.
    InMemoryMemoryService      Fallback if Memory Bank is unavailable (e.g.
                               GOOGLE_GENAI_USE_ENTERPRISE=FALSE). Stores raw chat
                               events, keyword search, lost on restart.

Memories are scoped by ``app_name`` (one per agent, ``<agent>_app``) and ``user_id``.
"""

from __future__ import annotations

import agentplatform
import structlog

from google.adk.memory import BaseMemoryService, InMemoryMemoryService, VertexAiMemoryBankService

from app import config
from app.context.agent_engine import get_agent_engine_id

logger = structlog.get_logger(__name__)

# Memory Bank returns at most 100 memories per page.
_PAGE_SIZE = 100


class MemoryBankHandler:
    """Provides the memory service shared by all runners.

    Initialisation is best-effort: if the Agent Runtime cannot be resolved
    (e.g. region not supported, Agent Platform disabled), the handler logs a
    warning and falls back to ``InMemoryMemoryService``.
    """

    def __init__(self) -> None:
        self._agent_engine_id: str | None = None
        self._service: BaseMemoryService
        try:
            self._agent_engine_id = get_agent_engine_id()
            self._service = VertexAiMemoryBankService(
                project=config.GOOGLE_CLOUD_PROJECT,
                location=config.MEMORY_BANK_LOCATION,
                agent_engine_id=self._agent_engine_id,
            )
            logger.info(
                "Memory bank service initialized",
                project=config.GOOGLE_CLOUD_PROJECT,
                location=config.MEMORY_BANK_LOCATION,
                agent_engine_id=self._agent_engine_id,
            )
        except Exception:
            self._service = InMemoryMemoryService()
            logger.warning(
                "Memory bank unavailable – falling back to InMemoryMemoryService "
                "(memories are lost on restart)",
                exc_info=True,
            )

    @property
    def service(self) -> BaseMemoryService:
        """The underlying ADK memory service (passed to ``Runner``)."""
        return self._service

    @property
    def is_memory_bank(self) -> bool:
        """True if backed by Agent Platform Memory Bank (not the in-memory fallback)."""
        return isinstance(self._service, VertexAiMemoryBankService)

    async def list_memories(self, app_name: str, user_id: str) -> list[dict]:
        """Return all memory facts of *user_id* in *app_name* (newest first).

        ADK's ``search_memory`` always runs a similarity search, which returns
        only the top few matches. Listing everything needs Memory Bank's
        "simple retrieval", so we call the Agent Platform client directly.

        Raises:
            RuntimeError: If the in-memory fallback is active (it has no facts to list).
        """
        if not self.is_memory_bank:
            raise RuntimeError("Listing memories requires Agent Platform Memory Bank")

        client = agentplatform.Client(
            project=config.GOOGLE_CLOUD_PROJECT,
            location=config.MEMORY_BANK_LOCATION,
        ).aio
        pager = await client.memory_banks.memories.retrieve(
            name=f"reasoningEngines/{self._agent_engine_id}",
            scope={"app_name": app_name, "user_id": user_id},
            simple_retrieval_params={"page_size": _PAGE_SIZE},
        )

        facts: list[dict] = []
        async for retrieved in pager:
            memory = retrieved.memory
            if memory is None or not memory.fact:
                continue
            update_time = memory.update_time or memory.create_time
            facts.append({
                "text": memory.fact,
                "timestamp": update_time.isoformat() if update_time else "",
            })
        facts.sort(key=lambda f: f["timestamp"], reverse=True)
        return facts


# ---------------------------------------------------------------------------
# Singleton – shared across all connections for the application lifetime.
# ---------------------------------------------------------------------------

memory_bank_handler = MemoryBankHandler()
