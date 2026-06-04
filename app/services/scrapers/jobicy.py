"""
Jobicy — free public API, no key required. Remote jobs with US geo filter.
API docs: https://jobicy.com/jobs-rss-feed
"""
import hashlib
import logging
import re
import httpx
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, JSON_HEADERS

logger = logging.getLogger(__name__)

JOBICY_URL = "https://jobicy.com/api/v2/remote-jobs"

# Map role keywords to Jobicy industry slugs
KEYWORD_TO_INDUSTRY = [
    (["software", "developer", "backend", "frontend", "fullstack", "mobile",
      "ios", "android", "react", "python", "java", "typescript"],
     "programming"),
    (["devops", "sre", "cloud", "kubernetes", "docker", "infrastructure",
      "platform", "site reliability"],
     "devops"),
    (["data scientist", "machine learning", "ml", "ai ", "deep learning",
      "nlp", "data engineer", "data analyst", "analytics"],
     "data-science"),
    (["design", "ux", "ui ", "user experience", "figma", "product design"],
     "design"),
    (["marketing", "growth", "seo", "sem", "content", "brand", "social media"],
     "marketing"),
    (["sales", "account executive", "business development", "revenue"],
     "sales"),
    (["customer success", "customer support", "account manager", "customer service"],
     "customer-service"),
    (["finance", "financial", "accounting", "cfo", "fp&a", "controller"],
     "finance"),
    (["hr ", "human resources", "recruiter", "talent acquisition", "people ops"],
     "hr"),
    (["security", "cybersecurity", "infosec", "penetration"],
     "security"),
    (["product manager", "product owner", "product lead"],
     "product"),
    (["qa", "quality assurance", "testing", "test engineer"],
     "qa"),
    (["writer", "copywriter", "content", "editor", "documentation"],
     "writing"),
    (["engineer", "engineering", "hardware", "embedded", "electrical"],
     "programming"),
]

DEFAULT_INDUSTRY = "programming"


def _get_industry(role: str) -> str:
    role_lower = role.lower()
    for keywords, industry in KEYWORD_TO_INDUSTRY:
        if any(kw in role_lower for kw in keywords):
            return industry
    return DEFAULT_INDUSTRY


def _clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class JobicyScraper(BaseScraper):
    platform_name = "Jobicy"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        industry = _get_industry(role)
        params = {
            "count": 20,
            "geo": "usa",
            "industry": industry,
            "tag": role.split()[0].lower(),  # First meaningful word
        }
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(JOBICY_URL, params=params, headers=JSON_HEADERS)
                if resp.status_code != 200:
                    logger.debug(f"[JOBICY] HTTP {resp.status_code} for '{role}', retrying without tag")
                    # Retry with just geo and industry
                    params.pop("tag", None)
                    resp = await client.get(JOBICY_URL, params=params, headers=JSON_HEADERS)
                    if resp.status_code != 200:
                        return []

                data = resp.json()
                jobs_raw = data.get("jobs", [])
                if not jobs_raw:
                    # Last resort — no filters at all
                    resp = await client.get(
                        JOBICY_URL,
                        params={"count": 20, "geo": "usa"},
                        headers=JSON_HEADERS,
                    )
                    if resp.status_code == 200:
                        jobs_raw = resp.json().get("jobs", [])

                jobs = self._build_jobs(jobs_raw)
                logger.debug(f"[JOBICY] '{role}' (industry={industry}) → {len(jobs)} jobs")
                return jobs[:20]
        except Exception as e:
            logger.debug(f"[JOBICY] Request failed for '{role}': {e}")
            return []

    def _build_jobs(self, items: list) -> list[Job]:
        jobs = []
        for item in items:
            try:
                raw_id = str(item.get("id", ""))
                job_id = hashlib.md5(raw_id.encode()).hexdigest()[:12]

                # Salary parsing
                salary = None
                sal_min = item.get("annualSalaryMin")
                sal_max = item.get("annualSalaryMax")
                if sal_min and sal_max:
                    salary = f"${int(sal_min):,} – ${int(sal_max):,}"
                elif sal_min:
                    salary = f"${int(sal_min):,}+"

                description = _clean_html(item.get("jobDescription") or "")[:600]
                apply_url = item.get("url") or f"https://jobicy.com/jobs/{raw_id}"
                location_str = item.get("jobGeo") or item.get("jobRegion") or "Remote (USA)"

                jobs.append(Job(
                    id=job_id,
                    title=item.get("jobTitle") or "",
                    company=item.get("companyName") or "",
                    location=location_str,
                    platform="Jobicy",
                    posted_date=str(item.get("pubDate") or "")[:10] or None,
                    salary_range=salary,
                    description=description,
                    apply_url=apply_url,
                    is_remote=True,
                    employment_type=item.get("jobType"),
                ))
            except Exception as e:
                logger.debug(f"[JOBICY] Skipping item: {e}")
        return jobs
