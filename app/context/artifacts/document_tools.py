"""Tool that saves Markdown documents as artifacts (Markdown and/or PDF files).

Artifacts are files managed by the Runner's artifact service (GCS bucket, see
artifact_service_handler.py), scoped to app, user and session. Saving the same
filename again creates a new version. Users download them from the Artifacts
panel; agents read them back with ADK's built-in ``load_artifacts`` tool.

    save  → save_document()   (this module, via ToolContext.save_artifact)
    load  → load_artifacts    (ADK built-in tool)
"""

from __future__ import annotations

import asyncio
import re

import structlog
from google.adk.tools import ToolContext
from google.genai import types

from app.context.artifacts.markdown_pdf import markdown_to_pdf

logger = structlog.get_logger(__name__)

_MIME_TYPES = {
    "md": "text/markdown",
    "pdf": "application/pdf",
}


def _file_stem(title: str) -> str:
    """Turn a title into a safe file name stem, e.g. "Pitch: Snack-Drone!" → "pitch-snack-drone"."""
    stem = re.sub(r"[^\w]+", "-", title.lower(), flags=re.ASCII).strip("-")
    return stem[:80] or "document"


async def save_document(
    title: str,
    markdown: str,
    formats: list[str],
    tool_context: ToolContext,
) -> dict:
    """Save a document as a downloadable file in Markdown and/or PDF format.

    The files appear in the user's Artifacts panel. Saving a document with the
    same title again creates a new version of the file.

    Args:
        title: Short document title, also used as file name,
            e.g. "Pitch report SnackDrone" → pitch-report-snackdrone.md / .pdf
        markdown: The complete document content in Markdown
            (headings, paragraphs, lists, tables, bold and italic text).
        formats: The file formats to create: ["md"], ["pdf"] or ["md", "pdf"].
    """
    requested = [f.lower().lstrip(".") for f in formats] or ["md"]
    unknown = [f for f in requested if f not in _MIME_TYPES]
    if unknown:
        return {"status": "error", "message": f"Unsupported format(s) {unknown}; use 'md' or 'pdf'."}

    stem = _file_stem(title)
    saved: list[dict] = []
    for fmt in dict.fromkeys(requested):  # de-duplicate, keep order
        filename = f"{stem}.{fmt}"
        try:
            if fmt == "pdf":
                # PDF layout is CPU work – keep it off the event loop.
                data = await asyncio.to_thread(markdown_to_pdf, markdown, title)
            else:
                data = markdown.encode("utf-8")
            version = await tool_context.save_artifact(
                filename=filename,
                artifact=types.Part.from_bytes(data=data, mime_type=_MIME_TYPES[fmt]),
            )
        except Exception as e:
            logger.error("Failed to save artifact", filename=filename, error=str(e))
            return {"status": "error", "message": f"Could not save {filename}: {e}", "saved": saved}

        logger.info("Saved document artifact", filename=filename, version=version, bytes=len(data))
        saved.append({"filename": filename, "version": version})

    return {"status": "ok", "saved": saved}
