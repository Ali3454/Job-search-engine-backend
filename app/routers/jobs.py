import logging
import time
from fastapi import APIRouter
from pydantic import BaseModel
from app.models.job import Job
from app.services.job_aggregator import aggregate_jobs, ALL_PLATFORMS
from app.services.claude_service import rate_jobs

logger = logging.getLogger(__name__)
router = APIRouter()


class SearchRequest(BaseModel):
    roles: list[str]
    location: str = "United States"
    platforms: list[str] = []


class RateRequest(BaseModel):
    cv_analysis: str
    jobs: list[dict]


@router.post("/search", response_model=list[Job])
async def search_jobs(body: SearchRequest):
    if not body.roles:
        return []

    logger.info(f"[JOBS] Search request — {len(body.roles)} roles, platforms: {body.platforms or 'all'}")
    t0 = time.time()

    jobs = await aggregate_jobs(
        roles=body.roles[:5],
        location=body.location,
        platforms=body.platforms or [],
    )

    logger.info(f"[JOBS] Returning {len(jobs)} jobs in {time.time()-t0:.1f}s")
    return jobs


@router.post("/rate", response_model=list[dict])
async def rate(body: RateRequest):
    if not body.jobs:
        return []

    logger.info(f"[JOBS] Rating {len(body.jobs)} jobs with Claude...")
    t0 = time.time()

    rated = await rate_jobs(body.cv_analysis, body.jobs)

    logger.info(f"[JOBS] Rating done in {time.time()-t0:.1f}s")
    return rated


@router.get("/platforms")
async def get_platforms():
    return {"platforms": ALL_PLATFORMS}
