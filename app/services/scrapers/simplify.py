"""
Simplify Jobs (simplifyjobs.com) — AI-powered aggregator, strong for tech/entry-level.
Tries multiple API endpoints and falls back to HTML parsing.
"""
import hashlib
import json
import logging
import urllib.parse
import httpx
from bs4 import BeautifulSoup
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, BROWSER_HEADERS, JSON_HEADERS

logger = logging.getLogger(__name__)

# Known Simplify API endpoints to try (they update these periodically)
SIMPLIFY_ENDPOINTS = [
    ("POST", "https://simplify.jobs/api/jobs/search"),
    ("POST", "https://simplify.jobs/api/v2/jobs/search"),
    ("GET",  "https://simplify.jobs/api/jobs?q={q}&location=United+States&limit=20"),
    ("GET",  "https://simplify.jobs/api/v1/jobs?search={q}&limit=20"),
]


class SimplifyScraper(BaseScraper):
    platform_name = "Simplify"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        q = urllib.parse.quote_plus(role)

        # Try API endpoints first
        for method, url_tpl in SIMPLIFY_ENDPOINTS:
            url = url_tpl.format(q=q)
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    if method == "POST":
                        resp = await client.post(
                            url,
                            json={"query": role, "location": "United States", "page": 1, "pageSize": 20},
                            headers=JSON_HEADERS,
                        )
                    else:
                        resp = await client.get(url, headers=JSON_HEADERS)

                    if resp.status_code not in (200, 201):
                        continue

                    data = resp.json()
                    items = (
                        data.get("jobs") or data.get("results") or
                        data.get("data") or (data if isinstance(data, list) else [])
                    )
                    if items:
                        logger.debug(f"[SIMPLIFY] API {url} returned {len(items)} items")
                        return self._build_jobs(items)
            except Exception:
                continue

        # Fallback: scrape HTML page and parse __NEXT_DATA__
        return await self._scrape_html(role, q)

    async def _scrape_html(self, role: str, q_encoded: str) -> list[Job]:
        url = f"https://simplify.jobs/jobs?search={q_encoded}&location=United+States"
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                resp = await client.get(url, headers=BROWSER_HEADERS)
                soup = BeautifulSoup(resp.text, "lxml")

                # Try __NEXT_DATA__
                next_tag = soup.find("script", {"id": "__NEXT_DATA__"})
                if next_tag and next_tag.string:
                    page_data = json.loads(next_tag.string)
                    page_props = page_data.get("props", {}).get("pageProps", {})
                    items = (
                        page_props.get("jobs") or
                        page_props.get("initialJobs") or
                        page_props.get("jobListings") or
                        page_props.get("results", {}).get("jobs", [])
                    )
                    if items:
                        return self._build_jobs(items)

                # Try JSON-LD structured data
                jobs = []
                for script in soup.find_all("script", {"type": "application/ld+json"}):
                    try:
                        ld = json.loads(script.string or "")
                        listings = [ld] if ld.get("@type") == "JobPosting" else (
                            [i for i in ld if isinstance(i, dict) and i.get("@type") == "JobPosting"]
                            if isinstance(ld, list) else []
                        )
                        for item in listings:
                            job_id = hashlib.md5((item.get("url", "") + item.get("title", "")).encode()).hexdigest()[:12]
                            jobs.append(Job(
                                id=job_id,
                                title=item.get("title", ""),
                                company=item.get("hiringOrganization", {}).get("name", ""),
                                location=item.get("jobLocation", {}).get("address", {}).get("addressLocality", "USA"),
                                platform="Simplify",
                                posted_date=str(item.get("datePosted", ""))[:10] or None,
                                description=(item.get("description") or "")[:600],
                                apply_url=item.get("url", url),
                                apply_form_url=item.get("url") if any(d in (item.get("url") or "") for d in ("greenhouse", "lever", "workday", "ashby")) else None,
                                is_remote=item.get("jobLocationType") == "TELECOMMUTE",
                                employment_type=item.get("employmentType"),
                            ))
                    except Exception:
                        continue
                return jobs
        except Exception as e:
            logger.debug(f"[SIMPLIFY] HTML scrape failed: {e}")
            return []

    def _build_jobs(self, items: list) -> list[Job]:
        jobs = []
        for item in items:
            try:
                raw_id = item.get("id") or item.get("_id") or item.get("jobId") or ""
                job_id = hashlib.md5(str(raw_id).encode()).hexdigest()[:12]

                company = item.get("company", {}) if isinstance(item.get("company"), dict) else {}
                company_name = company.get("name") or item.get("companyName") or item.get("employer") or ""

                salary = None
                if item.get("salaryMin") and item.get("salaryMax"):
                    salary = f"${int(item['salaryMin']):,} – ${int(item['salaryMax']):,}"

                apply_url = item.get("applyUrl") or item.get("url") or item.get("applicationUrl") or f"https://simplify.jobs/jobs/{raw_id}"

                jobs.append(Job(
                    id=job_id,
                    title=item.get("title") or item.get("jobTitle") or "",
                    company=company_name,
                    location=item.get("location") or item.get("locationName") or "USA",
                    platform="Simplify",
                    posted_date=str(item.get("postedAt") or item.get("datePosted") or "")[:10] or None,
                    salary_range=salary,
                    description=(item.get("description") or "")[:600],
                    apply_url=apply_url,
                    apply_form_url=apply_url if any(d in apply_url for d in ("greenhouse", "lever", "workday", "ashby", "icims")) else None,
                    is_direct_apply=bool(item.get("simplifyApply") or item.get("directApply")),
                    is_remote=bool(item.get("isRemote") or item.get("remote")),
                    employment_type=item.get("employmentType"),
                ))
            except Exception as e:
                logger.debug(f"[SIMPLIFY] Skipping item: {e}")
                continue
        return jobs
