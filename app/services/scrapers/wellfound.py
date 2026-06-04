"""
Wellfound (formerly AngelList Talent) — startups, Web3, and tech roles.
Scrapes their public search page which uses Next.js SSR.
"""
import hashlib
import json
import re
import httpx
from bs4 import BeautifulSoup
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, BROWSER_HEADERS


class WellfoundScraper(BaseScraper):
    platform_name = "Wellfound"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        slug = re.sub(r"[^a-z0-9]+", "-", role.lower()).strip("-")
        url = f"https://wellfound.com/jobs?q={slug}&l=United+States"

        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                resp = await client.get(url, headers=BROWSER_HEADERS)
                soup = BeautifulSoup(resp.text, "lxml")

                next_data_tag = soup.find("script", {"id": "__NEXT_DATA__"})
                if next_data_tag and next_data_tag.string:
                    return self._parse_next_data(next_data_tag.string)

                # fallback: look for Apollo cache in page scripts
                for script in soup.find_all("script"):
                    if script.string and "jobListings" in script.string:
                        return self._parse_apollo_state(script.string)
        except Exception:
            pass

        return []

    def _parse_next_data(self, raw_json: str) -> list[Job]:
        try:
            data = json.loads(raw_json)
        except json.JSONDecodeError:
            return []

        # Walk through Next.js page props to find job listings
        page_props = data.get("props", {}).get("pageProps", {})
        listings = (
            page_props.get("jobListings")
            or page_props.get("jobs")
            or page_props.get("searchResults", {}).get("jobs", [])
        )
        if not listings:
            return []

        return self._build_jobs(listings)

    def _parse_apollo_state(self, script_text: str) -> list[Job]:
        match = re.search(r"window\.__APOLLO_STATE__\s*=\s*(\{.*?\});", script_text, re.DOTALL)
        if not match:
            return []
        try:
            state = json.loads(match.group(1))
        except json.JSONDecodeError:
            return []

        jobs = []
        for key, val in state.items():
            if key.startswith("JobListing:") and isinstance(val, dict):
                job_id = hashlib.md5(key.encode()).hexdigest()[:12]
                jobs.append(
                    Job(
                        id=job_id,
                        title=val.get("title", ""),
                        company=val.get("startupName", val.get("company", {}).get("name", "")),
                        location=val.get("locationNames", ["USA"])[0] if val.get("locationNames") else "USA",
                        platform="Wellfound",
                        posted_date=str(val.get("liveStartAt", ""))[:10],
                        salary_range=val.get("compensation"),
                        description=(val.get("description") or "")[:500],
                        apply_url=f"https://wellfound.com{val.get('slug', '')}",
                        is_remote=val.get("remote", False),
                    )
                )
        return jobs

    def _build_jobs(self, listings: list) -> list[Job]:
        jobs = []
        for item in listings:
            job_id = hashlib.md5(str(item.get("id", "")).encode()).hexdigest()[:12]
            startup = item.get("startup", {}) or {}
            jobs.append(
                Job(
                    id=job_id,
                    title=item.get("title", ""),
                    company=startup.get("name", item.get("company", "")),
                    location=(item.get("locationNames") or ["USA"])[0],
                    platform="Wellfound",
                    posted_date=str(item.get("liveStartAt", ""))[:10],
                    salary_range=item.get("compensation"),
                    description=(item.get("description") or "")[:500],
                    apply_url=f"https://wellfound.com/jobs/{item.get('id', '')}",
                    is_remote=item.get("remote", False),
                )
            )
        return jobs
