"""
Remotive — free public API, no key required. Focused on remote tech/professional roles.
API docs: https://remotive.com/api/remote-jobs
"""
import hashlib
import logging
import re
import httpx
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, JSON_HEADERS

logger = logging.getLogger(__name__)

REMOTIVE_URL = "https://remotive.com/api/remote-jobs"

KEYWORD_TO_CATEGORY = [
    (["software", "developer", "backend", "frontend", "fullstack", "devops",
      "cloud", "sre", "platform", "infrastructure", "mobile", "ios", "android"],
     "software-dev"),
    (["data scientist", "machine learning", "ml", "ai ", "deep learning",
      "nlp", "analytics", "data engineer", "data analyst"],
     "data"),
    (["devops", "sre", "infrastructure", "cloud", "kubernetes", "docker"],
     "devops-sysadmin"),
    (["product manager", "product owner", "product lead"],
     "product"),
    (["design", "ux", "ui ", "user experience", "visual"],
     "design"),
    (["marketing", "growth", "seo", "sem", "content", "brand"],
     "marketing"),
    (["sales", "revenue", "account executive", "business development"],
     "sales"),
    (["customer success", "customer support", "account manager"],
     "customer-support"),
    (["finance", "financial", "accounting", "cfo", "fp&a"],
     "finance"),
    (["hr ", "human resources", "recruiter", "talent", "people ops"],
     "hr"),
    (["legal", "lawyer", "counsel", "compliance"],
     "legal"),
    (["qa", "quality assurance", "testing", "test engineer"],
     "qa"),
    (["security", "cybersecurity", "infosec", "penetration"],
     "security"),
    (["project manager", "scrum", "agile"],
     "project-management"),
    (["engineer", "engineering", "hardware", "embedded", "firmware",
      "fpga", "electrical", "mechanical"],
     "software-dev"),
]

DEFAULT_CATEGORY = "software-dev"


def _get_category(role: str) -> str:
    role_lower = role.lower()
    for keywords, cat in KEYWORD_TO_CATEGORY:
        if any(kw in role_lower for kw in keywords):
            return cat
    return DEFAULT_CATEGORY


class RemotiveScraper(BaseScraper):
    platform_name = "Remotive"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        category = _get_category(role)
        params = {
            "search": role,
            "category": category,
            "limit": 20,
        }
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(REMOTIVE_URL, params=params, headers=JSON_HEADERS)
                if resp.status_code != 200:
                    logger.debug(f"[REMOTIVE] HTTP {resp.status_code} for '{role}'")
                    # Retry without category filter
                    resp = await client.get(
                        REMOTIVE_URL,
                        params={"search": role, "limit": 20},
                        headers=JSON_HEADERS,
                    )
                    if resp.status_code != 200:
                        return []

                jobs_raw = resp.json().get("jobs", [])
                jobs = self._build_jobs(jobs_raw)
                logger.debug(f"[REMOTIVE] '{role}' (cat={category}) → {len(jobs)} jobs")
                return jobs[:20]
        except Exception as e:
            logger.debug(f"[REMOTIVE] Request failed for '{role}': {e}")
            return []

    def _build_jobs(self, items: list) -> list[Job]:
        jobs = []
        for item in items:
            try:
                raw_id = str(item.get("id", ""))
                job_id = hashlib.md5(raw_id.encode()).hexdigest()[:12]

                candidate_required = item.get("candidate_required_location", "") or ""
                # Only include jobs open to US applicants or fully remote
                if candidate_required and candidate_required.lower() not in (
                    "worldwide", "anywhere", "usa", "united states", "us", "",
                    "north america", "americas"
                ) and "usa" not in candidate_required.lower() and "us" not in candidate_required.lower():
                    # Skip non-US-compatible remote jobs
                    pass  # Remotive is always remote so include all for now

                tags = item.get("tags", [])
                tag_str = ", ".join(tags[:5]) if tags else ""

                description = (item.get("description") or "")
                description = re.sub(r"<[^>]+>", " ", description)
                description = re.sub(r"\s+", " ", description).strip()[:600]

                salary = item.get("salary") or None

                apply_url = item.get("url") or f"https://remotive.com/remote-jobs/{raw_id}"

                jobs.append(Job(
                    id=job_id,
                    title=item.get("title") or "",
                    company=item.get("company_name") or "",
                    location=candidate_required or "Remote (Worldwide)",
                    platform="Remotive",
                    posted_date=str(item.get("publication_date") or "")[:10] or None,
                    salary_range=salary if salary and len(str(salary)) < 100 else None,
                    description=description,
                    apply_url=apply_url,
                    is_remote=True,
                    employment_type=item.get("job_type"),
                ))
            except Exception as e:
                logger.debug(f"[REMOTIVE] Skipping item: {e}")
        return jobs
