"""
RemoteOK — completely free public API, no key needed. Remote-first US jobs.
Endpoint: https://remoteok.com/api (public, no auth required)
"""
import hashlib
import logging
import httpx
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, JSON_HEADERS

logger = logging.getLogger(__name__)

REMOTEOK_URL = "https://remoteok.com/api"


class RemoteOKScraper(BaseScraper):
    platform_name = "RemoteOK"

    # Words that don't help as RemoteOK tags
    _STOP_WORDS = {"of", "the", "and", "in", "for", "a", "an", "at", "to"}

    def _role_to_tags(self, role: str) -> str:
        """Convert 'VP of Enterprise Sales' → 'sales,enterprise' for RemoteOK tag search."""
        words = [
            w.lower() for w in role.replace("-", " ").replace("/", " ").split()
            if w.lower() not in self._STOP_WORDS and len(w) > 2
        ]
        # Prioritize job-function words over seniority words
        priority = [w for w in words if w not in ("vp", "svp", "evp", "chief", "senior", "director", "head")]
        tags = priority[:2] if priority else words[:2]
        return "+".join(tags) if tags else "sales"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        tags = self._role_to_tags(role)
        url = f"{REMOTEOK_URL}?tags={tags}"
        logger.debug(f"[REMOTEOK] Searching tags: {tags}")

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(url, headers={**JSON_HEADERS, "User-Agent": "CVJobMatcher/1.0"})
                resp.raise_for_status()
                raw = resp.json()
                # First element is a metadata object, skip it
                items = [i for i in raw if isinstance(i, dict) and i.get("id")]
        except Exception as e:
            logger.debug(f"[REMOTEOK] Request failed: {e}")
            return []

        jobs = []
        for item in items[:20]:
            try:
                # Filter to USA-mentioned jobs when possible
                desc = (item.get("description") or "").lower()
                loc_tags = " ".join(item.get("tags") or []).lower()
                if "only" in desc and "us" not in desc and "united states" not in desc:
                    continue  # skip non-US restricted roles

                job_id = hashlib.md5(str(item.get("id", "")).encode()).hexdigest()[:12]

                salary = None
                mn = item.get("salary_min")
                mx = item.get("salary_max")
                if mn and mx:
                    salary = f"${int(mn):,} – ${int(mx):,}/yr"

                apply_url = item.get("apply_url") or item.get("url") or f"https://remoteok.com/remote-jobs/{item.get('id', '')}"

                jobs.append(Job(
                    id=job_id,
                    title=item.get("position") or "",
                    company=item.get("company") or "",
                    location="Remote (USA)",
                    platform="RemoteOK",
                    posted_date=str(item.get("date") or "")[:10] or None,
                    salary_range=salary,
                    description=(item.get("description") or "")[:600],
                    apply_url=apply_url,
                    is_remote=True,
                    employment_type="Full-time",
                ))
            except Exception as e:
                logger.debug(f"[REMOTEOK] Skipping item: {e}")
                continue
        return jobs
