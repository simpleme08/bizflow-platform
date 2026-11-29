from django.conf import settings
from django.core.files.storage import FileSystemStorage


if settings.STORAGE_BACKEND == 's3':
    from storages.backends.s3 import S3Storage

    class AttendanceProofStorage(S3Storage):
        """Private S3 storage that skips HEAD checks for unique proof keys."""

        def __init__(self, *args, **kwargs):
            kwargs.setdefault('file_overwrite', True)
            super().__init__(*args, **kwargs)
else:
    class AttendanceProofStorage(FileSystemStorage):
        """Local development equivalent for attendance proof uploads."""
