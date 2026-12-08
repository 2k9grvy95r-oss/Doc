from fastapi import HTTPException, UploadFile

from ..ai import SUPPORTED, get_ai, media_type_for

MAX_FILE_BYTES = 30 * 1024 * 1024


def get_ai_factory():
    """Te vervangen in tests; geeft de functie die de AI-client maakt."""
    return get_ai


async def read_upload(file: UploadFile) -> tuple[str, str, bytes]:
    name = file.filename or "bestand"
    media = media_type_for(name)
    if media not in SUPPORTED:
        raise HTTPException(status_code=400, detail=f"{name}: enkel PDF, Word (.docx), Excel (.xlsx) of afbeeldingen")
    content = await file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail=f"{name} is groter dan 30 MB")
    if not content:
        raise HTTPException(status_code=400, detail=f"{name} is leeg")
    return name, media, content
