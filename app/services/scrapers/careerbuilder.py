"""
CareerBuilder — traditional job board strong in healthcare, manufacturing, finance.
Scrapes their public search results page.
"""
import hashlib
import urllib.parse
import httpx
from bs4 import BeautifulSoup
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, BROWSER_HEADERS


class CareerBuilderScraper(BaseScraper):
    platform_name = "CareerBuilder"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        q = urllib.parse.quote_plus(role)
        loc = urllib.parse.quote_plus("United States")
        url = f"https://www.careerbuilder.com/jobs?keywords={q}&location={loc}&posted=7"

        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                resp = await client.get(url, headers=BROWSER_HEADERS)
                soup = BeautifulSoup(resp.text, "lxml")
        except Exception:
            return []

        jobs = []
        # CareerBuilder job cards use data attributes
        for card in soup.select("li.job-listing-item, div[data-job-did]")[:20]:
            try:
                title_el = card.select_one("a.job-title, h2.job-title, [data-cb-job-title]")
                company_el = card.select_one("div.company, span[data-cb-company]")
                location_el = card.select_one("span.location, span[data-cb-location]")
                link_el = card.select_one("a[href*='/job/']")
                date_el = card.select_one("span.date, time")
                salary_el = card.select_one("span.salary, div.salary")

                if not title_el:
                    continue

                title = title_el.get_text(strip=True)
                company = company_el.get_text(strip=True) if company_el else ""
                loc_text = location_el.get_text(strip=True) if location_el else "USA"
                salary = salary_el.get_text(strip=True) if salary_el else None
                date = date_el.get("datetime", date_el.get_text(strip=True))[:10] if date_el else None

                href = link_el.get("href", "") if link_el else ""
                apply_url = f"https://www.careerbuilder.com{href}" if href.startswith("/") else href

                job_id = hashlib.md5(apply_url.encode()).hexdigest()[:12]

                jobs.append(
                    Job(
                        id=job_id,
                        title=title,
                        company=company,
                        location=loc_text,
                        platform="CareerBuilder",
                        posted_date=date,
                        salary_range=salary,
                        apply_url=apply_url or url,
                        is_remote="remote" in loc_text.lower(),
                    )
                )
            except Exception:
                continue

        return jobs
