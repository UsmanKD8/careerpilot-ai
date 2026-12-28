"""Input validation helpers that do not fit in a Pydantic schema."""
import re
from pathlib import PurePosixPath
from urllib.parse import unquote

from app.utils.exceptions import AppError


def safe_filename(raw):
    """Decode the X-Filename header and keep only a harmless base name (no folders, no odd characters)."""
    name = PurePosixPath(unquote(raw or "").replace("\\", "/")).name
    name = re.sub(r"[^\w .()-]", "_", name).strip(" .")[:120]
    # Stop if no usable file name is left
    if not name:
        raise AppError("Send the file name in the X-Filename header.", "INVALID_FILE")
    return name
