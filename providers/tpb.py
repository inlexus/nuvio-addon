import re
import urllib.parse
from typing import Any, Dict, List, Optional

from providers.base import BaseProvider
from utils.helpers import clean_title, extract_quality, format_size, parse_domains
from utils.http_client import get_http_client


def _parse_html_table(html_text: str) -> List[Dict[str, Any]]:
    streams: List[Dict[str, Any]] = []
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, re.DOTALL)
    for row in rows:
        mag_match = re.search(r'href=["\'](magnet:\?xt=urn:btih:([a-fA-F0-9]{40})[^\'"]*)', row)
        if not mag_match:
            continue
        info_hash = mag_match.group(2).lower()

        name_match = re.search(r'class=["\']detLink["\'][^>]*>([^<]+)</a>', row)
        if not name_match:
            name_match = re.search(r'<a href=["\']/description\.php\?id=\d+["\'][^>]*>([^<]+)</a>', row)
        name = name_match.group(1).strip() if name_match else "Torrent"

        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)
        seeds = 0
        if len(tds) >= 2:
            clean_s = re.sub(r"<[^>]+>", "", tds[-2]).strip()
            if clean_s.isdigit():
                seeds = int(clean_s)

        size_match = re.search(r"Size\s+([0-9\.]+\s+[KMGTP]i?B)", row, re.IGNORECASE)
        size_str = size_match.group(1) if size_match else "N/A"
        quality = extract_quality(name)

        streams.append({
            "name": f"TPB\n{quality.upper()}",
            "title": f"{name}\n💾 {size_str} | 👤 {seeds} seeds",
            "infoHash": info_hash,
            "seeds": seeds,
            "quality": quality,
            "size": size_str,
        })
    return streams


async def _fetch_tpb_from_domain(client, domain: str, query: str) -> List[Dict[str, Any]]:
    encoded_q = urllib.parse.quote(query)
    streams: List[Dict[str, Any]] = []

    try:
        res = await client.get(f"{domain}/q.php?q={encoded_q}", timeout=5.0)
        if res.status_code == 200:
            items = res.json()
            if isinstance(items, list) and items and items[0].get("name") != "No results returned":
                for item in items[:15]:
                    name = item.get("name", "Torrent")
                    info_hash = item.get("info_hash", "").lower()
                    if not info_hash:
                        continue
                    seeds = int(item.get("seeders", 0))
                    size_str = format_size(int(item.get("size", 0)))
                    quality = extract_quality(name)
                    streams.append({
                        "name": f"TPB\n{quality.upper()}",
                        "title": f"{name}\n💾 {size_str} | 👤 {seeds} seeds",
                        "infoHash": info_hash,
                        "seeds": seeds,
                        "quality": quality,
                        "size": size_str,
                    })
                if streams:
                    return streams
    except Exception:
        pass

    try:
        res = await client.get(f"{domain}/search/{encoded_q}/1/99/0", timeout=5.0)
        if res.status_code == 200 and "magnet:?" in res.text:
            parsed = _parse_html_table(res.text)
            if parsed:
                return parsed[:15]
    except Exception:
        pass

    return []


class TPBProvider(BaseProvider):
    id = "tpb"
    name = "ThePirateBay (TPB)"
    icon = "🏴‍☠️"
    pill_label = "Phim lẻ & Phim bộ (Kho khổng lồ)"
    pill_class = "all"
    description = "Tìm kiếm torrent đa thể loại qua API & HTML mirror"
    types = ["movie", "series"]
    default_domains = [
        "https://apibay.org",
        "https://thepiratebay.zone",
        "https://pirate-proxy.mov",
        "https://tpb.party",
        "https://pirateproxy.live",
    ]
    supports_global_search = True
    order = 20

    async def get_catalog(
        self, catalog_id: str, page: int = 1, search: str = "", config: Optional[Dict[str, Any]] = None, genre: str = ""
    ) -> List[Dict[str, Any]]:
        if not search:
            return []
        domains = parse_domains(self.get_domains_str(config or {}), self.default_domains)
        async with get_http_client() as client:
            for domain in domains:
                res = await _fetch_tpb_from_domain(client, domain, clean_title(search) or search)
                if res:
                    return res
        return []

    async def get_streams(
        self,
        item_type: str,
        item_id: str,
        title_query: str = "",
        season: Optional[int] = None,
        episode: Optional[int] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        imdb_id = item_id.split(":")[0]
        domains = parse_domains(self.get_domains_str(config or {}), self.default_domains)

        queries: List[str] = []
        if item_type in ("series", "anime") and season is not None and episode is not None:
            base_name = clean_title(title_query or imdb_id)
            if base_name:
                queries.append(f"{base_name} S{season:02d}E{episode:02d}")
        else:
            if imdb_id.startswith("tt"):
                queries.append(imdb_id)
            t_clean = clean_title(title_query or (imdb_id if not imdb_id.startswith("tt") else ""))
            if t_clean and t_clean not in queries:
                queries.append(t_clean)

        if not queries:
            return []

        async with get_http_client() as client:
            for q in queries:
                for domain in domains:
                    streams = await _fetch_tpb_from_domain(client, domain, q)
                    if streams:
                        return streams
        return []
