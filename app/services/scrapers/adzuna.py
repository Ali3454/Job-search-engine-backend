"""
Adzuna — free job search API, aggregates CareerBuilder and many US boards.
Register free at https://developer.adzuna.com/ — 1000 req/day free.
"""
import hashlib
import logging
import urllib.parse
import httpx
from app.config import settings
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, JSON_HEADERS

logger = logging.getLogger(__name__)

ADZUNA_URL = "https://api.adzuna.com/v1/api/jobs/us/search/1"


class AdzunaScraper(BaseScraper):
    platform_name = "Adzuna"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        if not settings.adzuna_app_id or not settings.adzuna_app_key:
            logger.debug("[ADZUNA] No credentials — skipping")
            return []

        params = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_app_key,
            "what": role,
            "where": "united states",
            "results_per_page": "20",
            "sort_by": "date",
            "content-type": "application/json",
            "max_days_old": "30",
        }

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(ADZUNA_URL, params=params, headers=JSON_HEADERS)
                resp.raise_for_status()
                items = resp.json().get("results", [])
        except Exception as e:
            logger.debug(f"[ADZUNA] Request failed: {e}")
            return []

        jobs = []
        for item in items:
            try:
                job_id = hashlib.md5(str(item.get("id", "")).encode()).hexdigest()[:12]
                loc = item.get("location", {})
                loc_str = ", ".join(loc.get("display_name", "").split(",")[:2]) if loc else "USA"

                salary = None
                mn = item.get("salary_min")
                mx = item.get("salary_max")
                if mn and mx:
                    salary = f"${float(mn):,.0f} – ${float(mx):,.0f}/yr"

                apply_url = item.get("redirect_url") or item.get("url") or ""

                jobs.append(Job(
                    id=job_id,
                    title=item.get("title") or "",
                    company=item.get("company", {}).get("display_name") or "",
                    location=loc_str,
                    platform="Adzuna",
                    posted_date=str(item.get("created") or "")[:10] or None,
                    salary_range=salary,
                    description=(item.get("description") or "")[:600],
                    apply_url=apply_url,
                    is_remote="remote" in (item.get("title") or "").lower() or "remote" in (item.get("description") or "").lower(),
                    employment_type=item.get("contract_type"),
                ))
            except Exception as e:
                logger.debug(f"[ADZUNA] Skipping item: {e}")
                continue
        return jobs
