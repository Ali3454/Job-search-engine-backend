"""
USAJobs.gov — official free government API for federal jobs.
Register at https://developer.usajobs.gov/apirequest/ to get a free API key.
"""
import hashlib
import httpx
from app.config import settings
from app.models.job import Job
from app.services.scrapers.base import BaseScraper

USAJOBS_URL = "https://data.usajobs.gov/api/search"


class USAJobsScraper(BaseScraper):
    platform_name = "USAJobs"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        if not settings.usajobs_api_key or not settings.usajobs_email:
            return []

        headers = {
            "Authorization-Key": settings.usajobs_api_key,
            "Email-Address": settings.usajobs_email,
            "User-Agent": "CVJobMatcher/1.0",
        }
        params = {
            "Keyword": role,
            "LocationName": location,
            "ResultsPerPage": 25,
            "SortField": "OpenDate",
            "SortDirection": "Desc",
        }

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(USAJOBS_URL, headers=headers, params=params)
                resp.raise_for_status()
                items = resp.json().get("SearchResult", {}).get("SearchResultItems", [])
        except Exception:
            return []

        jobs = []
        for item in items:
            pos = item.get("MatchedObjectDescriptor", {})
            job_id = hashlib.md5(pos.get("PositionID", "").encode()).hexdigest()[:12]

            salary_min = pos.get("PositionRemuneration", [{}])[0].get("MinimumRange", "")
            salary_max = pos.get("PositionRemuneration", [{}])[0].get("MaximumRange", "")
            salary = f"${float(salary_min):,.0f} – ${float(salary_max):,.0f}/yr" if salary_min and salary_max else None

            location_str = ", ".join(
                loc.get("LocationName", "") for loc in pos.get("PositionLocation", [])[:2]
            )

            jobs.append(
                Job(
                    id=job_id,
                    title=pos.get("PositionTitle", ""),
                    company=pos.get("OrganizationName", "U.S. Federal Government"),
                    location=location_str or location,
                    platform="USAJobs",
                    posted_date=(pos.get("PublicationStartDate") or "")[:10],
                    salary_range=salary,
                    description=(pos.get("QualificationSummary") or "")[:500],
                    apply_url=pos.get("ApplyURI", [""])[0] if pos.get("ApplyURI") else pos.get("PositionURI", ""),
                    is_remote="remote" in (pos.get("PositionScheduleType", "") or "").lower(),
                    employment_type=pos.get("PositionSchedule", [{}])[0].get("Name"),
                )
            )
        return jobs
