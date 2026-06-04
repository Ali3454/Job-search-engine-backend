"""
FlexJobs — verified remote, hybrid, and flexible/freelance positions.
FlexJobs is a paid platform but exposes some public search results.
Scrapes the public-facing search results page.
"""
import hashlib
import urllib.parse
import httpx
from bs4 import BeautifulSoup
from app.models.job import Job
from app.services.scrapers.base import BaseScraper, BROWSER_HEADERS


class FlexJobsScraper(BaseScraper):
    platform_name = "FlexJobs"

    async def search(self, role: str, location: str = "United States") -> list[Job]:
        q = urllib.parse.quote_plus(role)
        url = f"https://www.flexjobs.com/search?search={q}&location=United+States"

        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                resp = await client.get(url, headers=BROWSER_HEADERS)
                soup = BeautifulSoup(resp.text, "lxml")
        except Exception:
            return []

        jobs = []
        selectors = [
            "li[data-job-id]",
            "div.job-list-item",
            "article[class*='job']",
            "li[class*='job']",
        ]

        cards = []
        for sel in selectors:
            cards = soup.select(sel)
            if cards:
                break

        if not cards:
            # Try JSON-LD structured data
            for script in soup.find_all("script", {"type": "application/ld+json"}):
                try:
                    import json
                    ld = json.loads(script.string)
                    if isinstance(ld, dict) and ld.get("@type") == "JobPosting":
                        ld = [ld]
                    if isinstance(ld, list):
                        for item in ld:
                            if item.get("@type") != "JobPosting":
                                continue
                            job_id = hashlib.md5((item.get("url", "") + item.get("title", "")).encode()).hexdigest()[:12]
                            jobs.append(
                                Job(
                                    id=job_id,
                                    title=item.get("title", ""),
                                    company=item.get("hiringOrganization", {}).get("name", ""),
                                    location=item.get("jobLocation", {}).get("address", {}).get("addressRegion", "Remote"),
                                    platform="FlexJobs",
                                    posted_date=str(item.get("datePosted", ""))[:10],
                                    description=(item.get("description") or "")[:500],
                                    apply_url=item.get("url", url),
                                    is_remote=item.get("jobLocationType") == "TELECOMMUTE",
                                    employment_type=item.get("employmentType"),
                                )
                            )
                except Exception:
                    continue
            return jobs

        for card in cards[:20]:
            try:
                title_el = card.select_one("h2, h3, [class*='job-title'], a[class*='job-title']")
                company_el = card.select_one("[class*='company'], [class*='employer']")
                location_el = card.select_one("[class*='location'], [class*='city']")
                link_el = card.select_one("a[href*='/job']")
                type_el = card.select_one("[class*='job-type'], [class*='schedule']")
                date_el = card.select_one("time, [class*='date'], [class*='posted']")

                if not title_el:
                    continue

                href = link_el.get("href", "") if link_el else ""
                apply_url = f"https://www.flexjobs.com{href}" if href.startswith("/") else href
                job_id = hashlib.md5(apply_url.encode()).hexdigest()[:12]
                loc_text = location_el.get_text(strip=True) if location_el else "Remote"

                jobs.append(
                    Job(
                        id=job_id,
                        title=title_el.get_text(strip=True),
                        company=company_el.get_text(strip=True) if company_el else "",
                        location=loc_text,
                        platform="FlexJobs",
                        posted_date=date_el.get("datetime", "")[:10] if date_el else None,
                        apply_url=apply_url or url,
                        is_remote="remote" in loc_text.lower(),
                        employment_type=type_el.get_text(strip=True) if type_el else None,
                    )
                )
            except Exception:
                continue

        return jobs
