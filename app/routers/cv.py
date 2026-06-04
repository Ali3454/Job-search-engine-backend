import logging
from fastapi import APIRouter, UploadFile, File, HTTPException
from app.services.cv_parser import parse_cv
from app.models.cv import CVUploadResponse

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/upload", response_model=CVUploadResponse)
async def upload_cv(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    logger.info(f"[UPLOAD] Received file: {file.filename} ({file.content_type})")

    cv_text = await parse_cv(file)

    logger.info(f"[UPLOAD] Parsed successfully — {len(cv_text)} characters extracted")

    if len(cv_text) < 50:
        logger.warning(f"[UPLOAD] Very short CV text ({len(cv_text)} chars) — file may be empty or image-only")

    return CVUploadResponse(
        cv_text=cv_text,
        filename=file.filename,
        char_count=len(cv_text),
    )
