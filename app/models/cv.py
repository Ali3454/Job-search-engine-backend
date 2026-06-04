from pydantic import BaseModel
from typing import Optional


class CVAnalysis(BaseModel):
    raw_text: str
    executive_summary: Optional[str] = None
    best_fit_roles: list[str] = []
    secondary_roles: list[str] = []
    avoid_roles: list[str] = []
    career_level: Optional[str] = None
    ats_score: Optional[float] = None
    full_analysis: Optional[str] = None


class CVUploadResponse(BaseModel):
    cv_text: str
    filename: str
    char_count: int
