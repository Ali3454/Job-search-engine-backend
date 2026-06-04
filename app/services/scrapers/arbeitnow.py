"""
Arbeitnow — free public API, no key required. US remote + global roles.
API docs: https://www.arbeitnow.com/api/job-board-api
"""
import hashlib
import logging
import re
import httpx
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, JSON_HEADERS

logger = logging.getLogger(__name__)

ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"


def _clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _match_role(title: str, role: str) -> bool:
    role_words = set(re.findall(r"\w+", role.lower())) - {"of", "the", "and", "or", "in", "at", "a"}
    title_lower = title.lower()
    matching = sum(1 for w in role_words if w in title_lower)
    return matching >= 1


class ArbeitnowScraper(BaseScraper):
    platform_name = "Arbeitnow"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        all_jobs: list[Job] = []
        seen_ids: set[str] = set()

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                # Arbeitnow doesn't support keyword filtering, fetch and filter locally
                for page in range(1, 4):  # Up to 3 pages
                    resp = await client.get(
                        ARBEITNOW_URL,
                        params={"page": page},
                        headers=JSON_HEADERS,
                    )
                    if resp.status_code != 200:
                        break

                    data = resp.json()
                    items = data.get("data", [])
                    if not items:
                        break

                    for item in items:
                        job_title = item.get("title", "")
                        # Filter by role relevance
                        if not _match_role(job_title, role):
                            continue

                        slug = item.get("slug", "")
                        job_id = hashlib.md5(slug.encode()).hexdigest()[:12]
                        if job_id in seen_ids:
                            continue
                        seen_ids.add(job_id)

                        description = _clean_html(item.get("description") or "")[:600]
                        apply_url = item.get("url") or f"https://www.arbeitnow.com/jobs/{slug}"
                        loc_str = item.get("location") or "Remote"
                        tags = item.get("tags", [])

                        all_jobs.append(Job(
                            id=job_id,
                            title=job_title,
                            company=item.get("company", {}).get("name", "") if isinstance(item.get("company"), dict) else "",
                            location=loc_str,
                            platform="Arbeitnow",
                            posted_date=str(item.get("created_at") or "")[:10] or None,
                            description=description,
                            apply_url=apply_url,
                            is_remote=bool(item.get("remote")),
                            employment_type=item.get("job_types", [None])[0] if item.get("job_types") else None,
                        ))

                        if len(all_jobs) >= 20:
                            break

                    if len(all_jobs) >= 20:
                        break

            logger.debug(f"[ARBEITNOW] '{role}' → {len(all_jobs)} jobs")
            return all_jobs
        except Exception as e:
            logger.debug(f"[ARBEITNOW] Request failed for '{role}': {e}")
            return []
