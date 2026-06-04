"""
The Muse — free public API, no key required. Good for US professional roles.
API docs: https://www.themuse.com/developers/api/v2
"""
import hashlib
import logging
import httpx
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, JSON_HEADERS

logger = logging.getLogger(__name__)

THEMUSE_URL = "https://www.themuse.com/api/public/jobs"

# Map role keywords → Muse category names (case-sensitive, exact API values)
KEYWORD_TO_CATEGORIES: list[tuple[list[str], list[str]]] = [
    # Engineering / hardware / embedded
    (["engineer", "engineering", "fpga", "embedded", "hardware", "firmware",
      "rf ", "antenna", "microwave", "signal", "dsp", "vlsi", "asic",
      "electrical", "mechanical", "circuit", "semiconductor"],
     ["Engineering", "Science"]),
    # Software
    (["software", "developer", "backend", "frontend", "fullstack", "devops",
      "cloud", "sre", "platform", "infrastructure"],
     ["Software Engineer", "Engineering"]),
    # Data / ML / AI
    (["data scientist", "machine learning", "ml ", "ai ", "deep learning",
      "nlp", "analytics", "analyst"],
     ["Data Science", "Analytics"]),
    # Sales / BD
    (["sales", "revenue", "account executive", "business development", "bd "],
     ["Sales", "Business Development", "Account Management"]),
    # Marketing
    (["marketing", "growth", "seo", "sem", "content", "brand"],
     ["Marketing and PR", "Advertising"]),
    # Product
    (["product manager", "product owner", "product lead"],
     ["Product", "Project Management"]),
    # Finance
    (["finance", "financial", "accounting", "cfo", "fp&a", "controller"],
     ["Finance", "Accounting"]),
    # Legal
    (["legal", "lawyer", "counsel", "compliance", "regulatory"],
     ["Legal"]),
    # HR
    (["human resources", "hr ", "recruiter", "talent", "people ops"],
     ["HR"]),
    # Operations
    (["operations", "ops ", "supply chain", "logistics"],
     ["Operations", "Project Management"]),
    # Executive / leadership
    (["ceo", "cto", "coo", "vp ", "svp", "evp", "director", "chief",
      "president", "officer"],
     ["Management", "Operations"]),
    # Design
    (["design", "ux", "ui ", "user experience", "visual"],
     ["Design and UX", "Art and Design"]),
]

DEFAULT_CATEGORIES = ["Engineering", "Science"]


def _get_categories(role: str) -> list[str]:
    role_lower = role.lower()
    for keywords, cats in KEYWORD_TO_CATEGORIES:
        if any(kw in role_lower for kw in keywords):
            return cats
    return DEFAULT_CATEGORIES


def _get_levels(role: str) -> list[str]:
    role_lower = role.lower()
    if any(w in role_lower for w in ["junior", "jr ", "entry", "intern", "graduate", "associate"]):
        return ["Entry Level", "Mid Level"]
    if any(w in role_lower for w in ["senior", "sr ", "lead", "principal", "staff"]):
        return ["Senior Level", "Mid Level"]
    if any(w in role_lower for w in ["vp", "svp", "evp", "director", "chief", "head of", "cro", "cto", "ceo"]):
        return ["Senior Level", "Management", "Director"]
    return ["Mid Level", "Senior Level"]


class TheMuseScraper(BaseScraper):
    platform_name = "TheMuse"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        categories = _get_categories(role)
        levels = _get_levels(role)

        all_jobs: list[Job] = []
        seen_ids: set[str] = set()

        for level in levels:
            params: dict = {
                "category": categories[:2],
                "level": level,
                "location": "United States",
                "page": 0,
                "descending": "true",
            }
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    resp = await client.get(THEMUSE_URL, params=params, headers=JSON_HEADERS)
                    if resp.status_code != 200:
                        continue
                    items = resp.json().get("results", [])
                    for job in self._build_jobs(items):
                        if job.id not in seen_ids:
                            seen_ids.add(job.id)
                            all_jobs.append(job)
            except Exception as e:
                logger.debug(f"[THEMUSE] Request failed level={level}: {e}")

        logger.debug(f"[THEMUSE] '{role}' ({categories[0]}, {levels}) → {len(all_jobs)} jobs")
        return all_jobs[:25]

    def _build_jobs(self, items: list) -> list[Job]:
        jobs = []
        for item in items:
            try:
                job_id = hashlib.md5(str(item.get("id", "")).encode()).hexdigest()[:12]
                company = (
                    item.get("company", {}).get("name", "")
                    if isinstance(item.get("company"), dict) else ""
                )
                locations = item.get("locations") or []
                loc_str = locations[0].get("name", "USA") if locations else "USA"

                # Only US locations
                if locations:
                    us_locs = [
                        l for l in locations
                        if any(kw in (l.get("name") or "").lower()
                               for kw in ["united states", "remote", ", ny", ", ca", ", tx",
                                          ", wa", ", il", ", ma", ", ga", ", fl", ", co",
                                          ", va", ", nc", ", oh", ", az", ", pa"])
                    ]
                    if not us_locs:
                        continue
                    loc_str = us_locs[0].get("name", loc_str)

                refs = item.get("refs") or {}
                apply_url = refs.get("landing_page") or f"https://www.themuse.com/jobs/{item.get('id', '')}"

                jobs.append(Job(
                    id=job_id,
                    title=item.get("name") or "",
                    company=company,
                    location=loc_str,
                    platform="TheMuse",
                    posted_date=str(item.get("publication_date") or "")[:10] or None,
                    description=(item.get("contents") or "")[:600],
                    apply_url=apply_url,
                    is_remote="remote" in loc_str.lower() or "flexible" in loc_str.lower(),
                    employment_type=item.get("type"),
                ))
            except Exception as e:
                logger.debug(f"[THEMUSE] Skipping item: {e}")
        return jobs
