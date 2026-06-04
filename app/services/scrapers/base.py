from abc import ABC, abstractmethod
from app.models.job import Job

# Geo-spoofing headers: makes requests appear to originate from the US.
# This helps when running the backend locally from a non-US IP (e.g. Pakistan).
# When deployed to Render (Oregon, USA) these headers are still harmless.
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "max-age=0",
    # US geolocation hints — read by some CDNs (Cloudflare, Akamai, Fastly)
    "CF-IPCountry": "US",
    "X-Forwarded-For": "34.208.0.1",  # AWS Oregon IP (same region as our Render deployment)
    "X-Real-IP": "34.208.0.1",
}

JSON_HEADERS = {
    **BROWSER_HEADERS,
    "Accept": "application/json, text/plain, */*",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}


class BaseScraper(ABC):
    platform_name: str = ""

    @abstractmethod
    async def search(self, role: str, location: str = "United States") -> list[Job]:
        pass
