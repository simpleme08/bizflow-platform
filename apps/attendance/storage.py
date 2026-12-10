import logging
import os
from time import perf_counter
from uuid import uuid4

from django.conf import settings
from django.core.files.storage import FileSystemStorage


logger = logging.getLogger(__name__)


def _unique_proof_name(name):
    """Give every attendance proof a collision-resistant object key."""
    stem, extension = os.path.splitext(name)
    return f"{stem}-{uuid4().hex}{extension.lower()}"


if settings.STORAGE_BACKEND == 's3':
    from storages.backends.s3 import S3Storage

    class AttendanceProofStorage(S3Storage):
        """Private S3 storage that skips HEAD checks for unique proof keys."""

        def __init__(self, *args, **kwargs):
            kwargs.setdefault('file_overwrite', True)
            super().__init__(*args, **kwargs)

        def _save(self, name, content):
            started = perf_counter()
            size = getattr(content, 'size', None)
            try:
                saved_name = super()._save(_unique_proof_name(name), content)
            except Exception:
                logger.warning(
                    'attendance_proof_storage_performance backend=s3 outcome=error bytes=%s duration_ms=%.1f',
                    size,
                    (perf_counter() - started) * 1000,
                )
                raise
            logger.info(
                'attendance_proof_storage_performance backend=s3 outcome=success bytes=%s duration_ms=%.1f',
                size,
                (perf_counter() - started) * 1000,
            )
            return saved_name
else:
    class AttendanceProofStorage(FileSystemStorage):
        """Local development equivalent for attendance proof uploads."""

        def _save(self, name, content):
            started = perf_counter()
            size = getattr(content, 'size', None)
            saved_name = super()._save(_unique_proof_name(name), content)
            logger.info(
                'attendance_proof_storage_performance backend=filesystem outcome=success bytes=%s duration_ms=%.1f',
                size,
                (perf_counter() - started) * 1000,
            )
            return saved_name
