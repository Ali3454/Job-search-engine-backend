from pydantic import BaseModel
from typing import Optional


class Job(BaseModel):
    id: str
    title: str
    company: str
    location: str
    platform: str
    posted_date: Optional[str] = None
    salary_range: Optional[str] = None
    description: Optional[str] = None
    apply_url: str
    apply_form_url: Optional[str] = None  # direct application form (Greenhouse, Lever, Workday, etc.)
    is_direct_apply: bool = False          # True when apply_url goes straight to a form
    match_score: Optional[float] = None
    match_reason: Optional[str] = None
    category: Optional[str] = None        # A, B, or C
    is_remote: bool = False
    employment_type: Optional[str] = None


class JobSearchRequest(BaseModel):
    cv_text: str
    roles: list[str]
    location: str = "United States"
    platforms: list[str] = []


class JobRatingRequest(BaseModel):
    cv_analysis: str
    jobs: list[Job]


class JobRatingResponse(BaseModel):
    jobs: list[Job]
