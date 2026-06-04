"""
JSearch via RapidAPI — covers LinkedIn, Indeed, ZipRecruiter, Glassdoor.
Free tier: 500 requests/month. Sign up at rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch
"""
import hashlib
import logging
import httpx
from app.config import settings
from app.models.job import Job
from app.services.scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

JSEARCH_URL = "https://jsearch.p.rapidapi.com/search"

PLATFORM_MAP = {
    "linkedin": "LinkedIn",
    "indeed": "Indeed",
    "ziprecruiter": "ZipRecruiter",
    "glassdoor": "Glassdoor",
    "monster": "Monster",
    "careerbuilder": "CareerBuilder",
}

# ATS domains that indicate a direct application form
DIRECT_APPLY_DOMAINS = (
    "greenhouse.io", "lever.co", "workday.com", "myworkdayjobs.com",
    "taleo.net", "icims.com", "smartrecruiters.com", "jobvite.com",
    "ashbyhq.com", "rippling.com", "bamboohr.com", "breezy.hr",
    "recruitee.com", "workable.com",
)


def _is_direct_apply(url: str) -> bool:
    return any(domain in (url or "") for domain in DIRECT_APPLY_DOMAINS)


def _build_location(item: dict) -> str:
    city = item.get("job_city") or ""
    state = item.get("job_state") or ""
    country = item.get("job_country") or ""
    if city and state:
        return f"{city}, {state}"
    if city:
        return city
    if state:
        return state
    if country:
        return country
    return "USA"


class JSearchScraper(BaseScraper):
    platform_name = "JSearch"

    def __init__(self, target_platforms: list[str] | None = None):
        self.target_platforms = [p.lower() for p in (target_platforms or [])]

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        if not settings.rapidapi_key:
            logger.warning("[JSEARCH] RAPIDAPI_KEY not set — skipping")
            return []

        params = {
            "query": f"{role} in {location}",
            "page": "1",
            "num_pages": "5",   # 5 pages × ~10 results = up to 50 per role
            "country": "us",
            "date_posted": "month",
            "language": "en",
            "remote_jobs_only": "false",
        }
        headers = {
            "X-RapidAPI-Key": settings.rapidapi_key,
            "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
        }

        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(JSEARCH_URL, params=params, headers=headers)
                resp.raise_for_status()
                data = resp.json().get("data", [])
        except httpx.HTTPStatusError as e:
            logger.warning(f"[JSEARCH] HTTP {e.response.status_code} for '{role}'")
            return []
        except Exception as e:
            logger.warning(f"[JSEARCH] Request failed for '{role}': {e}")
            return []

        jobs = []
        for item in data:
            try:
                platform_raw = (item.get("job_publisher") or "").lower()
                platform_label = PLATFORM_MAP.get(platform_raw, item.get("job_publisher") or "JSearch")

                if self.target_platforms and platform_raw not in self.target_platforms:
                    continue

                job_id = hashlib.md5(
                    (str(item.get("job_id", "")) + platform_label).encode()
                ).hexdigest()[:12]

                salary = None
                min_s = item.get("job_min_salary")
                max_s = item.get("job_max_salary")
                if min_s is not None and max_s is not None:
                    period = item.get("job_salary_period") or "yearly"
                    salary = f"${float(min_s):,.0f} – ${float(max_s):,.0f} {period}"

                apply_url = item.get("job_apply_link") or item.get("job_url") or ""
                apply_form = item.get("job_apply_link") if _is_direct_apply(item.get("job_apply_link") or "") else None

                jobs.append(
                    Job(
                        id=job_id,
                        title=item.get("job_title") or "",
                        company=item.get("employer_name") or "",
                        location=_build_location(item),
                        platform=platform_label,
                        posted_date=(item.get("job_posted_at_datetime_utc") or "")[:10] or None,
                        salary_range=salary,
                        description=(item.get("job_description") or "")[:600],
                        apply_url=apply_url,
                        apply_form_url=apply_form,
                        is_direct_apply=_is_direct_apply(apply_url),
                        is_remote=bool(item.get("job_is_remote", False)),
                        employment_type=item.get("job_employment_type"),
                    )
                )
            except Exception as e:
                logger.warning(f"[JSEARCH] Skipping item due to parse error: {e}")
                continue

        return jobs
