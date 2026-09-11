import httpx
from typing import List, Dict, Any
from scrapers.eztv import extract_quality, format_size

DEFAULT_TPB_DOMAINS = [
    "https://apibay.org",
    "https://pirateproxy.live",
    "https://thepiratebay.zone"
]

async def fetch_tpb_streams(query_or_imdb: str, custom_domains_str: str = "", season: int = None, episode: int = None) -> List[Dict[str, Any]]:
    """
    Tim kiem torrent tren ThePirateBay API (apibay.org) bang IMDb ID hoac tieu de.
    Ho tro ca phim le va phim bo voi luong seeder rat lon.
    """
    streams = []
    if not query_or_imdb:
        return streams

    domains = []
    if custom_domains_str:
        for d in custom_domains_str.split(","):
            d = d.strip().rstrip("/")
            if d:
                if not d.startswith("http://") and not d.startswith("https://"):
                    d = f"https://{d}"
                domains.append(d)
    if not domains:
        domains = DEFAULT_TPB_DOMAINS

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)"
    }

    query = query_or_imdb
    # Neu la series, bo sung S01E01 vao query tim kiem
    if season is not None and episode is not None:
        query = f"{query_or_imdb} S{season:02d}E{episode:02d}"

    for domain in domains:
        # apibay.org backend API endpoint
        url = f"{domain}/q.php?q={query}" if "apibay" in domain else f"{domain}/api/q.php?q={query}"
        try:
            async with httpx.AsyncClient(headers=headers, timeout=4.5, follow_redirects=True, verify=False) as client:
                res = await client.get(url)
                if res.status_code != 200:
                    continue
                
                items = res.json()
                if not isinstance(items, list) or len(items) == 0:
                    continue
                    
                # apibay tra ve [{'name': 'No results returned', ...}] neu khong co ket qua
                if items[0].get("name") == "No results returned":
                    continue

                for item in items[:15]:
                    name = item.get("name", "Torrent")
                    info_hash = item.get("info_hash", "").lower()
                    if not info_hash:
                        continue
                    
                    seeds = int(item.get("seeders", 0))
                    size_bytes = int(item.get("size", 0))
                    size_str = format_size(size_bytes)
                    quality = extract_quality(name)

                    streams.append({
                        "name": f"TPB\n{quality.upper()}",
                        "title": f"{name}\n💾 {size_str} | 👤 {seeds} seeds",
                        "infoHash": info_hash,
                        "seeds": seeds,
                        "quality": quality,
                        "size": size_str
                    })

                if streams:
                    break
        except Exception:
            continue

    return streams
