"""Artifact service handler – wraps ADK GcsArtifactService for the application.

Artifacts are files (uploads, generated Markdown/PDF documents) stored per
app, user and session, with a new version on every save:

    gs://<GOOGLE_CLOUD_STORAGE_BUCKET>/<app_name>/<user_id>/<session_id>/<filename>/<version>
    gs://<GOOGLE_CLOUD_STORAGE_BUCKET>/<app_name>/<user_id>/user/<filename>/<version>
                                       (filenames prefixed "user:" – shared by all sessions)

Backends:
    GcsArtifactService       default; persistent, shared by all Cloud Run instances.
    InMemoryArtifactService  fallback if the GCS client cannot be created (e.g. no
                             credentials locally); files are lost on restart.
"""

import structlog

from google.adk.artifacts import BaseArtifactService, GcsArtifactService, InMemoryArtifactService

from app import config

logger = structlog.get_logger(__name__)


class ArtifactServiceHandler:
    """Provides a configured GCS-backed artifact service.

    A single instance should be created at application startup and
    shared across all handlers / connections.
    """

    def __init__(self) -> None:
        self._service: BaseArtifactService
        try:
            # The service account only needs object permissions on the bucket
            # (roles/storage.objectUser), so the bucket is not probed here.
            self._service = GcsArtifactService(
                bucket_name=config.GOOGLE_CLOUD_STORAGE_BUCKET,
                project=config.GOOGLE_CLOUD_PROJECT,
            )
            logger.info(
                "Artifact service initialized",
                backend="gcs",
                bucket=config.GOOGLE_CLOUD_STORAGE_BUCKET,
            )
        except Exception:
            self._service = InMemoryArtifactService()
            logger.warning(
                "GCS artifact service unavailable – falling back to InMemoryArtifactService "
                "(artifacts are lost on restart)",
                exc_info=True,
            )

    @property
    def service(self) -> BaseArtifactService:
        """The underlying ADK artifact service (required by ``Runner``)."""
        return self._service


# ---------------------------------------------------------------------------
# Singleton – shared across all connections for the application lifetime.
# ---------------------------------------------------------------------------

artifact_service_handler = ArtifactServiceHandler()
