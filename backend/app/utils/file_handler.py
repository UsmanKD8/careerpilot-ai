"""Reading uploads safely: size limit while streaming, nothing written to disk."""
import logging
import re

from app.config import settings
from app.utils.exceptions import AppError

logger = logging.getLogger("careerpilot")
_SENSITIVE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\+?\d[\d\s().-]{7,}\d")


class RedactFilter(logging.Filter):
    """Removes emails and phone numbers from log lines. Resume text itself is never logged."""
    # Hide emails and phone numbers in a log line
    def filter(self, record):
        record.msg = _SENSITIVE.sub("[redacted]", str(record.getMessage()))
        record.args = ()
        return True


logger.addFilter(RedactFilter())


async def read_limited(request):
    """Read the raw request body but stop as soon as it exceeds the 5 MB limit.
    The upload stays in memory only, so there is no temporary file to clean up."""
    declared = request.headers.get("content-length", "0")
    # Reject early if the declared size is over 5 MB
    if declared.isdigit() and int(declared) > settings.max_upload_bytes:
        raise AppError("File is larger than 5 MB.", "FILE_TOO_LARGE", 413)
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        # Stop reading once the file passes 5 MB
        if size > settings.max_upload_bytes:
            raise AppError("File is larger than 5 MB.", "FILE_TOO_LARGE", 413)
        chunks.append(chunk)
    return b"".join(chunks)
