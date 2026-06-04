"""
Dice.com scraper — tech, IT, cybersecurity, data science roles.
Dice renders search results client-side; we use their internal search API
discovered from browser network inspection.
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

# Dice internal search API — discovered via browser DevTools network tab
# Pattern: XHR request made by dice.com frontend on every search
DICE_API_URLS = [
    "https://job-search-api.samsungaustin.com/v1/search",
    "https://api.dice.com/api/rest/jobsearch/v2",
]

DICE_FIELDS = (
    "id,positionTitle,companyPageUrl,companyLogoUrl,postedDate,modifiedDate,"
    "locations,baseSalary,employmentType,workFromHomeAvailability,skills,"
    "jobDescription"
)


class DiceScraper(BaseScraper):
    platform_name = "Dice"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        # Try API first (fastest, most reliable)
        jobs = await self._try_api(role)
        if jobs:
            logger.info(f"[DICE] API '{role}' → {len(jobs)} jobs")
            return jobs

        # Fallback: parse __NEXT_DATA__ from search page
        jobs = await self._try_search_page(role)
        logger.info(f"[DICE] HTML '{role}' → {len(jobs)} jobs")
        return jobs

    async def _try_api(self, role: str) -> list[Job]:
        q = urllib.parse.quote_plus(role)
        params_variants = [
            # samsungaustin (Dice backend)
            {
                "q": role,
                "countryCode2": "US",
                "radius": "30",
                "radiusUnit": "mi",
                "page": "1",
                "pageSize": "20",
                "fields": DICE_FIELDS,
                "filters.postedDate": "ONE_MONTH",
                "language": "en",
                "eid": "dice",
            },
            # Alternative parameter format
            {
                "q": role,
                "location": "United States",
                "countryCode": "US",
                "page": "1",
                "pageSize": "20",
                "postedDate": "ONE_MONTH",
            },
        ]

        for base_url in DICE_API_URLS:
            for params in params_variants:
                try:
                    async with httpx.AsyncClient(timeout=15) as client:
                        resp = await client.get(
                            base_url,
                            params=params,
                            headers={**JSON_HEADERS, "Referer": "https://www.dice.com/"},
                        )
                        logger.info(f"[DICE] API {base_url} → HTTP {resp.status_code}")
                        if resp.status_code != 200:
                            continue
                        data = resp.json()
                        items = (
                            data.get("data") or data.get("hits") or
                            data.get("jobs") or data.get("results") or []
                        )
                        if items:
                            logger.info(f"[DICE] API found {len(items)} items via {base_url}")
                            return self._build_jobs(items)
                except Exception as e:
                    logger.info(f"[DICE] API {base_url} error: {e}")
                    continue
        return []

    async def _try_search_page(self, role: str) -> list[Job]:
        q = urllib.parse.quote_plus(role)
        url = (
            f"https://www.dice.com/jobs?q={q}&countryCode=US"
            f"&radius=30&radiusUnit=mi&page=1&pageSize=20"
            f"&filters.postedDate=ONE_MONTH&language=en"
        )
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                resp = await client.get(url, headers=BROWSER_HEADERS)
                soup = BeautifulSoup(resp.text, "lxml")

                next_data_tag = soup.find("script", {"id": "__NEXT_DATA__"})
                if not next_data_tag or not next_data_tag.string:
                    logger.info("[DICE] No __NEXT_DATA__ in page response")
                    return []

                page_data = json.loads(next_data_tag.string)
                page_props = page_data.get("props", {}).get("pageProps", {})

                # Log top-level keys so we know the actual structure
                logger.info(f"[DICE] __NEXT_DATA__ pageProps keys: {list(page_props.keys())}")

                jobs_raw = self._extract_jobs_from_props(page_props)

                if not jobs_raw:
                    # Log deeper structure for debugging
                    for key, val in page_props.items():
                        if isinstance(val, dict):
                            logger.info(f"[DICE]   pageProps.{key} keys: {list(val.keys())[:10]}")
                        elif isinstance(val, list) and val:
                            logger.info(f"[DICE]   pageProps.{key}[0] sample: {str(val[0])[:200]}")
                    return []

                return self._build_jobs(jobs_raw)
        except Exception as e:
            logger.info(f"[DICE] HTML parse error: {e}")
            return []

    def _extract_jobs_from_props(self, page_props: dict) -> list:
        # Try all known paths in Dice's Next.js page props
        candidates = [
            page_props.get("searchResults", {}).get("hits"),
            page_props.get("searchResults", {}).get("jobs"),
            page_props.get("initialSearchResults", {}).get("hits"),
            page_props.get("results", {}).get("hits"),
            page_props.get("results", {}).get("jobs"),
            page_props.get("jobs"),
            page_props.get("hits"),
            page_props.get("jobListings"),
        ]
        for c in candidates:
            if c and isinstance(c, list) and len(c) > 0:
                return c

        # Deep recursive search
        return self._walk_for_jobs(page_props)

    def _walk_for_jobs(self, obj, depth=0) -> list:
        if depth > 8:
            return []
        if isinstance(obj, list) and len(obj) > 0:
            first = obj[0]
            if isinstance(first, dict) and any(
                k in first for k in ("positionTitle", "title", "jobTitle", "id", "jobId", "externalId")
            ):
                return obj
        if isinstance(obj, dict):
            for val in obj.values():
                result = self._walk_for_jobs(val, depth + 1)
                if result:
                    return result
        return []

    def _build_jobs(self, items: list) -> list[Job]:
        jobs = []
        for item in items:
            try:
                job_id_raw = item.get("id") or item.get("jobId") or item.get("externalId") or ""
                job_id = hashlib.md5(str(job_id_raw).encode()).hexdigest()[:12]

                title = item.get("positionTitle") or item.get("title") or item.get("jobTitle") or ""
                company = (
                    item.get("company") or item.get("companyName") or
                    (item.get("companyPageUrl") or "").split("/")[-1].replace("-", " ").title()
                )

                locs = item.get("locations") or []
                loc_str = (
                    locs[0].get("displayName", "USA") if locs and isinstance(locs[0], dict)
                    else (str(locs[0]) if locs else "USA")
                )

                salary = None
                base = item.get("baseSalary") or {}
                if isinstance(base, dict) and base.get("minValue") and base.get("maxValue"):
                    salary = f"${float(base['minValue']):,.0f} – ${float(base['maxValue']):,.0f}"

                emp_types = item.get("employmentType") or []
                emp_type = (
                    emp_types[0] if isinstance(emp_types, list) and emp_types
                    else (emp_types if isinstance(emp_types, str) else None)
                )

                apply_url = (
                    item.get("applyUrl") or item.get("applyLink") or
                    f"https://www.dice.com/job-detail/{job_id_raw}"
                )

                jobs.append(Job(
                    id=job_id,
                    title=title,
                    company=company,
                    location=str(loc_str),
                    platform="Dice",
                    posted_date=str(item.get("postedDate") or item.get("datePosted") or "")[:10] or None,
                    salary_range=salary,
                    description=(item.get("jobDescription") or item.get("description") or "")[:600],
                    apply_url=apply_url,
                    is_remote=bool(item.get("workFromHomeAvailability") or item.get("remote") or False),
                    employment_type=emp_type,
                ))
            except Exception as e:
                logger.debug(f"[DICE] Skipping item: {e}")
        return jobs
