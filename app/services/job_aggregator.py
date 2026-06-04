import asyncio
import logging
import re
import time
from app.models.job import Job
from app.services.scrapers.jsearch import JSearchScraper
from app.services.scrapers.usajobs import USAJobsScraper
from app.services.scrapers.adzuna import AdzunaScraper
from app.services.scrapers.remoteok import RemoteOKScraper
from app.services.scrapers.themuse import TheMuseScraper
from app.services.scrapers.remotive import RemotiveScraper
from app.services.scrapers.jobicy import JobicyScraper
from app.services.scrapers.arbeitnow import ArbeitnowScraper

logger = logging.getLogger(__name__)

PLATFORM_SCRAPER_MAP = {
    "linkedin": "jsearch",
    "indeed": "jsearch",
    "ziprecruiter": "jsearch",
    "glassdoor": "jsearch",
    "usajobs": "usajobs",
    "adzuna": "adzuna",
    "remoteok": "remoteok",
    "themuse": "themuse",
    "remotive": "remotive",
    "jobicy": "jobicy",
    "arbeitnow": "arbeitnow",
    # dice / simplify / flexjobs replaced — their APIs are all unreachable
    # wellfound / careerbuilder / snagajob: all return 403 from non-US IPs
}

ALL_PLATFORMS = list(PLATFORM_SCRAPER_MAP.keys())

# JSearch free tier: ~3 req/sec
JSEARCH_DELAY_SECONDS = 3.0


def _simplify_role(role: str) -> str:
    """Strip Claude's over-specific suffixes so search queries stay broad.
    'VP Enterprise Sales - Tax/Compliance SaaS' → 'VP Enterprise Sales'
    """
    simplified = re.split(r"\s+[-–/]\s+", role)[0].strip()
    return " ".join(simplified.split()[:6])  # max 6 words


def _get_scrapers(platforms: list[str]) -> list:
    requested = [p.lower() for p in platforms] if platforms else ALL_PLATFORMS
    scrapers = []

    needs_jsearch = any(PLATFORM_SCRAPER_MAP.get(p) == "jsearch" for p in requested)
    if needs_jsearch:
        jsearch_platforms = [p for p in requested if PLATFORM_SCRAPER_MAP.get(p) == "jsearch"]
        scrapers.append(JSearchScraper(target_platforms=jsearch_platforms))

    scraper_classes = {
        "usajobs": USAJobsScraper,
        "adzuna": AdzunaScraper,
        "remoteok": RemoteOKScraper,
        "themuse": TheMuseScraper,
        "remotive": RemotiveScraper,
        "jobicy": JobicyScraper,
        "arbeitnow": ArbeitnowScraper,
    }

    for platform in requested:
        key = PLATFORM_SCRAPER_MAP.get(platform)
        if key and key != "jsearch" and key in scraper_classes:
            scrapers.append(scraper_classes[key]())

    # Deduplicate by class name
    seen: set[str] = set()
    unique = []
    for s in scrapers:
        name = type(s).__name__
        if name not in seen:
            seen.add(name)
            unique.append(s)
    return unique


def _deduplicate_jobs(jobs: list[Job]) -> list[Job]:
    seen: set[str] = set()
    result = []
    for job in jobs:
        key = f"{job.title.lower().strip()}|{job.company.lower().strip()}"
        if key not in seen:
            seen.add(key)
            result.append(job)
    return result


async def _jsearch_sequential(
    scraper: JSearchScraper, roles: list[str], location: str
) -> list[Job]:
    """Run JSearch one role at a time with delay to respect free-tier rate limits."""
    results: list[Job] = []
    for i, role in enumerate(roles):
        if i > 0:
            logger.info(f"[AGGREGATOR] JSearch rate-limit pause {JSEARCH_DELAY_SECONDS}s...")
            await asyncio.sleep(JSEARCH_DELAY_SECONDS)
        try:
            jobs = await scraper.search(role, location)
            logger.info(f"[AGGREGATOR] JSearch '{role}' → {len(jobs)} jobs")
            results.extend(jobs)
        except Exception as e:
            logger.warning(f"[AGGREGATOR] JSearch '{role}' error: {e}")
    return results


async def aggregate_jobs(
    roles: list[str],
    location: str = "United States",
    platforms: list[str] | None = None,
) -> list[Job]:
    scrapers = _get_scrapers(platforms or [])

    # Simplify and deduplicate roles
    simplified: list[str] = []
    seen_roles: set[str] = set()
    for r in roles:
        s = _simplify_role(r)
        if s.lower() not in seen_roles:
            seen_roles.add(s.lower())
            simplified.append(s)

    logger.info(f"[AGGREGATOR] Roles: {roles}")
    logger.info(f"[AGGREGATOR] Simplified → {simplified}")
    logger.info(f"[AGGREGATOR] Scrapers: {[type(s).__name__ for s in scrapers]}")

    t0 = time.time()

    jsearch = next((s for s in scrapers if isinstance(s, JSearchScraper)), None)
    others = [s for s in scrapers if not isinstance(s, JSearchScraper)]

    async def fetch(scraper, role: str) -> list[Job]:
        name = type(scraper).__name__
        try:
            jobs = await scraper.search(role, location)
            logger.info(f"[AGGREGATOR] {name} '{role}' → {len(jobs)} jobs")
            return jobs
        except Exception as e:
            logger.warning(f"[AGGREGATOR] {name} '{role}' error: {e}")
            return []

    # JSearch sequential + all others in parallel
    other_tasks = [fetch(s, r) for s in others for r in simplified]

    jsearch_coro = (
        _jsearch_sequential(jsearch, simplified, location)
        if jsearch
        else asyncio.sleep(0)
    )

    all_results = await asyncio.gather(jsearch_coro, *other_tasks, return_exceptions=True)

    all_jobs: list[Job] = []
    for res in all_results:
        if isinstance(res, list):
            all_jobs.extend(res)

    deduped = _deduplicate_jobs(all_jobs)
    elapsed = time.time() - t0
    logger.info(
        f"[AGGREGATOR] Done in {elapsed:.1f}s — "
        f"{len(all_jobs)} raw → {len(deduped)} unique | "
        f"direct-apply: {sum(1 for j in deduped if j.is_direct_apply)}"
    )
    return deduped
