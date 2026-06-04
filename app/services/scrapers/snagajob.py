"""
Snagajob — hourly work, retail, hospitality, shift work.
Scrapes their public search page JSON response.
"""
import hashlib
import urllib.parse
import httpx
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, JSON_HEADERS

SNAGAJOB_API = "https://www.snagajob.com/api/jobs/search"


class SnagajobScraper(BaseScraper):
    platform_name = "Snagajob"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        params = {
            "keyword": role,
            "location": "United States",
            "radius": "50",
            "page": "1",
            "pageSize": "20",
            "sortBy": "date",
        }

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(SNAGAJOB_API, params=params, headers=JSON_HEADERS)
                if resp.status_code == 200:
                    data = resp.json()
                    items = data.get("jobs", data.get("results", []))
                    if items:
                        return self._build_jobs(items)
        except Exception:
            pass

        return await self._scrape_html(role)

    async def _scrape_html(self, role: str) -> list[Job]:
        from bs4 import BeautifulSoup
        import json

        q = urllib.parse.quote_plus(role)
        url = f"https://www.snagajob.com/jobs/?keyword={q}&location=United+States"

        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                resp = await client.get(url, headers=JSON_HEADERS)
                soup = BeautifulSoup(resp.text, "lxml")

                # Check for embedded JSON data
                for script in soup.find_all("script", {"type": "application/ld+json"}):
                    try:
                        ld = json.loads(script.string)
                        if isinstance(ld, list):
                            items = [i for i in ld if i.get("@type") == "JobPosting"]
                        elif ld.get("@type") == "JobPosting":
                            items = [ld]
                        else:
                            continue
                        return self._build_ld_jobs(items)
                    except Exception:
                        continue

                return self._scrape_cards(soup)
        except Exception:
            return []

    def _scrape_cards(self, soup) -> list[Job]:
        jobs = []
        for card in soup.select("div[data-testid='job-card'], article.job-card, div.job-listing")[:20]:
            title_el = card.select_one("h2, h3, [class*='title']")
            company_el = card.select_one("[class*='company'], [class*='employer']")
            location_el = card.select_one("[class*='location']")
            link_el = card.select_one("a[href]")
            if not title_el:
                continue
            href = link_el.get("href", "") if link_el else ""
            apply_url = f"https://www.snagajob.com{href}" if href.startswith("/") else href
            job_id = hashlib.md5(apply_url.encode()).hexdigest()[:12]
            jobs.append(
                Job(
                    id=job_id,
                    title=title_el.get_text(strip=True),
                    company=company_el.get_text(strip=True) if company_el else "",
                    location=location_el.get_text(strip=True) if location_el else "USA",
                    platform="Snagajob",
                    apply_url=apply_url,
                    is_remote=False,
                )
            )
        return jobs

    def _build_ld_jobs(self, items: list) -> list[Job]:
        jobs = []
        for item in items:
            job_id = hashlib.md5((item.get("url") or item.get("identifier", {}).get("value", "")).encode()).hexdigest()[:12]
            salary_val = item.get("baseSalary", {})
            salary = None
            if isinstance(salary_val, dict):
                salary_range = salary_val.get("value", {})
                if isinstance(salary_range, dict):
                    mn = salary_range.get("minValue")
                    mx = salary_range.get("maxValue")
                    unit = salary_range.get("unitText", "")
                    if mn and mx:
                        salary = f"${mn:,.0f} – ${mx:,.0f} {unit}"
            jobs.append(
                Job(
                    id=job_id,
                    title=item.get("title", ""),
                    company=item.get("hiringOrganization", {}).get("name", ""),
                    location=item.get("jobLocation", {}).get("address", {}).get("addressLocality", "USA"),
                    platform="Snagajob",
                    posted_date=str(item.get("datePosted", ""))[:10],
                    salary_range=salary,
                    description=(item.get("description") or "")[:500],
                    apply_url=item.get("url", ""),
                    is_remote=item.get("jobLocationType") == "TELECOMMUTE",
                    employment_type=item.get("employmentType"),
                )
            )
        return jobs

    def _build_jobs(self, items: list) -> list[Job]:
        jobs = []
        for item in items:
            job_id = hashlib.md5(str(item.get("id", "")).encode()).hexdigest()[:12]
            jobs.append(
                Job(
                    id=job_id,
                    title=item.get("title", ""),
                    company=item.get("company", item.get("employer", {}).get("name", "")),
                    location=item.get("location", "USA"),
                    platform="Snagajob",
                    posted_date=str(item.get("postedDate", ""))[:10],
                    salary_range=item.get("salary"),
                    apply_url=item.get("url", item.get("applyUrl", "")),
                    is_remote=item.get("isRemote", False),
                )
            )
        return jobs
