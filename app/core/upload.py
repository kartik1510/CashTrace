"""Shared rule for uploaded files."""

from fastapi import HTTPException, UploadFile

MAX_BYTES = 5 * 1024 * 1024


def read_upload(file: UploadFile) -> bytes:
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="file is larger than 5 MB")
    return content


# Room for the multipart wrapping around the file.
MAX_BODY_BYTES = MAX_BYTES + 64 * 1024
