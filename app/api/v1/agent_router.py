"""Agent listing API – v1."""

import base64

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel

from app.agent_repo import list_agents
from app import config
from app.context.artifacts.artifact_service_handler import artifact_service_handler
from app.context.memory.memory_bank_handler import memory_bank_handler
from app.context.rag.rag_engine_handler import rag_engine_handler
from app.handlers.session_handler import session_handler

agent_router = APIRouter(prefix="/api/v1", tags=["agents"])


@agent_router.get("/agents")
async def get_agents() -> dict:
    """Return all registered agents and the current default."""
    return {"agents": list_agents(), "default": config.DEFAULT_AGENT_ID}


@agent_router.get("/artifacts")
async def get_artifacts(agent_id: str = Query(..., description="Agent ID")) -> dict:
    """Return all artifact filenames for the given agent's current session."""
    app_name = f"{agent_id}_app"
    session_id = session_handler._agent_session_mapping.get(agent_id)
    if not session_id:
        return {"artifacts": []}
    keys = await artifact_service_handler.service.list_artifact_keys(
        app_name=app_name,
        user_id=config.USER_ID,
        session_id=session_id,
    )
    return {"artifacts": keys}


@agent_router.get("/artifacts/download")
async def download_artifact(
    agent_id: str = Query(..., description="Agent ID"),
    filename: str = Query(..., description="Artifact filename"),
) -> Response:
    """Download a single artifact by filename."""
    app_name = f"{agent_id}_app"
    session_id = session_handler._agent_session_mapping.get(agent_id)
    if not session_id:
        return Response(content="No session found", status_code=404)

    part = await artifact_service_handler.service.load_artifact(
        app_name=app_name,
        user_id=config.USER_ID,
        session_id=session_id,
        filename=filename,
    )
    if part is None:
        return Response(content="Artifact not found", status_code=404)

    if part.text:
        data = part.text.encode("utf-8")
        mime = "text/plain"
    elif part.inline_data:
        data = part.inline_data.data
        mime = part.inline_data.mime_type or "application/octet-stream"
    else:
        return Response(content="Artifact has no content", status_code=404)

    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _shorten(value: object, limit: int = 300) -> str:
    """Return ``value`` as a string, truncated to ``limit`` characters."""
    text = value if isinstance(value, str) else repr(value)
    return text if len(text) <= limit else text[:limit] + f"… (+{len(text) - limit} chars)"


def _describe_part(part) -> dict:
    """Compact, JSON-friendly description of one event content part."""
    if part.text:
        return {"text": _shorten(part.text)}
    if part.function_call:
        return {"function_call": part.function_call.name, "args": _shorten(part.function_call.args)}
    if part.function_response:
        return {
            "function_response": part.function_response.name,
            "response": _shorten(part.function_response.response),
        }
    if part.file_data:
        return {"file": part.file_data.file_uri, "mime_type": part.file_data.mime_type}
    if part.inline_data:
        return {"inline_data": part.inline_data.mime_type, "bytes": len(part.inline_data.data or b"")}
    return {"other": _shorten(part.model_dump(exclude_none=True))}


@agent_router.get("/session")
async def get_session(agent_id: str = Query(..., description="Agent ID")) -> dict:
    """Debug view of the agent's current session: state and event history.

    State is shown as stored by the session service: session keys plus the
    merged ``user:`` and ``app:`` keys (``temp:`` keys are never persisted).
    """
    session_id = session_handler._agent_session_mapping.get(agent_id)
    if not session_id:
        return {"error": f"No session yet for agent '{agent_id}'."}

    session = await session_handler.service.get_session(
        app_name=f"{agent_id}_app",
        user_id=config.USER_ID,
        session_id=session_id,
    )
    if session is None:
        return {"error": f"Session '{session_id}' not found."}

    events = []
    for index, event in enumerate(session.events):
        entry: dict = {
            "index": index,
            "author": event.author,
            "invocation_id": event.invocation_id,
            "timestamp": event.timestamp,
            "parts": [_describe_part(p) for p in (event.content.parts or [])] if event.content else [],
        }
        if event.actions and event.actions.state_delta:
            entry["state_delta"] = event.actions.state_delta
        events.append(entry)

    return {
        "session_id": session.id,
        "app_name": session.app_name,
        "user_id": session.user_id,
        "last_update_time": session.last_update_time,
        "state": session.state,
        "event_count": len(events),
        "events": events,
    }


@agent_router.get("/memories")
async def get_memories(
    agent_id: str = Query(..., description="Agent ID"),
    query: str = Query("", description="Similarity search query; empty lists all memory facts"),
) -> dict:
    """Return memory facts for the given agent's user scope."""
    app_name = f"{agent_id}_app"
    try:
        if not query:
            memories = await memory_bank_handler.list_memories(app_name, config.USER_ID)
            return {"memories": memories}
        result = await memory_bank_handler.service.search_memory(
            app_name=app_name,
            user_id=config.USER_ID,
            query=query,
        )
        facts = [
            {
                "text": entry.content.parts[0].text if entry.content and entry.content.parts else "",
                "timestamp": entry.timestamp or "",
            }
            for entry in (result.memories or [])
        ]
        return {"memories": facts}
    except Exception as e:
        return {"memories": [], "error": str(e)}


# ── RAG corpus management ───────────────────────────────────────────────


@agent_router.get("/rag/files")
async def get_rag_files() -> dict:
    """List all files in the RAG corpus."""
    if not rag_engine_handler.available:
        return {"files": [], "error": "RAG engine not available"}
    return {"files": await rag_engine_handler.list_files()}


class RagImportRequest(BaseModel):
    gcs_uris: list[str]


@agent_router.post("/rag/import")
async def import_rag_files(body: RagImportRequest) -> dict:
    """Import files from GCS URIs into the RAG corpus."""
    if not rag_engine_handler.available:
        return {"status": "error", "message": "RAG engine not available"}
    return await rag_engine_handler.import_files(body.gcs_uris)


@agent_router.delete("/rag/files")
async def delete_rag_file(
    file_name: str = Query(..., description="RAG file resource name"),
) -> dict:
    """Delete a file from the RAG corpus."""
    if not rag_engine_handler.available:
        return {"status": "error", "message": "RAG engine not available"}
    return await rag_engine_handler.delete_file(file_name)
