import asyncio
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import extract_quality, parse_domains
from utils.http_client import get_http_client


async def fetch_nyaa_rss(query: str, domains_str: str = "") -> List[Dict[str, Any]]:
    if not query:
        return []

    defaults = [
        "https://nyaa.net",
        "https://nyaa.media",
        "https://nyaa.si",
        "https://nyaa.land",
    ]
    domains = parse_domains(domains_str, defaults)
    encoded_query = urllib.parse.quote(query)
    streams: List[Dict[str, Any]] = []

    async with get_http_client() as client:
        for domain in domains:
            url = f"{domain}/?page=rss&q={encoded_query}&c=1_2&f=0"
            try:
                res = await client.get(url, timeout=4.5)
                if res.status_code != 200:
                    continue

                root = ET.fromstring(res.content)
                for item in root.findall("./channel/item")[:15]:
                    title_elem = item.find("title")
                    title = title_elem.text if title_elem is not None and title_elem.text else ""
                    info_hash = ""
                    seeds = 0
                    size = ""

                    for child in item:
                        tag_lower = child.tag.lower()
                        if tag_lower.endswith("infohash") and child.text:
                            info_hash = child.text.strip().lower()
                        elif tag_lower.endswith("seeders") and child.text and child.text.strip().isdigit():
                            seeds = int(child.text.strip())
                        elif tag_lower.endswith("size") and child.text:
                            size = child.text.strip()

                    if not info_hash:
                        continue

                    quality = extract_quality(title)
                    streams.append({
                        "name": f"Nyaa\n{quality.upper()}",
                        "title": f"{title}\n💾 {size} | 👤 {seeds} seeds",
                        "infoHash": info_hash,
                        "seeds": seeds,
                        "quality": quality,
                        "size": size,
                    })

                if streams:
                    break
            except Exception:
                continue

    return streams


class NyaaProvider(BaseProvider):
    id = "nyaa"
    name = "Nyaa Anime"
    icon = "🌸"
    pill_label = "Hoạt hình / Anime"
    pill_class = "anime"
    description = "Kho torrent Anime & Hoạt hình Nhật Bản qua RSS"
    types = ["movie", "series"]
    default_domains = [
        "https://nyaa.net",
        "https://nyaa.media",
        "https://nyaa.si",
        "https://nyaa.land",
    ]
    supports_global_search = True
    order = 40

    async def get_catalog(
        self, catalog_id: str, page: int = 1, search: str = "", config: Optional[Dict[str, Any]] = None, genre: str = ""
    ) -> List[Dict[str, Any]]:
        if not search:
            return []
        return await fetch_nyaa_rss(search, self.get_domains_str(config or {}))

    async def get_streams(
        self,
        item_type: str,
        item_id: str,
        title_query: str = "",
        season: Optional[int] = None,
        episode: Optional[int] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        if not title_query:
            return []

        domains_str = self.get_domains_str(config or {})
        if item_type in ("series", "anime") and season is not None and episode is not None:
            r1, r2 = await asyncio.gather(
                fetch_nyaa_rss(f"{title_query} {episode:02d}", domains_str),
                fetch_nyaa_rss(f"{title_query} S{season:02d}E{episode:02d}", domains_str),
                return_exceptions=True,
            )
            merged: List[Dict[str, Any]] = []
            if isinstance(r1, list):
                merged.extend(r1)
            if isinstance(r2, list):
                merged.extend(r2)
            return merged

        return await fetch_nyaa_rss(title_query, domains_str)
