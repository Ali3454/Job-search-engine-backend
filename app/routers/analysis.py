import logging
import time
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.services.claude_service import analyze_cv
from app.models.cv import CVAnalysis

logger = logging.getLogger(__name__)
router = APIRouter()


class AnalyzeRequest(BaseModel):
    cv_text: str


@router.post("/analyze", response_model=CVAnalysis)
async def analyze(body: AnalyzeRequest):
    char_count = len(body.cv_text) if body.cv_text else 0
    logger.info(f"[ANALYZE] Received CV text — {char_count} characters")

    if not body.cv_text or char_count < 50:
        logger.warning(f"[ANALYZE] Rejected — CV text too short ({char_count} chars)")
        raise HTTPException(status_code=400, detail=f"CV text too short to analyze ({char_count} chars). Make sure the file was parsed correctly.")

    logger.info("[ANALYZE] Sending to Claude API...")
    start = time.time()

    result = await analyze_cv(body.cv_text)

    elapsed = time.time() - start
    logger.info(f"[ANALYZE] Claude responded in {elapsed:.1f}s — roles found: {result.best_fit_roles}")

    return result
